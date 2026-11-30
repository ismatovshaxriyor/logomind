# Auth & Accounts

`/api/v1/auth/`

Replaces reading `profiles` directly — see `backend-map.md` "Identity" and
"What is not built #1". No endpoint here is required for the app to boot;
these exist purely so the sync path can authenticate.

## `POST /api/v1/auth/register/`

Email + password sign-up. **Logoped/center only** — parents never register
this way (see OTP below).

| | |
|---|---|
| **Auth** | Ommaviy (AllowAny) |
| **Throttle** | `register`: 5/min (IP) |

Body: `{"email", "password" (min 8), "full_name", "role": "logoped"\|"center"}`

`201`:
```json
{"access": "...", "refresh": "...", "user": {"id", "role", "full_name", "email", "phone"}}
```
`400` — email already taken, or password too short.

## `POST /api/v1/auth/login/`

| | |
|---|---|
| **Auth** | Ommaviy |
| **Throttle** | `login`: 10/min (IP) |

Body: `{"email", "password"}` -> `200` same shape as register. `400` on
wrong credentials — the message never distinguishes "no such email" from
"wrong password".

## `POST /api/v1/auth/otp/request/`

Sends a 6-digit code by SMS (via `apps.accounts.sms`, backend swappable
through `settings.SMS_BACKEND`; text is Uzbek: `LogoMind tasdiqlash kodi: 123456. Kodni hech kimga bermang.`).
Always `200`, even for a phone with no existing account — never leaks
whether one exists. Only the keyed hash of the code is stored (table
`accounts_otpcode`, one row per phone, a new request replaces the old code).

| | |
|---|---|
| **Auth** | Ommaviy |
| **Throttle** | `otp_request`: 5/min (IP) |

Body: `{"phone": "+998901234567"}` (international format, `+` + 9-15 digits).
`200`: `{"detail": "Kod yuborildi."}`
`503`: `{"detail": "SMS yuborib bo'lmadi. Birozdan keyin qayta urinib ko'ring."}` —
the SMS provider itself failed (independent of the phone; no code is left
valid). **Deviation note:** the original contract says "always 200"; a
provider outage cannot honestly be reported as success.

App Review number (B11): if `REVIEW_PHONE` is the phone, nothing is sent and
`200` is returned as usual — see "App Review login" below.

## `POST /api/v1/auth/otp/verify/`

Creates the parent account on first successful verify — there is no separate
registration step for parents.

| | |
|---|---|
| **Auth** | Ommaviy |
| **Throttle** | `otp_verify`: 15/min (IP) |

Body: `{"phone", "code" (6 digits), "full_name"?}`

`200`: same token shape as login, `user.role == "parent"`.
`403`: `{"detail": "Hisobingiz bloklangan."}` — the code was right but the
account has been blocked by an operator.
`400`: `{"code": ["Kod noto'g'ri yoki muddati o'tgan."]}` — wrong code, no
request was made, code expired (`OTP_TTL_SECONDS`, default 300s), or
`OTP_MAX_ATTEMPTS` (default 5) exceeded. A code cannot be reused after a
successful verify.

## `POST /api/v1/auth/refresh/`

Standard SimpleJWT `TokenRefreshView`. Body: `{"refresh"}` -> `{"access"}`.

## `POST /api/v1/auth/logout/`

Blacklists the given refresh token. Stops sync on the device — never
deletes a single local row (that's a client-side guarantee, not enforced
here).

| | |
|---|---|
| **Auth** | Bearer JWT |

Body: `{"refresh"}` -> `205` on success (blacklisting an already-invalid
token also returns `205`, silently).

## `GET/PATCH /api/v1/auth/me/`

Replaces reading `profiles.role`. Only `full_name` is writable —
`role`/`email`/`phone` are identity, not settings.

| | |
|---|---|
| **Auth** | Bearer JWT |

`200`: `{"id", "role", "full_name", "email", "phone"}`

## `DELETE /api/v1/auth/me/` — delete account (B10)

Required by the App Store / Google Play. Permanently deletes the signed-in
user and everything that belongs to them. **Hard delete** — no soft-delete
flag, nothing to restore.

| | |
|---|---|
| **Auth** | Bearer JWT |

`204`, no body. Afterwards the access token and every refresh token of the
user stop working (`401`).

- **Parent:** the user, all children they own and, by cascade, those
  children's diagnoses, sessions, answers, rewards, assessments,
  assignments, notes, voice recordings (rows **and** audio files), access
  grants and invites; pending OTP code.
- **Logoped / center:** their own notes, assignments, grants and invites.
  Children they merely had access to belong to the parent and are **not**
  deleted; an assessment they authored stays on the child with
  `assessed_by = null`.
- Every refresh token the user held is blacklisted *before* the user row is
  removed (SimpleJWT keeps the ownerless token rows until
  `purge_expired` flushes the expired ones).

## App Review login (B11)

For App Store / Google Play reviewers, who cannot receive an Uzbek SMS.
Server environment variables:

| Variable | Meaning |
|---|---|
| `REVIEW_PHONE` | e.g. `+998900000001` |
| `REVIEW_OTP` | exactly 6 digits |

When **both** are set: `otp/request/` for that phone sends no SMS (and still
returns `200`), and `otp/verify/` accepts `REVIEW_OTP` for that phone only —
the account is a normal parent account. When **either is empty the feature
does not exist** (the code is not accepted, SMS goes out as usual).
`manage.py check` warns if only one is set and errors if the phone/code
format is invalid. The verify throttle (15/min per IP) still applies.
