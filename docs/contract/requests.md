# App requests (B1–B11)

Endpoints and behaviours the Flutter app asks of the backend, numbered B1–B11.

> **Status of this file:** only the items that were spelled out in the build
> prompt are recorded here. The full original list is *not* in this repository
> yet — paste the rest and this table gets completed rather than guessed.

| # | Request | Status |
|---|---|---|
| B1 | Therapist reads children's results | **Deferred** — separate request later |
| B2 | Media archives, split by language | **Deferred** — separate request later |
| B3 | `content/packs/current/` and `content/exercises/` are public (`AllowAny`) | Implemented — see [content.md](content.md) |
| B4–B8 | *(not provided yet)* | Unknown |
| B9 | Voice recordings | **Deferred**; no files are stored (`MEDIA_ROOT` does not exist) until it is decided |
| B10 | `DELETE /api/v1/auth/me/` → `204` (account deletion) | Implemented — see [accounts.md](accounts.md) |
| B11 | App Review sign-in (`REVIEW_PHONE` / `REVIEW_OTP`) | Implemented — see [accounts.md](accounts.md) |
