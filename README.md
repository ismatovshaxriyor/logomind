# LogoMind backend

Django + DRF backend for an offline-first speech-therapy app. SQLite on the
child's device is the source of truth; this API is a backup channel and the
read path a therapist uses — never a merge point.

- What each table is for, and what's still unbuilt: `docs/backend-map.md`
- How to run it: `BACKEND_SETUP.md`
- API reference: `docs/README.md` (or `/api/docs/` once running)
