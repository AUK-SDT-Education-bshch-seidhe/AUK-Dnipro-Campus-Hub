import os

# must happen before any app import, so the app's engine and Alembic both use the test database
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://campus:campus@localhost:5433/campus_hub_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, make_url, text  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402

ALEMBIC_INI = Path(__file__).resolve().parent.parent / "alembic.ini"


def create_test_database():
    url = make_url(TEST_DATABASE_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database})
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session", autouse=True)
def database():
    create_test_database()
    cfg = Config(str(ALEMBIC_INI))
    # round trip once, so a broken downgrade() fails the test run
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    tables = ", ".join(t.name for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client():
    return TestClient(app, follow_redirects=False)


@pytest.fixture
def session():
    with SessionLocal() as s:
        yield s


def email(name: str) -> str:
    return f"{name}@{settings.allowed_email_domain}"


@pytest.fixture
def registered(client):
    """A registered user and a bearer header for them."""
    data = {"email": email("student"), "password": "secret123", "full_name": "Test Student"}
    client.post("/api/auth/register", json=data)
    token = client.post(
        "/api/auth/login", data={"username": data["email"], "password": data["password"]}
    ).json()["access_token"]
    return {**data, "headers": {"Authorization": f"Bearer {token}"}}
