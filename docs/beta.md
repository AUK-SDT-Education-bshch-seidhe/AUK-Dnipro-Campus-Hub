# AUK Dnipro Campus Hub: Beta

**Team:** Bohdan Shcherbak, Kateryna Vykhodova, Danylo Mintii

**Repository:** https://github.com/AUK-SDT-Education-bshch-seidhe/AUK-Dnipro-Campus-Hub
How to run it: see [README.md](../README.md). Demo data: `python -m app.seed`.

| Demo account | Roles |
|---|---|
| `student@auk.edu.ua` | Student |
| `leader@auk.edu.ua` | Student, Club Leader |
| `staff@auk.edu.ua` | Student, Staff |
| `admin@auk.edu.ua` | Student, Admin |

All demo accounts use the password `campus123`.

## 1. What changed since the Alpha

- All 10 tables are now in PostgreSQL (the Alpha had 2).
- Authorization is complete: role checks on every protected route and ownership checks in the service layer.
- The admin console works: roles, club requests, hiding content.
- Students can browse events, clubs, their schedule and the announcements feed, as pages and through the JSON API.
- Clubs work end to end: a student proposes a club, the Admin approves it, students ask to join and the leader decides.
- Every page needs a login; a guest sees only the login and register forms.
- 58 automated tests run against a real PostgreSQL database.

## 2. Requirements status

✅ implemented · 🟡 partly implemented · ⬜ not yet implemented

| FR | Requirement | Status | Note |
|---|---|---|---|
| FR-01 | Register with a university email | ✅ | domain set in `.env`; bcrypt hashes |
| FR-02 | Log in, get a JWT; 401 without one | ✅ | header for the API, httpOnly cookie for pages |
| FR-03 | New users are Students; only Admin changes roles | ✅ | |
| FR-04 | Role and ownership checks; 403 when not allowed | ✅ | role checks on every route; every write that exists calls `permissions.py` (club leader actions, admin) |
| FR-05 | View and edit own profile | ✅ | |
| FR-06 | Propose a club; Admin approves or rejects with a reason | ✅ | form at `/clubs/create`; the request waits in `/admin`; duplicate name → 409 |
| FR-07 | Approved club → requester becomes its leader | ✅ | club status and role change in one transaction |
| FR-08 | Browse approved clubs, filter by category, search by name | ✅ | |
| FR-09 | Request to join; leader approves or rejects | ✅ | a rejected student may ask again; another student gets 403 |
| FR-10 | Leader edits the club and removes members; student leaves | ✅ | `/clubs/{id}/manage`; the leader can't be removed or leave |
| FR-11 | Leader or Staff creates an event | ⬜ | in progress |
| FR-12 | Leader and Staff events are published directly | ⬜ | the permission rule is ready (`ensure_can_manage_event`) |
| FR-13 | Upcoming events, filtered by date range and club | ✅ | `?from=&to=&club_id=` |
| FR-14 | Register before the deadline; waitlist with position | 🟡 | places, "full" and waitlist position are shown; registering is in progress |
| FR-15 | Cancelling moves the first waitlisted student up | ⬜ | in progress |
| FR-16 | Organizer sees attendees and can cancel the event | ⬜ | in progress |
| FR-17 | Staff manage courses | 🟡 | courses are listed; create, edit and delete are in progress |
| FR-18 | Add courses to a timetable; overlaps rejected | 🟡 | the weekly timetable is shown; adding with the overlap check is in progress |
| FR-19 | Timetable with courses and events; clashes flagged | 🟡 | courses shown; events and clash flags are in progress |
| FR-20 | Staff post campus-wide; leaders post to their club | ⬜ | the permission rule is ready (`ensure_can_post`) |
| FR-21 | Feed: campus-wide + my clubs, pinned first | ✅ | a club post is shown only to that club's members and leader, in the feed and on its own page |
| FR-22 | Admin lists, searches users and changes roles | ✅ | |
| FR-23 | Admin reviews pending club requests | ✅ | |
| FR-24 | Admin hides a club, event or announcement | ✅ | hidden items disappear from every list, detail page and the feed |
| FR-25 | OpenAPI docs; interface adapts to roles | 🟡 | every API endpoint is in `/docs`; the club actions (FR-06, FR-09, FR-10) are pages only for now, their JSON API comes in the final release |

## 3. Data model

The full model is in PostgreSQL, created by two Alembic migrations (`6e208b942545`, `73716dc91ad0`). `alembic check` confirms the models and the database match.

- **Tables:** `users`, `user_roles`, `clubs`, `club_memberships`, `events`, `event_registrations`, `courses`, `course_meetings`, `timetable_entries`, `announcements`.
- **Constraints in the database, not only on the diagram:**
  - CHECKs: event times, `capacity > 0`, deadline before start, weekday 1–7, a rejected club has a reason, an approved club has a leader;
  - UNIQUE: email, club name, course code, one membership and one registration per user;
  - ON DELETE rules per foreign key.
- **Indexes:** the ones designed in the Alpha, now named after all their columns (for example `ix_event_registrations_event_id_status_created_at`).

The tables and columns did not change since the Alpha design, so [`ER-diagram.png`](ER-diagram.png) and [`schema.dbml`](schema.dbml) are still current.

## 4. Authentication and authorization

```
request ─> get_current_user ─> require_role(...) ─> service ─> permissions.ensure_...() ─> database
              401 if no token       403 if wrong role              403 if not the owner
```

- **Who you are:** a JWT in the `Authorization` header (API) or in an httpOnly cookie (pages). No valid token means 401 for the API, and a redirect to `/login` for pages. Only `/login` and `/register` are open to guests.
- **What role you need:** `require_role(Role.admin)` and similar, on the route.
- **Whether this row is yours:** `app/permissions.py`, called after the row is loaded. For example, a club leader may edit only the club where `clubs.leader_id` is their id.
- Pages and API use the same services and permission functions, so they get the same checks. Hiding a button in the page is only a convenience.

Demo for the review:
- `student@` opens `/admin` → 403 page.
- `student@` calls `POST /api/admin/clubs/1/approve` in `/docs` → `403 {"detail": "Not enough permissions"}`.
- `admin@` approves "Blockchain & DAO Lab" in `/admin` → `student@` becomes its leader and can open `/clubs/{id}/manage`.
- `staff@` is not in Robotics → the club's post "Bring a laptop on Friday" is not in their feed, and its page gives 404.

## 5. Route and API design

- **JSON API under `/api/...`, HTML pages everywhere else.** Both use the same services. The API is ready for a future mobile app.
- **Resources and methods:**
  - `GET` reads;
  - `POST` creates or runs an action (`/clubs/{id}/approve`);
  - `PATCH` changes part of a row (`/{kind}/{id}/hidden`);
  - `DELETE` removes (`/users/{id}/roles/{role}`).
- **Status codes:**

  | Code | Meaning |
  |---|---|
  | 200 | read or changed |
  | 201 | created |
  | 204 | deleted |
  | 401 | not logged in |
  | 403 | not allowed |
  | 404 | not found or hidden |
  | 409 | conflicts with the current state (email taken, club already decided) |
  | 422 | invalid input |

- **Errors** always come as `{"detail": "..."}` from one handler (`app/errors.py`). Pages show the same message on an error page or inside the changed row.
- **Validation:** Pydantic schemas check input (email domain, lengths, enums); the database constraints are the last line of defense.

## 6. Problems found in the Alpha and how we fixed them

| Problem | Fix |
|---|---|
| Only 2 of 10 tables existed | the remaining 8 tables were added in one reviewed migration; `alembic check` is clean |
| The draft models for the other tables did not load (wrong relationship names, files importing each other, constraint names outside our convention) | rewrote them in the project's style; the circular imports are gone |
| Teammates' branches (`Alpha`, `Change`) were never merged and had broken files | their useful work was already on `main`; the branches will be deleted, and we now work on `beta` with one branch per feature and pull requests |
| A teammate could not start the server on Windows | added Windows steps to the README and `tzdata` to the requirements |
| Every route built its own HTTP errors | one set of domain errors (`NotFound`, `Forbidden`, `Conflict`, `ValidationFailed`) and one handler |
| No shared test data | `python -m app.seed` creates demo users for every role, courses, clubs, events and announcements; test helpers create users with any roles |
| Capacity under simultaneous sign-ups was only designed | the same row-lock pattern (`SELECT ... FOR UPDATE`) is now used for club and membership decisions; event registration uses it when it is built (FR-14) |

Found during the Beta, after merging the club pages (`feat-clubs`), and fixed:

- club posts were visible to everyone, even without a login → now only to the club's members (FR-21);
- a second club approval route skipped the `club_leader` role → removed, approval happens only in `/admin` (FR-07);
- club search failed with 422 when "All categories" was selected, and two club lists existed → one list (FR-08);
- there were two feeds (`/news` and `/announcements`) → one feed, which is also the start page after login;
- the new pages built their own errors and role checks → they now use `app/errors.py` and `app/permissions.py`;
- tests for these pages were added (`tests/test_club_pages.py`).

## 7. Changes to the Stage 1 document

We updated the Stage 1 document. The goals and the FR numbers did not change.

- **Course sections were removed everywhere.** This covers the Schedule module, the scope, the Staff role and the responsibilities table. AUK Dnipro runs one group per course.
- **CSV import of courses was dropped.** Staff enter courses in the app.
- **The frontend is described as it is built:** server-rendered pages (Jinja2 + HTMX), with the JSON API kept separate for a future mobile app.
- **FR-01** says "university email".
- **FR-25** now says the interface adapts to the user's roles, instead of "a separate interface for each role".

## 8. Contributions

| Member | Responsible for | Done for the Beta |
|---|---|---|
| Bohdan Shcherbak | auth, roles and ownership checks, users and admin, schema and migrations, login, profile and admin screens | all 10 tables and migrations; `permissions.py`; admin console (FR-22 to FR-24, FR-07); shared errors, test helpers and seed data; read-only clubs, events, schedule and announcements (API + pages); club search and event date filter (FR-08, FR-13); review and fixes of the club and announcement pages; 58 tests |
| Kateryna Vykhodova | events, registration and waitlist, timetable, courses, design system, events and timetable screens | UI mockups; a rough version of the events, registration and waitlist backend. It is not in the Beta yet and comes in the final release (FR-11 to FR-19) |
| Danylo Mintii | clubs, announcements, clubs and announcements screens | club pages: propose, edit and delete a club; join and leave; the leader approves, rejects and removes members (FR-06, FR-09, FR-10); announcements feed and detail pages |

Shared: data model, code review of pull requests, integration testing.

## 9. What's left before the final release

- The write features marked ⬜ and 🟡 above.
- A JSON API and services for the club actions, which are pages only for now.
- A visual pass based on our UI mockups: Kateryna updates the shared styles, then each member updates their own screens.
- Deployment.
- A command to create the first real admin account (today it comes from the seed).
- The final presentation.
