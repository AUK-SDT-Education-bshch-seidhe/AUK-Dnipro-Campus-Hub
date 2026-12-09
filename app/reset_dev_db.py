"""Wipe the local database and load a fresh seed: python -m app.reset_dev_db

For development only: the script refuses a non-local database and ENVIRONMENT=production.
The tables stay (alembic_version too), only their rows are deleted, so no migration is needed after it.
"""
import sys

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.config import BASE_DIR, settings
from app.database import Base, SessionLocal
from app.seed import SEED_PASSWORD, seed


def is_local_database() -> bool:
    url = settings.database_url.lower()
    return "localhost" in url or "127.0.0.1" in url


def is_migrated(session) -> bool:
    # the seed writes rows for the newest models, so the tables must be at the newest migration
    head = ScriptDirectory.from_config(Config(str(BASE_DIR / "alembic.ini"))).get_current_head()
    return MigrationContext.configure(session.connection()).get_current_revision() == head


def wipe(session) -> None:
    # one TRUNCATE for every table: CASCADE handles the foreign keys, RESTART IDENTITY starts ids from 1;
    # no commit here: the seed commits it, so a failed seed leaves the old data in place
    tables = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
    session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


if __name__ == "__main__":
    if settings.is_production or not is_local_database():
        sys.exit("Refused: this is not a local development database.")
    if input("Delete ALL data in the local database and seed it again? Type reset: ").strip() != "reset":
        sys.exit("Cancelled, nothing changed.")
    with SessionLocal() as session:
        if not is_migrated(session):
            sys.exit("The database is behind the code. Run alembic upgrade head first.")
        wipe(session)
        seed(session)
    print(f"Done. Log in as student@, leader@, staff@ or admin@{settings.allowed_email_domain}, "
          f"password {SEED_PASSWORD}")
