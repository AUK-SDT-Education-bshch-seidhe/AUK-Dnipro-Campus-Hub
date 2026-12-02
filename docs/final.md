# AUK Dnipro Campus Hub: Final

**Team 9:** Bohdan Shcherbak, Kateryna Vykhodova, Danylo Mintii

**Repository:** https://github.com/AUK-SDT-Education-bshch-seidhe/AUK-Dnipro-Campus-Hub
How to run it: see [README.md](../README.md). Demo data: `python -m app.seed`.

| Demo account | Roles |
|---|---|
| `student@auk.edu.ua`, `student2@auk.edu.ua` | Student |
| `leader@auk.edu.ua` | Student, Club Leader |
| `staff@auk.edu.ua` | Student, Staff |
| `admin@auk.edu.ua` | Student, Admin |

All demo accounts use the password `campus123`.

## 1. Problem and product

Student life at the AUK Dnipro campus is spread over chats, posters and spreadsheets.
A student can't see in one place which clubs exist, which events still have places, and whether an event clashes with a class.
Club leaders track members and sign-ups by hand, and staff have no single channel for campus-wide news.

Campus Hub puts it in one web app:

- **Clubs:** a student proposes a club, an admin approves it, students ask to join, and the leader decides.
- **Events with limited places:** registration before a deadline, a waitlist with a visible position, and automatic promotion when someone cancels.
- **Weekly timetable:** students add courses; overlapping courses are refused; events they go to are shown next to classes, and clashes are flagged.
- **Announcements:** campus-wide posts from staff, club posts for members, and pinned posts first.
- **Notifications:** every decision about a user (club approved, request rejected, moved off the waitlist, event cancelled, role changed) reaches them in the app.
- **Landing page and password reset:** guests see a public page at `/`, and a user who forgot the password gets a reset link by email.
- **Admin console:** users and roles, club requests, and hiding content.

## 2. Requirements status

All functional requirements from Stage 1 are implemented. FR-26 and FR-27 were added in this stage.

| FR | Requirement | Status |
|---|---|---|
| FR-01 | Register with a university email | ✅ |
| FR-02 | Log in, get a JWT; 401 without one | ✅ |
| FR-03 | New users are Students; only Admin changes roles | ✅ |
| FR-04 | Role and ownership checks; 403 when not allowed | ✅ |
| FR-05 | View and edit own profile | ✅ |
| FR-06 | Propose a club; Admin approves or rejects with a reason | ✅ |
| FR-07 | Approved club → requester becomes its leader | ✅ |
| FR-08 | Browse approved clubs, filter by category, search by name | ✅ |
| FR-09 | Request to join; leader approves or rejects | ✅ |
| FR-10 | Leader edits the club and removes members; student leaves | ✅ |
| FR-11 | Leader or Staff creates an event | ✅ |
| FR-12 | Leader and Staff events are published directly | ✅ |
| FR-13 | Upcoming events, filtered by date range and club | ✅ |
| FR-14 | Register before the deadline; waitlist with position | ✅ |
| FR-15 | Cancelling moves the first waitlisted student up | ✅ |
| FR-16 | Organizer sees attendees and can cancel the event | ✅ |
| FR-17 | Staff manage courses | ✅ |
| FR-18 | Add courses to a timetable; overlaps rejected | ✅ |
| FR-19 | Timetable with courses and events; clashes flagged | ✅ |
| FR-20 | Staff post campus-wide; leaders post to their club | ✅ |
| FR-21 | Feed: campus-wide + my clubs, pinned first | ✅ |
| FR-22 | Admin lists, searches users and changes roles | ✅ |
| FR-23 | Admin reviews pending club requests | ✅ |
| FR-24 | Admin hides a club, event or announcement | ✅ |
| FR-25 | OpenAPI docs; interface adapts to roles | ✅ |
| FR-26 | In-app notifications about decisions (new) | ✅ |
| FR-27 | Reset a forgotten password with an email link (new) | ✅ |

**FR-26.** A user gets an in-app notification when a decision about them is made:
- club request approved or rejected (with the reason);
- join request approved or rejected;
- removed from a club;
- role granted or removed;
- moved from the waitlist to a place;
- a registered event cancelled.

The navigation shows a bell icon with the unread count. The user can mark notifications as read, or press "Open" on one: it is marked as read and the user goes to its link. Someone else's notification gives 404.

**FR-27.** A user who forgot the password asks for a reset on `/forgot-password` and gets a link by email:
- the link is valid for 30 minutes and works once;
- a new request makes older links stop working;
- after a reset the user is logged in;
- the page gives the same answer whether or not the email has an account.

Details are in section 6.

## 3. What changed since the Beta

- Events: create, organizer view with attendees and waitlist, cancel (FR-11, FR-12, FR-16).
- Registration with a waitlist and automatic promotion (FR-14, FR-15).
- Courses managed by staff, timetable with an overlap check, and a week view with clashes (FR-17 to FR-19).
- Posting announcements (FR-20).
- In-app notifications, a new table and a new requirement (FR-26).
- The club logic moved from the page routers into `services/clubs.py`, and every club action got a JSON API (FR-25).
- A new visual design across all pages, desktop and phone.
- Error pages for unknown URLs and bad ids; the API keeps JSON errors.
- `python -m app.create_admin <email>` makes the first admin on a database without demo data.
- Landing page: guests see a public page at `/`; logged-in users are sent to `/announcements`.
- Password reset by email link (FR-27): the only schema change, the table `password_reset_tokens` and migration `80d2e10dcf43`. Without a mail server the link is written to the server log.
- Notifications: a bell icon with the unread count replaces the text tab, and "Open" marks a notification as read and goes to its link.
- One announcements page with search and a source filter, pinned first. The old `/announcements/last`, `/latest` and `/all` redirect to it and keep the query string.
- The organizer sees the Registered and Waitlist lists: the event creator, the club leader, staff for campus events, and admins. Other users don't. The events list marks events you organize.
- The club leader counts as a member: member counts include the leader, who is listed first with a "Leader" label and can't be removed. The club manage page has a "Club events" section with "Create event" and an "Attendees" link per event.
- UI: the admin panel is split into cards per kind of content, the tab "Hidden content" is now "Content", and motion in admin is calmer. The week view shows all 7 days at full width, with "My courses" and "All courses" below. The demo data has a Saturday event.
- Tests: from 58 to 128, including one test that runs the whole live demo through the real pages.

## 4. Architecture

```
Browser (Jinja2 pages + HTMX)  ─┐
                                ├─> FastAPI routers ─> deps (who? which role?) ─> services ─> permissions ─> SQLAlchemy ─> PostgreSQL
API clients, Swagger at /docs  ─┘     pages/  api/        401 / 403              logic        403 if not       models
```

- **One FastAPI app, two kinds of routes.** HTML pages are at `/...`, and the JSON API is at `/api/...`. Both call the same functions in `app/services/`, so they follow the same rules.
- **Routers are thin.** They read the input, call one service, and return HTML or JSON.
- **Services hold the logic** and own the transaction: one `session.commit()` per user action.
- **`app/permissions.py`** answers "may this user change this row?" after the row is loaded.
- **`app/errors.py`** defines `NotFound`, `Forbidden`, `Conflict` and `ValidationFailed`. A single handler turns them into a status code: JSON for the API, an error page for the browser.
- **Alembic** is the only way the schema changes. PostgreSQL runs in Docker Compose.

## 5. Data model

12 tables, created by four Alembic migrations. Full schema: [`schema.dbml`](schema.dbml).

| Module | Tables |
|---|---|
| Accounts | `users`, `user_roles`, `password_reset_tokens` (new) |
| Clubs | `clubs`, `club_memberships` |
| Events | `events`, `event_registrations` |
| Schedule | `courses`, `course_meetings`, `timetable_entries` |
| Announcements | `announcements` |
| Notifications | `notifications` (new) |

**Rules that live in the database, not only in Python:**
- CHECK constraints:
  - an event ends after it starts;
  - `capacity > 0`;
  - the deadline is before the start;
  - a weekday is 1–7;
  - a rejected club has a reason;
  - an approved club has a leader.
- UNIQUE constraints:
  - email, club name, course code;
  - one membership per user and club;
  - one registration per user and event.
- ON DELETE rules chosen per foreign key:
  - `CASCADE` where the rows belong only to that user (roles, memberships, registrations, notifications, reset tokens);
  - `RESTRICT` where other people depend on the rows (the author of an event or an announcement).
- Composite indexes for the main queries. For example, `(event_id, status, created_at)` for the waitlist order and `(user_id, is_read, created_at)` for the unread count.

**Values that are counted, not stored:** the waitlist position is the number of earlier waitlisted rows plus one. Places taken and member counts are counted with subqueries. Because nothing is stored, these numbers can't drift from the real rows.

## 6. Authentication and authorization

```
request ─> get_current_user ─> require_role(...) ─> service ─> permissions.ensure_...() ─> database
            401 if no token       403 if wrong role               403 if not the owner
```

- **Who you are.**
  - Passwords are stored as bcrypt hashes.
  - Login returns a JWT (HS256, with an expiry). The API reads it from the `Authorization: Bearer` header; the pages read it from an httpOnly, SameSite=Lax cookie.
  - With no valid token the API returns 401, and a page redirects to `/login`.
- **What role you need.** A user can have several roles (table `user_roles`), and `require_role(Role.staff, Role.admin)` sits on the route.
- **Whether this row is yours.** `permissions.py` checks this after the row is loaded:
  - a leader manages only the club where `clubs.leader_id` is their id;
  - an organizer manages only their own events;
  - staff post campus-wide;
  - a leader posts only to their club.
- **Password reset.**
  - The link carries a random token (`secrets.token_urlsafe(32)`). Only its SHA-256 hash is stored in `password_reset_tokens`, so a copy of the database gives no working link.
  - A token is valid for 30 minutes (`RESET_TOKEN_MINUTES`). A new request deletes older tokens for that user.
  - A used link is marked with `used_at` and refused. The link is also checked when the page is opened, not only when the form is sent.
  - The forgot page gives the same answer whether or not the email has an account. The email is sent in a background task after the response, so the reply time doesn't show it either.
  - `app/mailer.py` sends mail through `smtplib`. When `SMTP_HOST` is empty (local development), the link is written to the server log instead.
  - **Known limit:** a JWT issued before a reset stays valid until it expires. A later fix is a `password_changed_at` check.
- **Hiding a button is only a convenience.** Every write checks permissions on the server again. A student who calls `POST /api/admin/clubs/1/approve` gets `403 {"detail": "Not enough permissions"}`.

## 7. Route and API design

42 JSON endpoints, all documented in Swagger at `/docs`. Use **Authorize** with an email and password.

The HTML pages add these routes, which have no JSON twin:

| Page route | Use |
|---|---|
| `GET /` | landing page for guests; a logged-in user gets a 303 to `/announcements` |
| `GET/POST /forgot-password` | ask for a reset link |
| `GET/POST /reset-password?token=...` | choose a new password with the link |
| `POST /notifications/{id}/open` | mark a notification as read and go to its link; 404 for someone else's |
| `GET /announcements` | the only list (search, source filter, pinned first); `/announcements/last`, `/latest` and `/all` redirect here |

| Resource | Endpoints |
|---|---|
| Auth, profile | `POST /api/auth/register`, `POST /api/auth/login`, `GET/PATCH /api/users/me` |
| Admin | `GET /api/admin/users`, `POST /api/admin/users/{id}/roles`, `DELETE /api/admin/users/{id}/roles/{role}`, `GET /api/admin/clubs/requests`, `POST /api/admin/clubs/{id}/approve` and `/reject`, `PATCH /api/admin/{kind}/{id}/hidden` |
| Clubs | `GET/POST /api/clubs`, `GET/PUT/DELETE /api/clubs/{id}`, `POST/DELETE /api/clubs/{id}/membership`, `GET /api/clubs/{id}/requests`, `POST /api/clubs/{id}/requests/{mid}/approve` and `/reject`, `DELETE /api/clubs/{id}/members/{uid}` |
| Events | `GET/POST /api/events`, `GET /api/events/{id}`, `POST/DELETE /api/events/{id}/registration`, `POST /api/events/{id}/cancel`, `GET /api/events/{id}/registrations` |
| Courses, timetable | `GET/POST /api/courses`, `GET/PUT/DELETE /api/courses/{id}`, `GET /api/timetable/me`, `POST/DELETE /api/timetable/me/{course_id}` |
| Announcements | `GET/POST /api/announcements` |
| Notifications | `GET /api/notifications`, `GET /api/notifications/unread`, `POST /api/notifications/read` |

**Methods.**

| Method | Use |
|---|---|
| `GET` | read |
| `POST` | create, or run an action that is not plain editing (`/approve`, `/cancel`) |
| `PUT` | replace a whole resource (club and course edit forms always send every field) |
| `PATCH` | change one field (`hidden`, own profile) |
| `DELETE` | remove; "my registration" and "my membership" are resources that I can delete |

**Status codes.**

| Code | Meaning |
|---|---|
| 200 | read or changed |
| 201 | created |
| 204 | deleted, no body |
| 401 | not logged in |
| 403 | not allowed |
| 404 | not found or hidden |
| 409 | conflicts with the current state (already registered, overlap, already decided) |
| 422 | invalid input (Pydantic) or a broken rule (deadline passed) |

**Errors** always have the shape `{"detail": "..."}`.

## 8. Key backend decisions

- **Last place given twice.** Registration loads the event with `SELECT ... FOR UPDATE` (`with_for_update()` in SQLAlchemy). Two sign-ups for the same event wait for each other, so the second one sees the new count and goes to the waitlist. We lock the parent event row, not a registration row, because the decision depends on the number of rows, and the new row doesn't exist yet. The same lock is used when an organizer cancels, and when an admin or leader makes a decision, so a double click gives 409, not two decisions.
- **Decision and notification together.** `notify()` only adds a row to the session. The service that made the decision commits once, so the decision and its notification are saved together or not at all.
- **Overlaps.** Two time ranges overlap when `a.start < b.end and b.start < a.end`. Touching ends (10:00–11:00 and 11:00–12:00) don't count. The same function checks course against course (FR-18) and event against class (FR-19).
- **Time zones.** Times are stored as `timestamptz` (UTC) and shown in campus time (Europe/Kyiv). A time typed in a form is read as campus time.
- **Hidden content.** One filter in each service query removes hidden clubs, events of hidden clubs, and hidden posts. Every list, detail page and feed uses it, and the API gives 404 for a hidden row.
- **SQL injection.** All queries are built with SQLAlchemy, so values are sent as bound parameters and never pasted into SQL text.

## 9. Testing

128 automated tests run against a real PostgreSQL database (`campus_hub_test`). They cover:
- every role and the 401 and 403 paths;
- the waitlist and promotion;
- overlaps and clashes;
- notifications;
- password reset (`tests/test_password_reset.py`: same answer for unknown emails, only the hash is stored, a new link replaces the old one, a link works once, expired and made-up tokens are refused);
- the error pages.

On start, the suite runs every migration up, down and up again. `tests/test_demo.py` clicks through the whole live demo, from the student, the admin, the leader and the staff point of view.

## 10. Changes to the Stage 1 document

- **FR-26 (notifications) was added.** Decisions made by admins, leaders and organizers had no way to reach the user.
- **FR-27 (password reset) was added.** A user who forgot the password had no way back into the account.
- Course sections and the CSV import of courses were dropped in the Beta (AUK Dnipro runs one group per course). Staff enter courses in the app.
- The frontend is server-rendered (Jinja2 + HTMX). The JSON API is kept separate, ready for a mobile app.

## 11. Contributions

| Member | Responsible for | Done |
|---|---|---|
| Bohdan Shcherbak | authentication, roles and ownership checks, users and admin, database schema and migrations, notifications, registration and waitlist, timetable overlap check | the data model (12 tables, 4 migrations); JWT login and the permission layer; password reset by email link (FR-27); the admin console (FR-07, FR-22 to FR-24); notifications (FR-26); registration, waitlist and promotion (FR-14, FR-15); the overlap check (FR-18); the club logic moved into services and the club JSON API (FR-25); posting announcements (FR-20); shared errors, seed data, `create_admin`; the final-stage polish (landing page, notification bell, one announcements page, admin layout); review and merge of the team's code; most of the 128 tests |
| Kateryna Vykhodova | events, courses, the week view, design | creating events and the organizer view with attendees, waitlist and cancel (FR-11, FR-12, FR-16); course management for staff (FR-17); the week view with clashes (FR-19); the UI mockups and the visual design of the pages |
| Danylo Mintii | clubs and announcements pages | club pages: propose, edit and delete a club, join and leave, the leader approves, rejects and removes members (FR-06, FR-09, FR-10); the announcements feed and detail pages (FR-21) |

## 12. Limits and next steps

- **Roles.** An admin can't yet remove the Student role from staff accounts. The rule will become "every account keeps at least one role". The users list will get a filter by role.
- **Scale.** Role invitations (assign Staff to an email before sign-up), bulk role changes, and pagination in the admin console.
- **Club names.** The name of a rejected club stays taken, because the name is unique.
- **Delivery.** Notifications live only in the app. Email is used only for password reset; other email or push would need the same mail setup.
- **Sessions after a reset.** A JWT issued before a password reset stays valid until it expires. A later fix is a `password_changed_at` column that login tokens are checked against.
- **Next steps.** Photos and logos for clubs and events, tracking of a club request by its author, a feedback form, and export of the timetable and events to a calendar or Canvas.
