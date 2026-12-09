import os

# must happen before any app import, so the app's engine and Alembic both use the test database
TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://campus:campus@localhost:5433/campus_hub_test",
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
# tests never send real email, even if .env has mail settings
os.environ["BREVO_API_KEY"] = ""
os.environ["SMTP_HOST"] = ""
# and never report errors to Sentry, even if .env has a DSN
os.environ["SENTRY_DSN"] = ""

from datetime import UTC, datetime  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, make_url, select, text  # noqa: E402

from app.config import settings  # noqa: E402
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.deps import COOKIE_NAME  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Role, User, UserRole  # noqa: E402
from app.rate_limit import ALL_LIMITERS  # noqa: E402
from app.security import create_access_token, hash_password  # noqa: E402
from app.seed import seed  # noqa: E402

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
    # attempts are counted in memory, so one test's logins don't count in the next
    for limiter in ALL_LIMITERS:
        limiter.reset()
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
def registered(client, session):
    """A registered user with a confirmed email and a bearer header for them."""
    data = {"email": email("student"), "password": "secret123", "full_name": "Test Student"}
    client.post("/api/auth/register", json=data)
    user = session.scalar(select(User).where(User.email == data["email"]))
    user.email_verified_at = datetime.now(UTC)
    session.commit()
    token = client.post(
        "/api/auth/login", data={"username": data["email"], "password": data["password"]}
    ).json()["access_token"]
    return {**data, "headers": {"Authorization": f"Bearer {token}"}}


@pytest.fixture
def make_user(session):
    """Create a user with the given roles: make_user("leader", Role.club_leader)."""

    def make(name: str = "student", *roles: Role) -> User:
        user = User(email=email(name), password_hash=hash_password("secret123"), full_name=name.title(),
                    email_verified_at=datetime.now(UTC))
        # every account is a student first, like create_user does; an admin account has only the admin role,
        # the owner is an admin too
        if Role.owner in roles:
            given = {Role.admin, Role.owner}
        elif Role.admin in roles:
            given = {Role.admin}
        else:
            given = {Role.student, *roles}
        for role in given:
            user.roles.append(UserRole(role=role))
        session.add(user)
        session.commit()
        return user

    return make


def auth_headers(user: User) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user.id)}"}


def log_in(client, user: User) -> None:
    # same cookie the login page sets
    client.cookies.set(COOKIE_NAME, create_access_token(user.id))


@pytest.fixture
def demo(session):
    # the seed data, with its users by name: demo["student"], demo["leader"], ...
    seed(session)
    by_name = lambda name: session.scalar(select(User).where(User.email.startswith(f"{name}@")))  # noqa: E731
    return {name: by_name(name) for name in ("student", "student2", "student3", "leader", "staff", "admin")}
