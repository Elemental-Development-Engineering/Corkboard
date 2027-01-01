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
        nested(base, page, tmp_path, h, a, grant, guest, reader, s, b, p, other, inbox)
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
    restored = post(fresh, "do/browse", q="Tailfins")
    vehicles = next(x for x in restored["boards"] if x["title"] == "Vehicles")
    assert any(
        row["id"] == vehicles["parent"] and row["title"] == "DynaHail"
        for row in restored["boards"]
    )
    assert fresh.get(
        f"/api/media/{vehicles['id']}/{restored['pins'][0]['id']}/master"
    ).is_success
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


def motif(kind):
    """Original geometric shapes for the local browser drill."""
    image = Image.new("RGB", (600, 360), "#f7dfbc")
    d = ImageDraw.Draw(image)
    dark = "#25433f"
    if kind == "car":
        d.ellipse((337, 34, 516, 213), fill="#ee945b")
        d.polygon(
            [
                (50, 150),
                (202, 170),
                (270, 105),
                (385, 110),
                (440, 170),
                (540, 184),
                (555, 232),
                (70, 232),
            ],
            fill="#397271",
        )
        d.polygon([(230, 167), (276, 117), (366, 120), (412, 167)], fill="#d7eae1")
        d.line((48, 147, 545, 204), fill=dark, width=7)
        for x in (158, 453):
            d.ellipse((x - 44, 192, x + 44, 280), fill=dark)
            d.ellipse((x - 25, 211, x + 25, 261), fill="#faf1da")
        d.line((50, 282, 556, 282), fill=dark, width=4)
    elif kind == "sign":
        d.rectangle((0, 0, 600, 360), fill="#25534e")
        d.polygon([(42, 103), (565, 46), (508, 286), (72, 255)], fill="#f2d8a7")
        for x in range(140, 470, 90):
            d.polygon(
                [
                    (x, 82),
                    (x + 11, 151),
                    (x + 47, 167),
                    (x + 11, 180),
                    (x, 244),
                    (x - 11, 180),
                    (x - 47, 167),
                    (x - 11, 151),
                ],
                fill="#bf5636",
            )
    elif kind == "portrait":
        d.rectangle((0, 0, 600, 360), fill="#df916a")
        d.ellipse((176, 24, 420, 268), fill=dark)
        d.ellipse((220, 65, 381, 253), fill="#ffdda7")
        d.rectangle((204, 114, 398, 167), fill=dark)
        d.line((242, 124, 224, 151), fill="white", width=9)
        d.ellipse((127, 238, 472, 484), fill=dark)
    else:
        return sketch(1)
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


def nested(base, page, tmp_path, h, a, grant, guest, reader, s, b, p, other, inbox):
    from concurrent.futures import ThreadPoolExecutor

    payload = dict(
        space=s,
        parent=b,
        title="Vehicles",
        description="Silhouettes & paint",
        idempotency_key="vehicles",
    )
    vehicles = cli(base, grant, "board", **payload)["result"]["id"]
    assert cli(base, grant, "board", **payload)["replayed"]

    def create(parent, key="shared-retry", client=a):
        return client.post(
            "/api/do/board",
            headers={"Idempotency-Key": key},
            json=dict(space=s, title="Characters", parent=parent),
        )

    with ThreadPoolExecutor(4) as pool:
        results = list(pool.map(create, [b] * 4))
    assert sorted(r.json()["replayed"] for r in results) == [False, True, True, True]
    characters = results[0].json()["result"]["id"]
    for parent in [vehicles, characters, inbox]:
        assert create(parent).status_code == 422
    for who in [h, a]:
        assert create(other, client=who).status_code == 404
    assert create("unknown").status_code == 404
    signs = post(a, "do/board", space=s, parent=b, title="Signage & branding")[
        "result"
    ]["id"]

    def add(board, title, kind):
        r = a.post(
            "/api/upload",
            content=motif(kind),
            headers={
                "X-Pin": base64.b64encode(
                    json.dumps(dict(board=board, title=title, generated=True)).encode()
                ).decode(),
                "Idempotency-Key": uuid.uuid4().hex,
            },
        )
        assert r.is_success
        return r.json()["result"]["id"]

    car = add(vehicles, "Tailfins", "car")
    sign = add(signs, "Starbursts", "sign")
    add(characters, "Test pilot", "portrait")
    post(a, "do/pin", board=vehicles, title="Palette", note="Sea glass and apricot")
    post(a, "do/pin", board=vehicles, title="Motor study", url=origin + "/vehicles")
    member = post(h, "invite", name="driver", password=password, board=vehicles)
    driver = login(base, "driver")
    limited = post(h, "grant", name="Mechanic", resource=vehicles, scopes=["add"])
    mechanic = bearer(base, limited)
    post(
        driver,
        "do/pin",
        board=vehicles,
        title="Design notes",
        note="Keep the long roofline",
    )
    for who, allowed, image, denied, secret, title, term in [
        (guest, b, p, vehicles, car, "Vehicles", "Tailfins"),
        (reader, b, p, vehicles, car, "Vehicles", "Tailfins"),
        (driver, vehicles, car, b, p, "DynaHail", "Canopy"),
        (mechanic, vehicles, car, b, p, "DynaHail", "Canopy"),
    ]:
        result = post(who, "do/browse")
        assert [r["id"] for r in result["boards"]] == [allowed]
        assert "parent" not in result["boards"][0]
        assert image in [i["id"] for i in result["pins"]]
        assert not post(who, "do/browse", q=term)["pins"]
        assert not post(who, "do/browse", q="Starbursts")["pins"]
        assert who.get(f"/api/media/{allowed}/{image}/master").is_success
        z = zipfile.ZipFile(io.BytesIO(who.get("/api/export/" + allowed).content))
        assert image + ".webp" in z.namelist()
        assert "parent" not in json.loads(z.read("catalog.json"))["board"]
        for hidden in [denied, secret, title, signs, sign, "Signage", "Starbursts", s]:
            assert (
                hidden not in json.dumps(result)
                and hidden not in z.read("catalog.json").decode()
            )
        for target, pin in [(denied, secret), (signs, sign)]:
            assert who.post("/api/do/browse", json={"board": target}).status_code == 404
            assert who.get("/api/export/" + target).status_code == 404
            assert who.get(f"/api/media/{target}/{pin}/small-v1").status_code == 404
            assert pin + ".webp" not in z.namelist()
            assert who.post(
                "/api/do/collect", json=dict(board=allowed, pin=pin)
            ).status_code in (403, 404)
        assert create(b, client=who).status_code == 403
    assert not post(a, "do/browse", board=b, q="Tailfins")["pins"]
    assert len(post(a, "do/browse", q="Tailfins")["pins"]) == 1
    z = zipfile.ZipFile(io.BytesIO(h.get("/api/export/" + b).content))
    assert car + ".webp" not in z.namelist()
    assert vehicles not in z.read("catalog.json").decode()
    # A pin explicitly filed twice remains available on the other board after review.
    post(a, "do/collect", pin=p, board=vehicles)
    assert mechanic.get(f"/api/media/{vehicles}/{p}/master").is_success
    change = post(a, "do/remove", pin=p, board=vehicles)
    assert change["review_required"] and post(driver, "do/browse", q="Canopy")["pins"]
    post(h, "do/review", proposal=change["result"]["proposal_id"], accept=True)
    assert not post(driver, "do/browse", q="Canopy")["pins"]
    assert reader.get(f"/api/media/{b}/{p}/master").is_success
    page.reload()
    page.get_by_role("button", name="Boards", exact=True).click()
    expect(page.locator(".folders")).to_be_visible()
    expect(page.locator(".folders")).not_to_contain_text("Vehicles")
    page.locator(".folder").filter(has_text="DynaHail").click()
    page.get_by_text("＋ Subboard").click()
    page.get_by_label("Title", exact=True).fill("Architecture")
    page.get_by_role("button", name="Save", exact=True).click()
    page.get_by_role("heading", name="Architecture", exact=True).wait_for()
    architecture = next(
        row["id"]
        for row in post(a, "do/browse")["boards"]
        if row["title"] == "Architecture"
    )
    add(architecture, "Cantilever", "roof")
    page.get_by_role("button", name="DynaHail", exact=True).click()
    for w in [1440, 390]:
        page.set_viewport_size({"width": w, "height": 960})
        for name in ["parent", "vehicles"]:
            if name == "parent":
                expect(page.locator(".folder img")).to_have_count(4)
                expect(page.locator("article")).to_have_count(8)
            else:
                expect(page.locator("article")).to_have_count(4)
                expect(page.locator(".folder")).to_have_count(0)
                expect(page.get_by_text("＋ Subboard")).to_have_count(0)
                expect(page.get_by_label("Breadcrumb")).to_contain_text("Vehicles")
            for img in page.locator("img").all():
                img.scroll_into_view_if_needed()
                img.evaluate("i=>i.decode()")
            page.evaluate("window.scrollTo(0,0)")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            page.screenshot(path=str(tmp_path / f"{name}-{w}.png"), full_page=True)
            if name == "parent":
                page.locator(".folder").filter(has_text="Vehicles").click()
            else:
                page.get_by_role("button", name="DynaHail", exact=True).click()
    child = page.context.browser.new_page(viewport={"width": 390, "height": 844})
    child.goto(base)
    child.get_by_label("Username").fill("driver")
    child.get_by_label("Password", exact=False).fill(password)
    child.get_by_text("Sign in", exact=True).click()
    child.get_by_role("button", name="Boards", exact=True).click()
    expect(child.locator(".folder")).to_have_count(1)
    child.locator(".folder").click()
    child.get_by_role("heading", name="Vehicles").wait_for()
    expect(child.locator("body")).not_to_contain_text("DynaHail")
    child.close()
    for credential, client in [(member, driver), (limited, mechanic)]:
        post(h, "revoke", id=credential["id"])
        assert client.get("/api/export/" + vehicles).status_code == 401
        assert client.get(f"/api/media/{vehicles}/{car}/master").status_code == 401
        assert client.post("/api/do/browse", json={}).status_code == 401
