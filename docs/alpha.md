# AUK Dnipro Campus Hub: Alpha

**Team:** Bohdan Shcherbak, Kateryna Vykhodova, Danylo Mintii

**Repository:** https://github.com/AUK-SDT-Education-bshch-seidhe/AUK-Dnipro-Campus-Hub
How to run it: see [README.md](../README.md).

## 1. Architecture

```
Browser (Jinja2 pages + HTMX)   ┐
                                ├─> FastAPI ──> services ──> SQLAlchemy ──> PostgreSQL 18
API clients, /docs (JSON + JWT) ┘
```

- One FastAPI app serves the HTML pages and the JSON API (`/api/...`, docs at `/docs`).
- Pages and API share the logic in `app/services/`.
- Tables change only through Alembic migrations. PostgreSQL runs in Docker Compose.
- Auth: bcrypt hashes and JWT. The API reads the token from the `Authorization` header, the pages from an httpOnly cookie.

## 2. Database design

Full schema: [`schema.dbml`](schema.dbml). Diagram: [`ER-diagram.png`](ER-diagram.png).

### Entities

| Module | Table | Purpose |
|---|---|---|
| Accounts | `users` | email (unique), password hash, profile |
| | `user_roles` | a user's roles; PK `(user_id, role)` |
| Clubs | `clubs` | club requests and approved clubs (`pending / approved / rejected`) |
| | `club_memberships` | join requests and members; unique `(club_id, user_id)` |
| Events | `events` | events with capacity and registration deadline |
| | `event_registrations` | `registered / waitlisted / cancelled`; unique `(event_id, user_id)` |
| Schedule | `courses` | code, title, instructor, room |
| | `course_meetings` | weekday and time of each class; PK `(course_id, weekday)` |
| | `timetable_entries` | a student's timetable; PK `(user_id, course_id)` |
| Announcements | `announcements` | campus-wide (`club_id IS NULL`) or club-only posts |

### Relationships

All foreign keys are many-to-one. Many-to-many links use a join table:

| Many-to-many | Join table |
|---|---|
| users ↔ clubs | `club_memberships` |
| users ↔ events | `event_registrations` |
| users ↔ courses | `timetable_entries` |

One-to-many: users → user_roles, clubs → events and announcements, courses → course_meetings, users → clubs (requester, leader).

### Constraints

- **CHECK:** year of study 1–6; `ends_at > starts_at`; `capacity > 0`; `registration_deadline <= starts_at`; weekday 1–7 and `end_time > start_time`; a rejected club has a reason; an approved club has a leader.
- **UNIQUE:** user email, club name, course code, one membership per user and club, one registration per user and event.
- **ON DELETE:** `CASCADE` for child rows (roles, memberships, registrations, meetings); `RESTRICT` for a club's leader, an event's creator and an announcement's author; `SET NULL` for "who approved it" fields.
- **Naming:** one convention (`pk_`, `fk_`, `uq_`, `ix_`, `ck_`), so the names in PostgreSQL match the design.

### Indexes

| Index | Used by |
|---|---|
| `clubs (status, category)` | browsing clubs by category (FR-08) |
| `events (starts_at)`, `events (club_id, starts_at)` | upcoming events by date and club (FR-13) |
| `events (created_by)` | an organizer's events (FR-16) |
| `event_registrations (event_id, status, created_at)` | free places and the next person on the waitlist (FR-14, FR-15) |
| `announcements (club_id, is_pinned, published_at)` | the feed, pinned first (FR-21) |

### Main design decisions

1. **Roles are rows in `user_roles`.** A club leader is still a student, so one user can have several roles.
2. **Ownership comes from foreign keys.** `clubs.leader_id`, `events.created_by` and `announcements.author_id` drive the FR-04 checks.
3. **A request and its result are one row.** A club request is the club row, a join request is the membership row; only `status` changes.
4. **The waitlist position is counted, not stored**, from `created_at`. Nothing needs renumbering when someone cancels.
5. **A NULL foreign key means campus-wide**, for events and announcements.
6. **Hidden content stays in the database** (`is_hidden`, FR-24).

The app enforces what the database can't: the email domain, timetable overlaps, and capacity during simultaneous sign-ups (`SELECT ... FOR UPDATE` on the event row).

### Implemented so far

`users` and `user_roles` (migration `6e208b942545`); `alembic check` shows models and database match. The other 8 tables come in the next stage.

## 3. UX/UI

### Built (live in the prototype)

| Screen | Flow |
|---|---|
| Register | name, university email, password → logged in, taken to profile |
| Log in | email + password → profile; one message for any wrong data |
| Profile | email, roles, program, year; edits save without a page reload (HTMX) |

Visual style: AUK navy and red. Login and register pages have a navy intro panel next to the form.

### Planned screens

TODO: design mockups for clubs, events + registration, weekly timetable, announcements feed and the admin dashboard, with the main flow for each role.

## 4. End-to-end scenario

**Register → view profile → edit profile**, from the screen to the database and back.

1. **Browser:** the register form is sent to `POST /register`.
2. **FastAPI (`routers/pages.py`):** `RegisterIn` checks the email domain, password and name. Errors return the form with messages.
3. **Service (`create_user`):** hashes the password and saves `User` + `UserRole(student)` in one transaction.
4. **PostgreSQL:** writes `users` and `user_roles`. A duplicate email hits `uq_users_email` → "already registered".
5. **FastAPI:** puts a JWT in an httpOnly cookie and redirects to `/profile`.
6. **`GET /profile`:** reads the cookie, checks the JWT, loads the user, renders the page.
7. **Edit:** `hx-post="/profile"` saves only the sent fields and returns the profile card, which HTMX swaps in.

The same flow works through the API in `/docs`. 17 tests run against PostgreSQL (`pytest`).

## 5. Responsibilities and contributions

| Member | Responsible for | Contributed so far |
|---|---|---|
| Bohdan Shcherbak | auth (JWT, hashing); roles and ownership checks; users and admin; schema and migrations; login, profile and admin screens | database design and ER diagram; project setup (Docker, config, Alembic); users and roles; register, login and profile (API + pages); tests; README |
| Kateryna Vykhodova | events, registration and waitlist; design system; events and timetable screens | redesign of the login, register and profile pages (in `main`) |
| Danylo Mintii | clubs, announcements; courses, timetable and conflict detection; clubs and announcements screens | draft models for the other tables and a clubs page (branch `Alpha`); run instructions (branch `Change`); not merged yet |

Shared: data model, API contracts, pull request reviews, integration testing, final presentation.

## 6. Changes to the Stage 1 requirements

- **Course sections were removed.** AUK Dnipro runs one group per course, so class times are stored per course in `course_meetings`. FR-17 to FR-19 now say "courses"; overlap checks still apply between courses.

## 7. Open risks

- **2 of 10 tables are built.** The rest need reviewed migrations, and the branches need merging into `main`.
- **Capacity under simultaneous sign-ups** is designed (row lock), not built yet.
- **Only the account screens exist.** The rest depend on the mockups.
- **No deployment yet.** It runs locally with Docker.
- **The email domain** is assumed to be `auk.edu.ua` (set in `.env`).
