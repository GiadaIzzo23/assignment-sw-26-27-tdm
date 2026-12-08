"""Alembic environment: migrations are plain SQL files run in a transaction."""
from alembic import context
from sqlalchemy import create_engine

from app.config import settings

def run_migrations_online() -> None:
    engine = create_engine(settings.sqlalchemy_url)
    with engine.connect() as connection:
        context.configure(connection=connection, version_table_schema="public")
        with context.begin_transaction():
            context.run_migrations()

run_migrations_online()
