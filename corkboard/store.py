import json
import time
import uuid
from dataclasses import asdict

from joinery import auth
from joinery.commands import IdempotencyRecord
from joinery.errors import AppError


def uid():
    return uuid.uuid4().hex


def sql(c, s, *a):
    return c.exec_driver_sql(s, a)


def check(test, status=404):
    if not test:
        raise AppError(
            status,
            {
                404: "NOT_FOUND",
                401: "UNAUTHENTICATED",
                403: "FORBIDDEN",
                409: "CONFLICT",
                429: "RATE_LIMITED",
            }.get(status, "INVALID_INPUT"),
            "Request refused",
        )


roles = {
    "owner": frozenset(
        ["read", "add", "create", "propose", "manage", "curate", "star"]
    ),
    "member": frozenset(["read", "add", "star"]),
}


def human(c, id):
    p = sql(c, "select * from people where id=? and active", id).first()
    check(p, 401)
    return auth.resolve_human_actor(
        user_id=id,
        role="owner" if id == "owner" else "member",
        disabled=False,
        role_scopes=roles,
        resource_grants=None if id == "owner" else frozenset([p.board]),
    )


def agent(c, id, now=None):
    row = sql(
        c, "select * from agents where id=? and expires>?", id, now or time.time()
    ).first()
    check(row, 401)
    sponsor = human(c, "owner")
    resources = {
        row.resource,
        *sql(c, "select id from boards where space=?", row.resource).scalars(),
    }
    return auth.resolve_agent_actor(
        agent_id=id,
        credential_id=id,
        sponsor_id=sponsor.id,
        agent_disabled=False,
        sponsor_disabled=False,
        sponsor_role="owner",
        role_scopes=roles,
        agent_scopes=frozenset(row.scope.split()),
        agent_resources=frozenset(resources),
    )


def refresh(c, a):
    return agent(c, a.id) if a.credential_id else human(c, a.id)


def space(c, title):
    s = uid()
    sql(c, "insert into spaces values(?,?)", s, title)
    sql(
        c,
        "insert into boards(id,space,title,description,creator,inbox) values(?,?,?,?,?,1)",
        uid(),
        s,
        "Inbox",
        "Unsorted ideas",
        "owner",
    )
    return s


class Store:
    def append(self, c, event):
        sql(c, "insert into audit values(?)", json.dumps(asdict(event)))

    def lookup(self, c, *, actor_kind, actor_id, operation, key_sha256, now):
        d = sql(
            c,
            "select data from receipts where kind=? and actor=? and operation=? and key=? and expires>?",
            actor_kind,
            actor_id,
            operation,
            key_sha256,
            now,
        ).scalar()
        return IdempotencyRecord(**json.loads(d)) if d else None

    def store(self, c, record):
        sql(
            c,
            "insert or replace into receipts values(?,?,?,?,?,?)",
            record.actor_kind,
            record.actor_id,
            record.operation,
            record.key_sha256,
            record.expires_at,
            json.dumps(asdict(record)),
        )

    def purge_expired(self, c, *, now, limit=25):
        return sql(
            c,
            "delete from receipts where rowid in(select rowid from receipts where expires<=? limit ?)",
            now,
            limit,
        ).rowcount

    def requires_review(self, actor, command, staged):
        return command.operation == "remove" and bool(actor.credential_id)

    def file_proposal(self, ctx, command, staged, **kw):
        id = uid()
        sql(
            ctx.conn,
            "insert into proposals values(?,?,?,'pending')",
            id,
            staged.entity_id,
            ctx.actor.id,
        )
        return {"proposal_id": id}
