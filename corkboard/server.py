import argparse
import asyncio
import base64
import json
import os
import tempfile
import threading
import zipfile
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from joinery import auth, images
from joinery.assets import Assets
from joinery.backup import Archive
from joinery.commands import MutationOptions, Pipeline
from joinery.db.engine import create_db_engine
from joinery.db.migrations import upgrade_database
from joinery.errors import AppError
from joinery.fs import fsync_dir
from joinery.jobs import Queue
from joinery.lock import InstanceLock
from joinery.mcp import ToolEndpoint
from joinery.storage import preflight_data_dir
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders

from .catalog import Browse, browse, media, registry, visible
from .security import authenticate, routes
from .store import Store, agent, check, human, sql, uid

PACKAGE = Path(__file__).parent


def clean(c):
    for table in ("sessions", "agents", "joinery_jobs", "receipts"):
        c.execute("delete from " + table)
    c.execute("insert into terms(terms) values('rebuild')")


REVISION = "c002"
archive = Archive("corkboard", REVISION, clean)


def restore(source, root):
    # Select only a supported adapter. Joinery verifies the full manifest and payload.
    with zipfile.ZipFile(source) as z:
        info = z.getinfo("manifest.json")
        if info.compress_type != zipfile.ZIP_STORED or info.file_size > 2**21:
            raise ValueError("Invalid manifest")
        manifest = json.loads(z.read(info))
        legacy = isinstance(manifest, dict) and manifest.get("revision") == "c001"
    if not legacy:
        return archive.restore(source, root)
    # Keep the final name vacant until the flat archive has migrated successfully.
    with (
        InstanceLock(root.parent, holder="restore", filename="restore.lock"),
        tempfile.TemporaryDirectory(dir=root.parent) as tmp,
    ):
        if root.exists() or root.is_symlink():
            raise FileExistsError(root)
        stage = Path(tmp) / "catalog"
        Archive("corkboard", "c001", clean).restore(source, stage)
        db = stage / "db/reference.sqlite3"
        with InstanceLock(stage, holder="upgrade") as lock:
            engine = create_db_engine(db)
            try:
                upgrade_database(
                    engine,
                    db,
                    PACKAGE / "migrations",
                    data_dir=stage,
                    instance_lock=lock,
                )
            finally:
                engine.dispose()
            archive.verify(db, Assets(stage))
        if root.exists() or root.is_symlink():
            raise FileExistsError(root)
        os.rename(stage, root)
        fsync_dir(root.parent)


def authorized(c, j, now):
    try:
        a = (
            agent(c, j.credential, now)
            if j.credential
            else human(c, j.principal.split(":")[1])
        )
        visible(c, a, j.resource, j.payload["pin"])
        return (
            j.kind == "verify"
            and j.principal == f"{a.kind.value}:{a.id}"
            and a.has_scope("add")
        )
    except AppError:
        return False


def worker(engine, queue, assets, stop):
    while not stop.wait(0.5):
        job = queue.claim()
        if job:
            try:
                with engine.connect() as c:
                    for digest in sql(
                        c,
                        "select digest from joinery_assets where resource=?",
                        job.payload["pin"],
                    ).scalars():
                        assets.read(digest)
                queue.complete(job, lambda c: None)
            except (ValueError, OSError):
                queue.complete(job, None)


def create(engine, assets, setup, origin, mcp, queue):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    host = urlsplit(origin)
    check(
        auth.parse_host_header(host.netloc)
        and origin == f"{host.scheme}://{host.netloc}"
        and (
            host.scheme == "https"
            or (host.scheme == "http" and host.hostname in ("127.0.0.1", "localhost"))
        ),
        422,
    )
    routes(app, engine, setup, host.scheme == "https")
    store = Store()
    pipeline = Pipeline(
        engine,
        audit_store=store,
        idempotency_store=store,
        review_policy=store,
        proposal_filer=store,
    )

    def identify(r):
        with engine.connect() as c:
            return authenticate(c, r)

    def execute(r, op, data, dry, key, raw=None):
        cmd = registry.build_command(op, data)
        if op in ("board", "pin", "space") and not dry:
            check(key, 422)
        if raw is not None:
            with engine.connect() as c:
                a = authenticate(c, r)
                auth.require_scopes(a, ["add"])
                visible(c, a, cmd.data.board)
            cmd.variants = images.normalize([raw])
            cmd.queue = queue
            cmd.assets = assets
            cmd.dry = dry
        return pipeline.run(
            cmd,
            actor_revalidator=lambda c, t: authenticate(c, r),
            request_id=uid(),
            options=MutationOptions(idempotency_key=key, dry_run=dry),
        )

    tools = ToolEndpoint(registry, engine, identify, execute)

    @app.exception_handler(AppError)
    async def refused(r, e):
        return JSONResponse({"error": e.code}, e.status)

    @app.exception_handler(RequestValidationError)
    @app.exception_handler(ValueError)
    async def invalid(r, e):
        return JSONResponse({"error": "INVALID_INPUT"}, 422)

    @app.exception_handler(OverflowError)
    async def quota(r, e):
        return JSONResponse({"error": "CAPACITY"}, 507)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/ready")
    def ready():
        with engine.connect() as c:
            check(
                sql(c, "select version_num from alembic_version").scalar() == REVISION,
                503,
            )
        return {"ok": True}

    @app.get("/api/capabilities")
    def capabilities(r: Request):
        a = identify(r)
        return registry.export_catalog(
            include_human_only=not a.credential_id, actor_scopes=a.scopes
        )

    @app.post("/api/do/{op}")
    def command(r: Request, op: str, data: dict, dry_run: bool = False):
        if op == "browse":
            with engine.connect() as c:
                return browse(
                    c, authenticate(c, r), **Browse.model_validate(data).model_dump()
                )
        return execute(r, op, data, dry_run, r.headers.get("idempotency-key"))

    @app.post("/api/upload")
    async def upload(r: Request, dry_run: bool = False):
        data = json.loads(base64.b64decode(r.headers.get("x-pin", ""), validate=True))
        check(isinstance(data, dict), 422)
        return await run_in_threadpool(
            execute,
            r,
            "pin",
            data,
            dry_run,
            r.headers.get("idempotency-key"),
            await r.body(),
        )

    @app.get("/api/media/{board}/{pin}/{variant}")
    def picture(r: Request, board: str, pin: str, variant: str):
        with engine.connect() as c:
            return Response(
                media(c, authenticate(c, r), board, pin, variant, assets),
                media_type="image/webp",
            )

    @app.get("/api/export/{board}")
    def export(r: Request, board: str):
        f = tempfile.TemporaryFile()
        with engine.connect() as c, zipfile.ZipFile(f, "w") as z:
            a = authenticate(c, r)
            visible(c, a, board)
            pins = []
            while True:
                page = browse(c, a, board=board, offset=len(pins))
                for p in page["pins"]:
                    if p["image"]:
                        z.writestr(
                            p["id"] + ".webp",
                            media(c, a, board, p["id"], "master", assets),
                        )
                    pins.append(p)
                if not page["more"]:
                    break
            z.writestr(
                "catalog.json",
                json.dumps(
                    dict(
                        board=next(b for b in page["boards"] if b["id"] == board),
                        pins=pins,
                    )
                ),
            )
        f.seek(0)

        def chunks():
            with f:
                while chunk := f.read(65536):
                    yield chunk

        return StreamingResponse(
            chunks(),
            media_type="application/zip",
            headers={"Content-Disposition": "attachment; filename=corkboard.zip"},
        )

    @app.get("/")
    def index():
        return FileResponse(PACKAGE / "static/index.html")

    app.mount("/static", StaticFiles(directory=PACKAGE / "static"))
    uploads = asyncio.Semaphore(2)

    async def gate(scope, receive, send):
        if scope["type"] != "http":
            return await app(scope, receive, send)
        h = Headers(scope=scope)

        async def secure(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.update(
                    {
                        "Cache-Control": "private, no-store",
                        "X-DNS-Prefetch-Control": "off",
                        "X-Content-Type-Options": "nosniff",
                        "Referrer-Policy": "no-referrer",
                        "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                    }
                )
            await send(message)

        if h.getlist("host") != [host.netloc] or h.getlist("origin") not in (
            [],
            [origin],
        ):
            return await Response(status_code=403)(scope, receive, secure)
        if mcp and scope["path"] == "/mcp":
            return await tools(scope, receive, secure)
        if scope["method"] == "POST":
            image = scope["path"] == "/api/upload"
            if image and uploads.locked():
                return await Response(status_code=429)(scope, receive, secure)
            if image:
                await uploads.acquire()
            try:
                try:
                    if image:
                        await run_in_threadpool(identify, Request(scope))
                    body = await asyncio.wait_for(
                        auth.read_bounded_body(
                            receive, images.MAX_UPLOAD if image else 16384
                        ),
                        15,
                    )
                except AppError as e:
                    return await Response(status_code=e.status)(scope, receive, secure)
                except (TimeoutError, auth.BodyTooLarge):
                    return await Response(status_code=413)(scope, receive, secure)
                return await app(scope, auth.replay_receive(body), secure)
            finally:
                if image:
                    uploads.release()
        return await app(scope, receive, secure)

    return gate


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action",
        choices=["serve", "doctor", "backup", "restore"],
        default="serve",
        nargs="?",
    )
    parser.add_argument("--root", type=Path, default=Path("/data/catalog"))
    parser.add_argument("--archive", type=Path)
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--version", action="version", version="0.1.0a1")
    opt = parser.parse_args()
    root = opt.root.absolute()
    if opt.action in ("restore", "backup") and not opt.archive:
        parser.error("archive required")
    if opt.action == "restore":
        restore(opt.archive, root)
        return
    preflight_data_dir(root)
    with InstanceLock(root, holder="corkboard") as lock:
        db = root / "db/reference.sqlite3"
        assets = Assets(root)
        if opt.action != "serve":
            archive.verify(db, assets)
        if opt.action == "doctor":
            return
        engine = create_db_engine(db)
        try:
            if opt.action == "backup":
                archive.backup(engine, root, opt.archive)
                return
            upgrade_database(
                engine, db, PACKAGE / "migrations", data_dir=root, instance_lock=lock
            )
            setup = auth.SetupCode(handoff_path=root / "setup")
            with engine.connect() as c:
                if not sql(c, "select 1 from people").scalar():
                    setup.issue()
            q = Queue(engine, authorized)
            stop = threading.Event()
            thread = threading.Thread(
                target=worker, args=(engine, q, assets, stop), daemon=True
            )
            app = create(
                engine,
                assets,
                setup,
                os.getenv("CORK_ORIGIN", f"http://127.0.0.1:{opt.port}"),
                os.getenv("CORK_MCP") == "1",
                q,
            )
            thread.start()
            try:
                uvicorn.run(
                    app,
                    host=opt.bind,
                    port=opt.port,
                    proxy_headers=False,
                    access_log=False,
                    limit_concurrency=64,
                )
            finally:
                stop.set()
                thread.join()
        finally:
            engine.dispose()
