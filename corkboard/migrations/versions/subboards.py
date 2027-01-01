"""Keep flat boards at the root. The first board in each c001 space was its Inbox."""

from alembic import op

revision = "c002"
down_revision = "c001"


def upgrade():
    c = op.get_bind()
    c.exec_driver_sql(
        "ALTER TABLE boards ADD COLUMN parent TEXT REFERENCES boards(id) ON DELETE RESTRICT"
    )
    c.exec_driver_sql(
        "ALTER TABLE boards ADD COLUMN inbox INTEGER NOT NULL DEFAULT 0 CHECK(inbox IN (0,1))"
    )
    c.exec_driver_sql(
        "UPDATE boards SET inbox=1 WHERE rowid IN (SELECT min(rowid) FROM boards GROUP BY space)"
    )
    c.exec_driver_sql("CREATE UNIQUE INDEX one_inbox ON boards(space) WHERE inbox=1")
    c.exec_driver_sql("CREATE INDEX children ON boards(parent)")
    c.exec_driver_sql("""
        CREATE TRIGGER board_parent BEFORE INSERT ON boards
        WHEN NEW.parent IS NOT NULL AND
            (NEW.inbox OR NEW.parent=NEW.id OR NOT EXISTS (
                SELECT 1 FROM boards WHERE id=NEW.parent AND space=NEW.space
                AND parent IS NULL AND inbox=0))
        BEGIN SELECT RAISE(ABORT, 'Invalid board parent'); END
    """)
    c.exec_driver_sql("""
        CREATE TRIGGER fixed_board_position BEFORE UPDATE OF id,space,parent,inbox ON boards
        BEGIN SELECT RAISE(ABORT, 'Board placement is immutable'); END
    """)
