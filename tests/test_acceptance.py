"""Synthetic acceptance against the installed executable or a new disposable container."""

import base64, io, json, os, shutil, socket, subprocess, time, uuid, zipfile
from contextlib import contextmanager
import httpx, pytest
from PIL import Image, ImageDraw, PngImagePlugin
from playwright.sync_api import sync_playwright, expect

password = uuid.uuid4().hex
origin = "https://fake-corkboard.invalid"


def sketch(n=0):
    image = Image.new(
        "RGB", (500, 360 + n * 50), ["#eee4cf", "#b8d0ce", "#ecb288", "#efe8c9"][n % 4]
    )
    d = ImageDraw.Draw(image)
    d.ellipse((290, 40, 415, 165), fill="#c95d35")
    for x in range(110, 390, 40):
        d.line((x, 190, x - 20, 310), fill="#344532", width=6)
    d.polygon([(22, 94), (290, 186), (492, 92 + n * 18), (310, 220)], fill="#344532")
    d.line((30, 310, 480, 310), fill="#344532", width=3)
    info = PngImagePlugin.PngInfo()
    info.add_text("private", "strip-this-metadata")
    out = io.BytesIO()
    image.save(out, "PNG", pnginfo=info)
    return out.getvalue()


def wait(base):
    for _ in range(100):
        try:
            if httpx.get(base + "/ready", trust_env=False).is_success:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.15)
    pytest.fail("readiness timeout")


@contextmanager
def serve(root, base, port, tmp_path):
    guard = tmp_path / "sitecustomize.py"
    guard.write_text("""import sys,os
def audit(name,args):
 if name in ('socket.getaddrinfo','socket.connect','socket.gethostbyname','socket.sendto'):
    open(os.environ['TRIPWIRE'],'a').write(name+'\\n')
    raise RuntimeError('unexpected network')
sys.addaudithook(audit)
""")
    tripwire = tmp_path / "network"
    proc = subprocess.Popen(
        ["corkboard", "serve", "--root", root, "--port", str(port)],
        env=dict(
            os.environ, CORK_MCP="1", PYTHONPATH=str(tmp_path), TRIPWIRE=str(tripwire)
        ),
    )
    try:
        wait(base)
        yield
    finally:
        proc.terminate()
        proc.wait(timeout=20)
        assert not tripwire.exists()


def post(client, path, **body):
    r = client.post(
        "/api/" + path, json=body, headers={"Idempotency-Key": uuid.uuid4().hex}
    )
    assert r.is_success, (path, r.status_code)
    return r.json()


def login(base, name="owner"):
    c = httpx.Client(base_url=base, headers={"x-cork": "1"}, trust_env=False)
    c.headers["x-csrf"] = post(c, "login", name=name, password=password)["csrf"]
    return c


def bearer(base, grant):
    return httpx.Client(
        base_url=base,
        headers={"authorization": "Bearer " + grant["token"]},
        trust_env=False,
    )


def cli(base, grant, *args, **data):
    p = subprocess.run(
        ["corkctl", base + "/mcp", *args],
        input=json.dumps(data),
        capture_output=True,
        text=True,
        env=dict(os.environ, JOINERY_TOKEN=grant["token"]),
        timeout=30,
    )
    assert p.returncode == 0, p.stderr
    result = json.loads(p.stdout)
    return result["structuredContent"] if args else {t["name"] for t in result["tools"]}


def upload(a, d, key):
    return a.post(
        "/api/upload",
        content=sketch(),
        headers={
            "X-Pin": base64.b64encode(json.dumps(d).encode()).decode(),
            "Idempotency-Key": key,
        },
    )


def scenario(base, code, tmp_path):
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=shutil.which("chromium") or shutil.which("google-chrome")
        )
        page = browser.new_page()
        page.set_default_timeout(6000)
        external = []
        page.on(
            "request",
            lambda r: (
                external.append(r.url) if not r.url.startswith(base + "/") else None
            ),
        )
        page.goto(base)
        page.get_by_label("Setup code", exact=False).fill(code)
        page.get_by_label("Username").fill("owner")
        page.get_by_label("Password", exact=False).fill(password)
        page.get_by_text("Create owner account").click()
        page.get_by_text("Add a first pin").wait_for()
        h = login(base)
        library = post(h, "do/browse")
        s = library["spaces"][0]["id"]
        neighbor = post(h, "do/space", title="Secret space")["result"]["id"]
        other = post(h, "do/board", title="Secret board", space=neighbor)["result"][
            "id"
        ]
        hidden = upload(
            h, dict(board=other, title="Unseen Googie"), "secret-image"
        ).json()["result"]["id"]
        grant = post(
            h, "grant", resource=s, name="Scout", scopes=["create", "add", "propose"]
        )
        a = bearer(base, grant)
        assert cli(base, grant) == {"board", "pin", "remove", "browse", "collect"}
        board = dict(
            title="DynaHail",
            space=s,
            description="Googie architecture research",
            idempotency_key="board-retry",
        )
        b = cli(base, grant, "board", **board)["result"]["id"]
        assert cli(base, grant, "board", **board)["replayed"]
        pin = dict(
            title="Canopy study",
            board=b,
            tags="Googie, shelter",
            note="Look at this roofline",
            source="Synthetic sketch",
            generated=True,
        )
        first = upload(a, pin, "same-pin")
        assert first.is_success, first.text
        p = first.json()["result"]["id"]
        assert upload(a, pin, "same-pin").json()["replayed"]
        link = dict(
            board=b,
            title="Roadside shapes",
            url=origin + "/reference",
            tags="Googie",
            idempotency_key="link-retry",
        )
        l = cli(base, grant, "pin", **link)["result"]["id"]
        assert cli(base, grant, "pin", **link)["replayed"]
        assert len(cli(base, grant, "browse", q="Googie")["pins"]) == 2
        member = post(h, "invite", name="guest", password=password, board=b)
        guest = login(base, "guest")
        post(
            guest, "do/pin", board=b, title="Home project", note="Try a softer palette"
        )
        post(
            h,
            "do/pin",
            board=b,
            title="Facade colors",
            note="Sun-baked terracotta and pale blue",
        )
        for i in range(1, 4):
            hdr = {
                "X-Pin": base64.b64encode(
                    json.dumps(
                        dict(board=b, title=["Orbit", "Portico", "Parasol"][i - 1])
                    ).encode()
                ).decode(),
                "Idempotency-Key": uuid.uuid4().hex,
            }
            assert h.post("/api/upload", headers=hdr, content=sketch(i)).is_success
        readonly = post(h, "grant", resource=b, name="Observer", scopes=[])
        reader = bearer(base, readonly)
        assert cli(base, readonly) == {"browse"}
        assert upload(reader, pin, "denied").status_code == 403
        inbox = library["boards"][0]["id"]
        post(a, "do/collect", board=inbox, pin=p)
        for who in [guest, a, reader]:
            found = post(who, "do/browse", q="Googie", limit=1)
            assert len(found["pins"]) == 1 and found["more"]
            assert not post(who, "do/browse", q="Googie", offset=2)["pins"]
            assert not post(who, "do/browse", q="...")["pins"]
            assert all(
                x not in json.dumps(found) for x in [hidden, other, "Secret", neighbor]
            )
            assert who.post("/api/do/browse", json={"board": other}).status_code == 404
            assert who.get("/api/export/" + other).status_code == 404
            assert who.get(f"/api/media/{other}/{hidden}/master").status_code == 404
            assert who.get(f"/api/media/{b}/{hidden}/master").status_code == 404
            assert who.get("/api/manage").status_code == 403
            assert who.post(
                "/api/do/collect", json={"pin": hidden, "board": b}
            ).status_code in (403, 404)
        for who in [guest, reader]:
            assert inbox not in json.dumps(post(who, "do/browse"))
            assert who.get(f"/api/media/{inbox}/{p}/master").status_code == 404
        assert a.post(
            "/api/do/board",
            json=dict(title="Denied", space=neighbor),
            headers={"Idempotency-Key": "denied-board"},
        ).status_code in (403, 404)
        assert (
            a.post(
                "/api/grant", json=dict(name="Bad", resource=b, scopes=[])
            ).status_code
            == 403
        )
        assert (
            h.post(
                "/api/do/favorite",
                json=dict(board=b, pin=p, value=True),
                headers={"x-csrf": "bad"},
            ).status_code
            == 403
        )
        assert h.get("/api/me", headers={"origin": origin}).status_code == 403
        assert (
            h.get("/api/me", headers={"host": "fake-corkboard.invalid"}).status_code
            == 403
        )
        archive = zipfile.ZipFile(io.BytesIO(reader.get("/api/export/" + b).content))
        catalog = archive.read("catalog.json").decode()
        assert inbox not in catalog and hidden not in catalog
        master = archive.read(p + ".webp")
        assert b"strip-this-metadata" not in master and master.startswith(b"RIFF")
        post(a, "do/board", space=s, title="Inbox")
        page.reload()
        page.get_by_text("＋ Add pin").click()
        expect(page.locator("select[name=board]")).to_have_value("")
        page.keyboard.press("Escape")
        page.get_by_role("button", name="Boards", exact=True).click()
        page.get_by_text("DynaHail", exact=False).first.click()
        page.get_by_role("heading", name="DynaHail").wait_for()
        for w in [390, 820, 1440]:
            page.set_viewport_size({"width": w, "height": 900})
            expect(page.locator("article img")).to_have_count(4)
            for img in page.locator("article img").all():
                img.scroll_into_view_if_needed()
                img.evaluate("img => img.decode()")
            page.evaluate("window.scrollTo(0,0)")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.screenshot(path=str(tmp_path / f"view-{w}.png"), full_page=True)
        page.get_by_label("Search pins").fill("Googie")
        expect(page.locator("article")).to_have_count(2)
        page.get_by_text("Roadside shapes").click()
        page.get_by_text("Open external link", exact=False).wait_for()
        assert page.locator("a[href^=https]").count() == 0
        page.keyboard.press("Escape")
        page.get_by_text("Canopy study").click()
        page.get_by_text("♡ Favorite", exact=True).click()
        page.get_by_text("Agent generated · ♥", exact=True).wait_for()
        assert not post(h, "do/browse", favorites=True)["pins"][0]["approved"]
        assert not post(guest, "do/browse", favorites=True)["pins"]
        post(h, "do/approve", board=b, pin=p, value=True)
        page.get_by_text("＋ Add pin").click()
        page.locator("select[name=board]").select_option(b)
        page.get_by_label("Title", exact=True).fill("Human sketch")
        page.locator("input[type=file]").set_input_files(
            {"name": "paint.png", "mimeType": "image/png", "buffer": sketch(3)}
        )
        page.get_by_role("button", name="Save", exact=True).click()
        page.get_by_text("Human sketch", exact=True).wait_for()
        assert not external, external
        browser.close()
        proposal = post(a, "do/remove", pin=p, board=b)
        assert proposal["review_required"]
        assert reader.get(f"/api/media/{b}/{p}/master").content == master
        decision = dict(proposal=proposal["result"]["proposal_id"], accept=True)
        assert a.post("/api/do/review", json=decision).status_code == 403
        post(h, "do/review", **decision)
        assert reader.get(f"/api/media/{b}/{p}/master").status_code == 404
        assert a.get(f"/api/media/{inbox}/{p}/master").content == master
        assert [v["id"] for v in post(reader, "do/browse", q="Googie")["pins"]] == [l]
        limited = post(h, "grant", name="Reviewer", resource=b, scopes=["propose"])
        removal = post(bearer(base, limited), "do/remove", pin=l, board=b)["result"][
            "proposal_id"
        ]
        post(h, "revoke", id=limited["id"])
        assert not h.post(
            "/api/do/review", json={"proposal": removal, "accept": True}
        ).is_success
        assert post(reader, "do/browse", q="Googie")["pins"][0]["id"] == l
        post(h, "do/review", proposal=removal, accept=False)
        post(h, "revoke", id=readonly["id"])
        post(h, "revoke", id=member["id"])
        for who in [guest, reader]:
            assert who.post("/api/do/browse", json={}).status_code == 401
        return h, a, inbox, p, master


def recovery(base, h, a, b, p, master):
    for who in [h, a]:
        assert who.post(base + "/api/do/browse", json={}).status_code == 401
    fresh = login(base)
    agent = bearer(base, post(fresh, "grant", name="New", resource=b, scopes=[]))
    assert post(agent, "do/browse", q="Canopy")["pins"][0]["approved"]
    assert agent.get(f"/api/media/{b}/{p}/master").content == master


def test_acceptance(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    root = tmp_path / "original"
    restored = tmp_path / "restored"
    with serve(root, base, port, tmp_path):
        result = scenario(base, (root / "setup").read_text().strip(), tmp_path)
        assert subprocess.run(
            ["corkboard", "doctor", "--root", root], capture_output=True
        ).returncode
    with serve(root, base, port, tmp_path):
        assert post(result[1], "do/browse", q="Canopy")["pins"]
    for action, target in [
        ("backup", root),
        ("restore", restored),
        ("doctor", restored),
    ]:
        subprocess.run(
            [
                "corkboard",
                action,
                "--root",
                target,
                "--archive",
                tmp_path / "offline.zip",
            ],
            check=True,
        )
    with serve(restored, base, port, tmp_path):
        recovery(base, *result)
