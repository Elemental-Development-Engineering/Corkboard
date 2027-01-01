import hashlib
import json
from dataclasses import replace
from typing import Annotated

from joinery.commands import CommandResult
from joinery.contracts.registry import ApplicationRegistry, OperationSpec
from joinery.ingest import save_link
from joinery.search import compile_fts_query
from pydantic import BaseModel, ConfigDict, Field

from .store import agent, check, refresh, space, sql, uid

Title = Annotated[str, Field(min_length=1, max_length=120)]
Text = Annotated[str, Field(max_length=1000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Space(Input):
    title: Title


class Board(Space):
    parent: Title | None = Field(
        None,
        description="Optional accessible top-level board ID in this space. Inbox cannot contain subboards.",
    )
    space: Title
    description: Text = ""


class Pin(Space):
    board: Title
    description: Text = ""
    note: Text = ""
    url: Text = ""
    source: Text = ""
    tags: Text = ""
    generated: bool = False


class Member(Input):
    board: Title
    pin: Title


class Mark(Member):
    value: bool


class Decision(Input):
    proposal: Title
    accept: bool


class Browse(Input):
    board: Text = ""
    q: Text = ""
    favorites: bool = False
    offset: int = Field(0, ge=0, le=1000000)
    limit: int = Field(12, ge=1, le=20)


class Receipt(BaseModel):
    id: str


class Page(BaseModel):
    boards: list[dict]
    spaces: list[dict]
    pins: list[dict]
    more: bool


def visible(c, a, b, p=None):
    check(a.can_access_resource(b))
    row = sql(c, "select space from boards where id=?", b).first()
    check(row)
    if p:
        check(sql(c, "select 1 from membership where board=? and pin=?", b, p).scalar())
    return row.space


def browse(c, a, board="", q="", favorites=False, offset=0, limit=12):
    if board:
        visible(c, a, board)
    grants = (
        json.dumps(sorted(a.resource_grants)) if a.resource_grants is not None else None
    )
    spaces = [
        dict(r)
        for r in sql(
            c,
            "select * from spaces where ? is null or id in(select value from json_each(?))",
            grants,
            grants,
        ).mappings()
    ]
    boards = []
    for r in sql(
        c,
        """select b.id,b.space,b.title,b.description,b.creator,b.parent,b.inbox, (select m.pin from membership m join pins p on p.id=m.pin
 where m.board=b.id and p.ref is not null order by m.rowid desc limit 1) cover
 from boards b where ? is null or b.id in(select value from json_each(?)) order by b.rowid desc""",
        grants,
        grants,
    ).mappings():
        item = dict(r)
        if not a.can_access_resource(r.space):
            item.pop("space")
        if r.parent is None or not a.can_access_resource(r.parent):
            item.pop("parent")
        boards.append(item)
    allowed = json.dumps([board] if board else [b["id"] for b in boards])
    args = [a.id, allowed]
    where = ""
    if favorites:
        where += " and s.pin is not null"
    if q.strip():
        where += " and p.id in(select id from terms where terms match ?)"
        args.append(compile_fts_query(q) or '""')
    rows = (
        sql(
            c,
            """select p.*,s.pin is not null favorite,json_group_array(m.board) boards
 from membership m join pins p on p.id=m.pin left join stars s on s.pin=p.id and s.person=?
 where m.board in(select value from json_each(?))"""
            + where
            + " group by p.id order by p.rowid desc limit ? offset ?",
            *args,
            limit + 1,
            offset,
        )
        .mappings()
        .all()
    )
    pins = []
    for r in rows[:limit]:
        item = dict(r)
        item["boards"] = json.loads(item["boards"])
        item["image"] = bool(item.pop("ref"))
        pins.append(item)
    return dict(spaces=spaces, boards=boards, pins=pins, more=len(rows) > limit)


def query(engine, a, **kw):
    with engine.connect() as c:
        return browse(c, refresh(c, a), **kw)


def media(c, a, b, p, v, assets):
    visible(c, a, b, p)
    ref = sql(c, "select ref from pins where id=?", p).scalar()
    check(ref and v in ("small-v1", "large-v1", "master"))
    return assets.resolve(c, replace(a, resource_grants=frozenset([p])), ref, v)[0]


class Change:
    requires_expected_revision = False
    variants = None

    def __init__(self, op, data):
        self.operation = op
        self.data = data
        self.required_scopes = registry.get(op).required_scopes
        self.human_only = registry.get(op).human_only

    def target_resource_id(self):
        return getattr(self.data, "board", getattr(self.data, "space", None))

    def fingerprint_payload(self):
        return dict(
            self.data.model_dump(exclude_none=True),
            image=hashlib.sha256(self.variants["master"]).hexdigest()
            if self.variants
            else None,
        )

    def authorize(self, ctx):
        c, a, d = ctx.conn, ctx.actor, self.data
        if isinstance(d, Board):
            check(sql(c, "select 1 from spaces where id=?", d.space).scalar())
            if d.parent is not None:
                check(visible(c, a, d.parent) == d.space)
                check(
                    sql(
                        c,
                        "select 1 from boards where id=? and parent is null and inbox=0",
                        d.parent,
                    ).scalar(),
                    422,
                )
        if hasattr(d, "board"):
            target = visible(c, a, d.board)
            if self.operation == "collect":
                check(
                    any(
                        a.can_access_resource(r.board)
                        for r in sql(
                            c,
                            "select board from membership join boards on boards.id=board where pin=? and space=?",
                            d.pin,
                            target,
                        )
                    )
                )
            elif isinstance(d, Member):
                visible(c, a, d.board, d.pin)

    def execute(self, ctx):
        c, a, d, op = ctx.conn, ctx.actor, self.data, self.operation
        id = uid()
        if op in ("board", "pin"):
            if a.credential_id:
                creator = (
                    "Agent · "
                    + sql(c, "select name from agents where id=?", a.id).scalar()
                )
            else:
                creator = sql(c, "select name from people where id=?", a.id).scalar()
        if op == "space":
            id = space(c, d.title)
        elif op == "board":
            sql(
                c,
                "insert into boards(id,space,title,description,creator,parent) values(?,?,?,?,?,?)",
                id,
                d.space,
                d.title,
                d.description,
                creator,
                d.parent,
            )
        elif op == "pin":
            origin = (
                ("Agent generated" if d.generated else "Agent discovered")
                if a.credential_id
                else "Human"
            )
            url = save_link(d.url) if d.url else ""
            sql(
                c,
                "insert into pins values(?,?,?,?,?,?,?,?,?,null,0)",
                id,
                d.title,
                d.description,
                d.note,
                url,
                d.source,
                d.tags,
                origin,
                creator,
            )
            if self.variants and not self.dry:
                self.queue.enqueue(c, a, d.board, "verify", {"pin": id})
                ref = self.assets.attach(c, id, self.variants, origin)
                sql(c, "update pins set ref=? where id=?", ref, id)
            sql(
                c,
                "insert into terms values(?,?)",
                id,
                " ".join(
                    [d.title, d.description, d.note, d.source, d.tags, url, origin]
                ),
            )
            sql(c, "insert into membership values(?,?,?)", uid(), d.board, id)
        elif op == "collect":
            id = d.pin
            sql(c, "insert or ignore into membership values(?,?,?)", uid(), d.board, id)
        elif op == "remove":
            id = sql(
                c,
                "delete from membership where board=? and pin=? returning id",
                d.board,
                d.pin,
            ).scalar()
        elif op == "favorite":
            id = d.pin
            if d.value:
                sql(c, "insert or ignore into stars values(?,?)", a.id, id)
            else:
                sql(c, "delete from stars where person=? and pin=?", a.id, id)
        elif op == "approve":
            id = d.pin
            sql(c, "update pins set approved=? where id=?", d.value, id)
        elif op == "review":
            id = d.proposal
            row = sql(
                c, "select * from proposals where id=? and status='pending'", id
            ).first()
            check(row, 409)
            if d.accept:
                actor = agent(c, row.agent)
                b = sql(
                    c, "select board from membership where id=?", row.member
                ).scalar()
                check(
                    b and actor.has_scope("propose") and actor.can_access_resource(b),
                    409,
                )
                sql(c, "delete from membership where id=?", row.member)
            sql(
                c,
                "update proposals set status=? where id=?",
                "approved" if d.accept else "rejected",
                id,
            )
        else:
            check(False, 403)
        return CommandResult(op, id, None, {"id": id}, self.target_resource_id())


registry = ApplicationRegistry()
registry.register(
    OperationSpec(
        "browse",
        1,
        "Browse",
        "Visible boards include parent when accessible. Search pins using q. Supply board for direct pins only, excluding descendants.",
        Browse,
        Page,
        read_only=True,
        required_scopes=("read",),
        query_handler=query,
        supports_idempotency=False,
        supports_dry_run=False,
    )
)


def register(op, model, scope, description):
    registry.register(
        OperationSpec(
            op,
            1,
            op.title(),
            description,
            model,
            Receipt,
            required_scopes=(scope,),
            human_only=scope in ("manage", "curate", "star"),
            may_require_review=op == "remove",
            command_factory=lambda data: Change(op, data),
        )
    )


register("space", Space, "manage", "Create a private space")
register(
    "board",
    Board,
    "create",
    "Create a board in a granted space. Optional parent creates a subboard under a top-level non-Inbox board. Supply idempotency_key.",
)
register(
    "pin",
    Pin,
    "add",
    "Save a note or inert link on a board. Supply idempotency_key. Use raw REST upload for local images.",
)
register(
    "collect",
    Member,
    "add",
    "Add a visible pin to another authorized board in the same space",
)
register(
    "remove", Member, "propose", "Propose removing one membership for owner review"
)
register("favorite", Mark, "star", "Change a personal favorite")
register("approve", Mark, "curate", "Change owner approval")
register("review", Decision, "manage", "Decide on a membership removal")
