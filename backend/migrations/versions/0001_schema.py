"""Initial TDM schema: tables, constraints, views, triggers.

Revision ID: 0001
"""
from pathlib import Path
from alembic import op

revision = "0001"
down_revision = None

SQL = Path(__file__).resolve().parent.parent / "sql" / "0001_schema.sql"

def upgrade() -> None:
    op.execute(SQL.read_text())

def downgrade() -> None:
    op.execute("DROP SCHEMA tdm CASCADE")
