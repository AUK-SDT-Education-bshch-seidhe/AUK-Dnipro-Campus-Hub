# AUK Dnipro Campus Hub

One place for student life at the AUK Dnipro campus: clubs, events, the class timetable and announcements.
SDT 208 (Fundamentals of Backend Development) final project.

**Team:** Bohdan Shcherbak, Kateryna Vykhodova, Danylo Mintii

**Stack:** FastAPI, PostgreSQL 18, SQLAlchemy 2, Alembic, Jinja2 + HTMX, pytest

## Status (Beta)

Working now:

- register, log in, log out (JWT, bcrypt); profile
- every page needs a login; role checks on every route, ownership checks in `app/permissions.py`
- admin console: users and roles, club requests, hiding content
- clubs: propose a club, join and leave, the leader manages members
- browse events, clubs, your weekly schedule and the announcements feed (pages + JSON API)
- all 10 tables, created by Alembic; demo data from `python -m app.seed`

Details and the requirements status: [`docs/beta.md`](docs/beta.md). Database design: [`docs/schema.dbml`](docs/schema.dbml), diagram [`docs/ER-diagram.png`](docs/ER-diagram.png).

## Requirements

- Python 3.14
- Docker Desktop (runs PostgreSQL)

## Run locally

```sh
git clone https://github.com/AUK-SDT-Education-bshch-seidhe/AUK-Dnipro-Campus-Hub.git
cd AUK-Dnipro-Campus-Hub

python3 -m venv .venv
source .venv/bin/activate          # fish: source .venv/bin/activate.fish
                                   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env               # then set JWT_SECRET, see below
docker compose up -d               # PostgreSQL on localhost:5433
alembic upgrade head               # create the tables
python -m app.seed                 # optional: demo users, clubs, events, courses

uvicorn app.main:app --reload
```

Generate a secret for `JWT_SECRET` in `.env`:

```sh
python -c "import secrets; print(secrets.token_hex(32))"
```

Demo accounts from the seed: `student@`, `student2@`, `leader@`, `staff@` and `admin@auk.edu.ua`, all with the password `campus123`.

Without the seed (for example, on a real server), register in the app, then make that account the first admin:

```sh
python -m app.create_admin you@auk.edu.ua
```

Then open:

- http://127.0.0.1:8000: the site (register with an `@auk.edu.ua` email)
- http://127.0.0.1:8000/docs -> the API (Swagger). Use **Authorize** with your email and password.
- http://127.0.0.1:8000/health -> checks the database connection

## Tests

```sh
pytest
```

Tests run against a separate database, `campus_hub_test`, in the same container. It is created on the first run, and its tables are emptied after each test. Your dev data is never touched. On start, the tests also run every migration up, down and up again.

To use a different test database, set `TEST_DATABASE_URL`.

## Database commands

```sh
alembic revision --autogenerate -m "describe the change"    # after changing models; read the file before applying
alembic upgrade head                                        # apply migrations
alembic downgrade -1                                        # undo the last one

docker compose exec db psql -U campus -d campus_hub         # SQL shell
docker compose exec db psql -U campus -d campus_hub -c 'TRUNCATE users RESTART IDENTITY CASCADE'   # clear data
docker compose down -v                                      # delete the database completely
```

## Project structure

```
app/
  main.py          app setup, routers, /health
  config.py        settings from .env
  database.py      engine, session, Base (constraint naming convention)
  models/          SQLAlchemy models
  schemas/         Pydantic request and response models
  services/        logic shared by the API and the pages
  routers/api/     JSON API under /api (auth, users, admin, clubs, events, courses, announcements)
  routers/pages/   HTML pages, same services as the API
  deps.py          get_current_user, require_role
  permissions.py   ownership checks (may this user change this row)
  errors.py        NotFound, Forbidden, Conflict, ValidationFailed and their handlers
  security.py      bcrypt and JWT
  templating.py    Jinja2 setup and filters
  seed.py          demo data: python -m app.seed
  templates/       Jinja2 pages, files starting with "_" are fragments
  static/          CSS
alembic/           migrations
tests/             pytest, runs against PostgreSQL
docs/              Alpha and Beta reports, database design and ER diagram
```
