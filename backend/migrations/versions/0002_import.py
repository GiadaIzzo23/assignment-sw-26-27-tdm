"""Legacy spreadsheet import: staging schema, aliases, run.source.

Revision ID: 0002
"""
from pathlib import Path
from alembic import op

revision = "0002"
down_revision = "0001"

SQL = Path(__file__).resolve().parent.parent / "sql" / "0002_import.sql"

def upgrade() -> None:
    op.execute(SQL.read_text())

PREVIOUS_PLAN_VS_ACTUAL = """
CREATE VIEW tdm.plan_vs_actual AS
SELECT coalesce(p.test_id, r.test_id) AS test_id,
       p.planned_run_id, r.run_id,
       CASE
         WHEN r.run_id IS NULL AND p.status = 'cancelled' THEN 'cancelled'
         WHEN r.run_id IS NULL                            THEN 'not_executed'
         WHEN p.planned_run_id IS NULL                    THEN 'unplanned'
         WHEN p.driver_id IS DISTINCT FROM r.driver_id
           OR p.layout_id  <> r.layout_id
           OR p.setup_id IS DISTINCT FROM r.setup_id
           OR p.expected_laps IS DISTINCT FROM r.expected_laps THEN 'modified'
         ELSE 'as_planned'
       END AS outcome,
       p.driver_id AS planned_driver_id, r.driver_id AS actual_driver_id,
       p.setup_id  AS planned_setup_id,  r.setup_id  AS actual_setup_id
FROM tdm.planned_run p
FULL JOIN tdm.run r ON r.planned_run_id = p.planned_run_id;
"""


def downgrade() -> None:
    op.execute("DROP SCHEMA staging CASCADE")
    op.execute("DROP TABLE tdm.alias")
    op.execute("DROP VIEW tdm.plan_vs_actual")
    op.execute("ALTER TABLE tdm.run DROP COLUMN source")
    op.execute(PREVIOUS_PLAN_VS_ACTUAL)
