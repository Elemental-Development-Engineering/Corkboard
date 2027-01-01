"""Round trips using the original c001 schema and a synthetic, populated catalog."""

import sqlite3
import subprocess
from alembic import command
import pytest
from joinery.assets import Assets
from joinery.backup import Archive
from joinery.db.engine import create_db_engine, WRITE_OPTIONS
from joinery.db.migrations import alembic_config
from joinery.storage import preflight_data_dir
from corkboard import server
from corkboard.catalog import browse, media, registry
from corkboard.store import agent, sql, human, Store
from joinery.commands import Pipeline, MutationOptions
from joinery.images import normalize
from test_acceptance import sketch


def test_upgrade_and_legacy_archive(tmp_path, monkeypatch):
    root = tmp_path / "flat"
    preflight_data_dir(root)
    db = root / "db/reference.sqlite3"
    command.upgrade(alembic_config(db, server.PACKAGE / "migrations"), "c001")
    engine = create_db_engine(db)
    variants = normalize([sketch()])
    with engine.execution_options(**WRITE_OPTIONS).begin() as c:
        sql(c, "insert into spaces values('s','Home')")
        for id in ["inbox", "flat"]:
            sql(
                c,
                "insert into boards values(?,'s','Inbox','Unsorted ideas','owner')",
                id,
            )
        sql(
            c,
            "insert into people values('owner','one','unused',null,1),('guest','two','unused','flat',1)",
        )
        sql(
            c,
            "insert into agents values('scout','Scout','unused','read add','flat',9999999999)",
        )
        sql(
            c,
            "insert into pins values('p','Vintage','','','','','','Human','one',null,0)",
        )
        ref = Assets(root).attach(c, "p", variants, "Human")
        sql(c, "update pins set ref=?", ref)
        sql(c, "insert into membership values('m','flat','p')")
        sql(c, "insert into terms values('p','Vintage')")
    old = tmp_path / "flat.zip"
    Archive("corkboard", "c001", server.clean).backup(engine, root, old)
    engine.dispose()
    restored = tmp_path / "new"

    def fail(*args, **kw):
        raise RuntimeError("interrupted")

    with monkeypatch.context() as m:
        m.setattr(server, "upgrade_database", fail)
        with pytest.raises(RuntimeError, match="interrupted"):
            server.restore(old, restored)
    assert not restored.exists()
    subprocess.run(
        ["corkboard", "restore", "--root", restored, "--archive", old], check=True
    )
    for target in [root, restored]:
        db = target / "db/reference.sqlite3"
        engine = create_db_engine(db)
        if target == root:
            with server.InstanceLock(root) as lock:
                server.upgrade_database(
                    engine,
                    db,
                    server.PACKAGE / "migrations",
                    data_dir=root,
                    instance_lock=lock,
                )
        server.archive.verify(db, Assets(target))
        with engine.connect() as c:
            assert sql(c, "select id from boards where inbox").scalar() == "inbox"
            assert (
                sql(c, "select count(*) from boards where parent is null").scalar() == 2
            )
            actors = [human(c, "guest")]
            if target == root:
                actors.append(agent(c, "scout"))
            else:
                assert not sql(c, "select id from agents").first()
            for actor in actors:
                page = browse(c, actor, q="Vintage")
                assert [r["id"] for r in page["boards"]] == ["flat"]
                assert page["pins"][0]["id"] == "p"
                assert (
                    media(c, actor, "flat", "p", "master", Assets(target))
                    == variants["master"]
                )
        store = Store()
        pipeline = Pipeline(engine, audit_store=store, idempotency_store=store)

        def create(title, **extra):
            return pipeline.run(
                registry.build_command("board", dict(space="s", title=title, **extra)),
                actor_revalidator=lambda c, t: human(c, "owner"),
                request_id=title,
                options=MutationOptions(idempotency_key=title),
            ).result["id"]

        new = create("Project")
        child = create("Vehicles", parent=new)
        engine.dispose()
        with sqlite3.connect(db) as c:
            c.execute("pragma foreign_keys=on")
            assert c.execute(
                "select parent from boards where id=?", (child,)
            ).fetchone() == (new,)
            for stmt in [
                "update boards set parent=? where id=?",
                "delete from boards where id=?",
                "insert into boards(id,space,parent) values('third','s',?)",
            ]:
                args = (
                    (child, new)
                    if stmt.startswith("update")
                    else (new,)
                    if stmt.startswith("delete")
                    else (child,)
                )
                with pytest.raises(sqlite3.IntegrityError):
                    c.execute(stmt, args)
