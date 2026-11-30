# LogoMind backend

Django + DRF backend for an offline-first speech-therapy app (uz / ru / en).
SQLite on the child's device is the source of truth; this API is a backup
channel and the read path a therapist uses — never a merge point.

## Run locally (3 commands)

```bash
cp .env.example .env            # then set POSTGRES_PASSWORD (and SECRET_KEY if you like)
docker compose up -d --build    # web + db; migrations run automatically
docker compose exec web python manage.py seed_demo
```

- API: http://localhost:8000/api/v1/ (health: `/api/v1/health/`)
- Swagger UI: http://localhost:8000/api/docs/ · schema: `/api/schema/`
- Admin: http://localhost:8000/admin/
- Flutter (Android emulator):
  `flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000/api/v1/`

In dev the OTP code is printed to the `web` container log
(`docker compose logs -f web`).

```bash
docker compose exec web pytest          # tests
docker compose exec web ruff check .    # lint
```

## Where things are

| | |
|---|---|
| API contract (single source of truth) | [`docs/contract/`](docs/contract/README.md) |
| Why the API looks like this | [`docs/contract/backend-map.md`](docs/contract/backend-map.md) |
| Deploy, backups, operations | [`docs/DEPLOY.md`](docs/DEPLOY.md) |

## Layout

```
apps/
  common/     pagination, throttles, Uzbek error messages, log redaction, sync-push base
  accounts/   User, OTP, JWT auth, SMS backends, account deletion (B10), review login (B11)
  children/   Child, diagnoses, access grants, invites — and access.py,
              the single place that decides who may read/write a child
  content/    ContentPack, Exercise — server -> device only
  progress/   Session, Answer, Reward, Assessment — device -> server only
  clinical/   Assignment, SessionNote
config/       settings (base / dev / prod / test), urls
```

Stack: Python 3.12, Django 5.2 LTS, DRF, SimpleJWT, PostgreSQL 16. No Redis,
Celery or WebSockets — throttling and OTPs live in Postgres.
