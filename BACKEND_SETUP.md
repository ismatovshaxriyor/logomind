# Backend setup

How to stand the project up. For what each table is *for*, read
`docs/backend-map.md` first — this file is operational, that one is
conceptual.

## What this is

A Django + DRF backend replacing the Supabase project described in
`docs/backend-map.md`. Same tables, same rules, same acceptance criteria —
implemented without Supabase:

| Spec concept | Django equivalent |
|---|---|
| `auth.users` + `profiles` | one `apps.accounts.User` model (`role` field) |
| `on_auth_user_created` trigger | `UserManager.create_user` / OTP verify view creates the row directly |
| RLS policies | DRF permission classes + queryset scoping (`apps.children.access`) |
| `can_read_child` / `can_write_child` SQL functions | `apps.children.access.ChildQuerySet.readable_by` / `.writable_by` — the one place that logic lives |
| `client.from(...)` direct table access | REST endpoints under `/api/v1/` |

The five rules in `docs/backend-map.md` ("The rule everything follows") are
unchanged: this API is a one-directional backup channel for progress
(device → server, write-only) and a one-directional content channel
(server → device, read-only). Nothing here introduces a merge, and nothing
here is required for the app to function offline.

### Extras beyond the original spec

None of these change the rules above — they're operational/convenience
additions layered on top:

| Package | What it's for |
|---|---|
| `django-jazzmin` | Nicer admin UI at `/admin/` — themed sidebar, icons per model. |
| `django-auditlog` | Who-changed-what on identity/clinical tables (`accounts.User`, `children.Child`/`ChildAccess`/`ChildInvite`, `clinical.Assignment`/`SessionNote`, `content.ContentPack`/`Exercise`). Browse under Admin → Auditlog → Log entries. |
| `channels` + `daphne` | A same-account WebSocket notification stream at `/ws/notifications/?token=<access>` (`apps.common.consumers.NotificationConsumer`) — pushes `assignment_created`/`session_note_created` events. Purely additive; the app must stay fully usable without ever opening this socket. |

## Requirements

- Docker + Docker Compose
- (optional, for running things outside Docker) Python 3.12

## Quick start

```bash
cp .env.example .env
docker compose up -d --build
docker compose exec web python manage.py migrate
docker compose exec web python manage.py seed_demo
```

- API: http://localhost:8000/api/v1/
- Swagger UI: http://localhost:8000/api/docs/
- OpenAPI schema: http://localhost:8000/api/schema/
- Admin: http://localhost:8000/admin/
- Health check: http://localhost:8000/health/

`seed_demo` creates:

| Account | Login | Password |
|---|---|---|
| Admin (`/admin/`, staff+superuser) | `admin@example.com` | `admin-pass-12345` |
| Parent | phone `+998901234567` | — (OTP sign-in only) |
| Logoped | `logoped@example.com` | `demo-pass-12345` |

...plus one child owned by the parent, a redeemed `child_access` grant to
the logoped, a content pack + exercise, and a handful of
sessions/answers/rewards/an assessment/an assignment/a note — so every
endpoint in `docs/` has something to show immediately. Not for prod; run
`createsuperuser` instead if you want a real admin account outside of demo
data.

Run the test suite:

```bash
docker compose exec web pytest
```

## Environment variables

See `.env.example` for the full list with defaults. Notable ones:

| Variable | Purpose |
|---|---|
| `SMS_BACKEND` | Dotted path to the OTP SMS sender class (`apps.accounts.sms`). Defaults to a console logger — no real SMS provider is wired in yet; swap this when one is chosen (e.g. Eskiz.uz) without touching call sites. |
| `OTP_TTL_SECONDS` / `OTP_MAX_ATTEMPTS` | Phone-OTP code lifetime and brute-force cap. |
| `INVITE_TTL_MINUTES` | How long a `child_access` invite code stays redeemable. |
| `JWT_ACCESS_MINUTES` / `JWT_REFRESH_DAYS` | Token lifetimes. |

## Project layout

```
apps/
  common/     shared base models, pagination, throttles, the generic sync-push view
  accounts/   User (email or phone), OTP, JWT auth
  children/   Child, ChildDiagnosis, ChildAccess, ChildInvite — and access.py,
              the single access-control implementation
  content/    ContentPack, Exercise — server -> device only
  progress/   Session, Answer, Reward, Assessment — device -> server only
  clinical/   Assignment, SessionNote
config/       settings (base/dev/prod/test), urls, celery
docs/         backend-map.md (original spec) + per-endpoint API docs
```

## Notes for whoever wires up the Flutter client

- Field names are kept identical to the Postgres column names in the
  original spec (snake_case) so `SyncService` needs the least amount of
  translation. If the Drift schema in `lib/data/local/tables.dart` uses
  different names, diff against that file before changing serializers here.
- Sync push endpoints (`POST /api/v1/sync/...`) always return `200` with
  `{"accepted": [...], "rejected": [...]}` — never treat a non-200 from these
  as "some rows failed"; a non-200 means the whole request was malformed
  (not JSON, not an array), which shouldn't happen from a correct client.
- No endpoint is required for the app to boot. There is intentionally no
  "am I online" check anywhere in this backend's design — that responsibility
  stays entirely on the client.
