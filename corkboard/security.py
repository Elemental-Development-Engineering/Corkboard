import time
from typing import Literal

from fastapi import Request
from fastapi.responses import JSONResponse
from joinery import auth
from joinery.db.engine import WRITE_OPTIONS

from .catalog import Input, Title, visible
from .store import agent, check, human, space, sql, uid


class Credentials(Input):
    model_config = {"str_strip_whitespace": False}
    name: Title
    password: str
    code: str = ""


class Invite(Credentials):
    board: Title


class Grant(Input):
    name: Title
    resource: Title
    scopes: list[Literal["add", "create", "propose"]]


class Revoke(Input):
    id: Title


def session(c, r):
    key = auth.hash_session_token(r.cookies.get("cork", ""))
    row = sql(
        c, "select * from sessions where hash=? and expires>?", key, time.time()
    ).first()
    check(row, 401)
    if r.method != "GET":
        check(auth.csrf_matches(row.csrf, r.headers.get("x-csrf")), 403)
    return row


def authenticate(c, r):
    present, token = auth.extract_bearer_token(r.scope["headers"])
    if present:
        check("cookie" not in r.headers, 401)
        parsed = auth.parse_agent_token(token, expected_prefix="cb")
        check(parsed, 401)
        secret = sql(
            c, "select secret from agents where id=?", parsed.credential_id
        ).scalar()
        check(auth.agent_token_matches(secret, parsed.secret), 401)
        return agent(c, parsed.credential_id)
    return human(c, session(c, r).person)


def owner(c, r):
    a = authenticate(c, r)
    auth.require_human_actor(a)
    auth.require_scopes(a, ["manage"])
    return a


def provision(c, d, id, board):
    name = auth.normalize_username(d.name)
    check(
        not auth.username_errors(name, ())
        and not auth.password_errors(d.password, name, ()),
        422,
    )
    check(not sql(c, "select id from people where name=?", name).scalar(), 409)
    sql(
        c,
        "insert into people(id,name,password,board) values(?,?,?,?)",
        id,
        name,
        auth.hash_password(d.password),
        board,
    )


def routes(app, engine, setup, secure):
    writer = engine.execution_options(**WRITE_OPTIONS)
    limiter = auth.SlidingWindowLimiter(12, 60)

    @app.get("/api/me")
    def me(r: Request):
        with engine.connect() as c:
            if not sql(c, "select 1 from people").scalar():
                return {"setup": True}
            s = session(c, r)
            a = human(c, s.person)
            return dict(
                csrf=s.csrf,
                owner=a.id == "owner",
                name=sql(c, "select name from people where id=?", a.id).scalar(),
            )

    @app.post("/api/login")
    def login(d: Credentials, r: Request):
        check(r.headers.get("x-cork") == "1", 403)
        check(limiter.consume("login") is None, 429)
        with writer.begin() as c:
            fresh = not sql(c, "select 1 from people").scalar()
            if fresh:
                check(setup.verify(d.code), 401)
                provision(c, d, "owner", None)
                space(c, "Home")
            p = sql(
                c,
                "select * from people where name=? and active",
                auth.normalize_username(d.name),
            ).first()
            if not p:
                auth.dummy_verify(d.password)
            check(p and auth.verify_password(p.password, d.password).ok, 401)
            s = auth.generate_session_tokens()
            sql(c, "delete from sessions where expires<=?", time.time())
            sql(
                c,
                "insert into sessions values(?,?,?,?)",
                auth.hash_session_token(s.raw_token),
                p.id,
                s.csrf_token,
                time.time() + 86400,
            )
        if fresh:
            setup.discard()
        res = JSONResponse({"csrf": s.csrf_token})
        res.set_cookie(
            "cork",
            s.raw_token,
            httponly=True,
            samesite="strict",
            secure=secure,
            max_age=86400,
        )
        return res

    @app.post("/api/logout")
    def logout(r: Request):
        with writer.begin() as c:
            sql(c, "delete from sessions where hash=?", session(c, r).hash)
        res = JSONResponse({})
        res.delete_cookie("cork")
        return res

    @app.post("/api/invite")
    def invite(d: Invite, r: Request):
        with writer.begin() as c:
            visible(c, owner(c, r), d.board)
            id = uid()
            provision(c, d, id, d.board)
            return {"id": id}

    @app.post("/api/grant")
    def grant(d: Grant, r: Request):
        with writer.begin() as c:
            a = owner(c, r)
            if not sql(c, "select 1 from spaces where id=?", d.resource).scalar():
                visible(c, a, d.resource)
                check("create" not in d.scopes, 422)
            t = auth.generate_agent_token(prefix="cb")
            sql(
                c,
                "insert into agents values(?,?,?,?,?,?)",
                t.credential_id,
                d.name,
                t.secret_sha256,
                " ".join(["read", *d.scopes]),
                d.resource,
                time.time() + 30 * 86400,
            )
            return {"token": t.raw_token, "id": t.credential_id}

    @app.post("/api/revoke")
    def revoke(d: Revoke, r: Request):
        with writer.begin() as c:
            owner(c, r)
            check(d.id != "owner", 403)
            sql(c, "delete from agents where id=?", d.id)
            sql(c, "update people set active=0 where id=?", d.id)
            sql(c, "delete from sessions where person=?", d.id)
            return {}

    @app.get("/api/manage")
    def manage(r: Request):
        with engine.connect() as c:
            owner(c, r)
            return {
                "access": [
                    dict(row)
                    for row in sql(
                        c,
                        "select id,name,resource,scope from agents union all select id,name,board,'Household' from people where active and id!='owner'",
                    ).mappings()
                ],
                "pending": [
                    dict(row)
                    for row in sql(
                        c,
                        """select x.id,x.agent,m.board board_id,m.pin pin_id,b.title board,p.title pin from proposals x left join membership m on m.id=x.member left join boards b on b.id=m.board left join pins p on p.id=m.pin where x.status='pending'""",
                    ).mappings()
                ],
            }
