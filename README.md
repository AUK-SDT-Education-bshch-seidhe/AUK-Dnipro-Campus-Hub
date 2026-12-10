# AUK Dnipro Campus Hub

One place for student life at the AUK Dnipro campus: clubs, events, the class timetable and announcements.

**Team:** Bohdan Shcherbak, Kateryna Vykhodova, Danylo Mintii

**Stack:** FastAPI, PostgreSQL 18, SQLAlchemy 2, Alembic, Jinja2 + HTMX, pytest

## What it does

- **Landing page:** guests see a short public page at `/`; logged-in users go straight to the announcements.
- **Accounts:** register with a university email, log in (JWT, bcrypt), edit your profile. Other pages need a login.
- **Password reset:** "Forgot password?" on the login page sends a link by email; the link works once and expires after 30 minutes.
- **Roles:** Student, Club Leader, Staff, Admin, Owner; a student can also be staff or lead a club. The admin account only watches and moderates: it has no other role and doesn't join clubs, register for events or post (a person who also studies keeps a separate account). The owner is the main admin: the only one who gives and takes the admin role; there is always exactly one, and it passes the role on to another admin. Role checks on every route, ownership checks in `app/permissions.py`.
- **Clubs:** propose a club, the admin approves it, students ask to join, the leader decides and manages members.
- **Events:** leaders and staff create events with limited places; students register before the deadline or join the waitlist; when someone cancels, the first person on the waitlist gets the place; the organizer (event creator, club leader, staff for campus events, or an admin) sees attendees and can cancel the event.
- **Schedule:** staff manage courses; students add them to their week, overlapping courses are refused, and events that clash with a class are flagged.
- **Announcements:** one page with search and a source filter, pinned first. Staff post to the whole campus (and pin), leaders post to their club; club posts are visible only to members.
- **Notifications:** decisions about you (club approved, request rejected, moved off the waitlist, event cancelled, role changed) appear in the app. The bell icon in the navigation shows the unread count.
- **Admin console:** users and roles, club requests, hiding content.
- **JSON API** for all of the above under `/api`, documented at `/docs`.

Requirements status, architecture, API design and contributions: [`docs/final.md`](docs/final.md).
Database design: [`docs/schema.dbml`](docs/schema.dbml), diagram [`docs/ER-diagram.png`](docs/ER-diagram.png).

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

Demo accounts from the seed: `student@`, `student2@`, `student3@`, `leader@`, `staff@` and `admin@auk.edu.ua` (the owner), all with the password `campus123`. `student2@` is in no club and at no event, to try every step from the start.

Without the seed (for example, on a real server), register in the app, then make that account the first admin:

```sh
python -m app.create_admin you@auk.edu.ua
```

If a server was seeded for a demo, remove the demo accounts and everything they made before real users come (back the database up first; other accounts and the course list stay):

```sh
python -m app.demo_data            # what is there, demo and other; changes nothing
python -m app.demo_data --delete   # asks you to type the database host
```

### Admin commands

Run them where the app runs (locally, or in the Render shell), with the same `.env` / environment variables.

```sh
python -m app.create_admin you@auk.edu.ua   # give the admin role (other roles are removed; refused for a club leader
                                            # or an account in clubs or events); an unknown email gets a new admin account
python -m app.remove_admin you@auk.edu.ua   # take the admin role away (not from the owner); asks to type the email again
python -m app.set_owner you@auk.edu.ua      # make an admin the owner; the old owner stays an admin
```

The first admin made with `create_admin` is also the owner. In the app the owner gives and takes the admin role and passes the owner role on ("Make owner" on the users page, with the owner's password). The scripts are for when that is not possible: the owner lost the account or left.

### Start the local database again

```sh
python -m app.reset_dev_db   # deletes all rows and loads a fresh seed; asks to type "reset"
```

It works only on a local database (`localhost` / `127.0.0.1` in `DATABASE_URL`) and never with `ENVIRONMENT=production`. The tables and the migration version stay, so no `alembic` command is needed after it.

Password reset emails: locally no mail server is needed. The reset link is written to the uvicorn log, so copy it from there. To send real email, set these variables in `.env` (all optional):

- `SMTP_HOST`, `SMTP_PORT` (default 587), `SMTP_USER`, `SMTP_PASSWORD`: the mail server. With an empty `SMTP_HOST` the link goes to the log.
- `MAIL_FROM`: the sender, for example `Campus Hub <no-reply@auk.edu.ua>`.
- `APP_URL`: the public address used in the link (default `http://127.0.0.1:8000`).
- `RESET_TOKEN_MINUTES`: how long a link works (default 30).

Error reports: set `SENTRY_DSN` (Sentry project settings -> Client Keys) and every unhandled error is sent to Sentry with its stack trace, but without IP addresses, cookies, request bodies or URL queries, and with emails and IPs masked in error texts (`app/monitoring.py`). Without it nothing is sent; tests never send.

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
  services/        logic shared by the API and the pages (one commit per user action)
  routers/api/     JSON API under /api (auth, users, admin, clubs, events, courses, announcements)
  routers/pages/   HTML pages, same services as the API
  deps.py          get_current_user, require_role
  permissions.py   ownership checks (may this user change this row)
  errors.py        NotFound, Forbidden, Conflict, ValidationFailed and their handlers
  security.py      bcrypt and JWT
  mailer.py        sends the reset email (smtplib), or logs the link
  templating.py    Jinja2 setup and filters
  seed.py          demo data: python -m app.seed
  demo_data.py     show or remove the demo data on a server: python -m app.demo_data
  create_admin.py  give the admin role: python -m app.create_admin <email>
  remove_admin.py  take it away: python -m app.remove_admin <email>
  set_owner.py     make an admin the owner: python -m app.set_owner <email>
  reset_dev_db.py  wipe the local database and seed it again: python -m app.reset_dev_db
  templates/       Jinja2 pages, files starting with "_" are fragments
  static/          CSS
alembic/           migrations
tests/             pytest, runs against PostgreSQL
docs/              Alpha, Beta and Final reports, database design and ER diagram
```
