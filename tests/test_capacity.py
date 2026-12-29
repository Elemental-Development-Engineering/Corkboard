from types import SimpleNamespace
import pytest
from joinery.assets import Assets
from joinery.jobs import Queue
from joinery.db.engine import create_db_engine, WRITE_OPTIONS
from joinery.db.migrations import upgrade_database
from joinery.lock import InstanceLock
from joinery.storage import preflight_data_dir
from corkboard.catalog import registry
from corkboard.server import PACKAGE
from corkboard.store import space, sql, human


def test_full_queue_writes_no_bytes(tmp_path):
    preflight_data_dir(tmp_path)
    db = tmp_path / "db/reference.sqlite3"
    engine = create_db_engine(db)
    with InstanceLock(tmp_path) as lock:
        upgrade_database(
            engine, db, PACKAGE / "migrations", instance_lock=lock, data_dir=tmp_path
        )
        q = Queue(engine, lambda *args: True, capacity=1)
        with engine.execution_options(**WRITE_OPTIONS).begin() as c:
            space(c, "Private")
            sql(c, "insert into people values('owner','user','unused',null,1)")
            a = human(c, "owner")
            board = sql(c, "select id from boards").scalar()
            q.enqueue(c, a, board, "verify", {})
        cmd = registry.build_command("pin", dict(board=board, title="One"))
        cmd.variants = {"master": b"bytes"}
        cmd.dry = False
        cmd.queue = q
        cmd.assets = Assets(tmp_path)
        with (
            pytest.raises(OverflowError),
            engine.execution_options(**WRITE_OPTIONS).begin() as c,
        ):
            cmd.execute(SimpleNamespace(conn=c, actor=a))
        assert not cmd.assets.directory.exists()
        with engine.connect() as c:
            assert not sql(c, "select id from pins").first()
    engine.dispose()
