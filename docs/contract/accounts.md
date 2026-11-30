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
through `settings.SMS_BACKEND`). Always `200`, even for a phone with no
existing account — never leaks whether one exists.

| | |
|---|---|
| **Auth** | Ommaviy |
| **Throttle** | `otp_request`: 5/min (IP) |

Body: `{"phone": "+998901234567"}` (international format, `+` + 9-15 digits).
`200`: `{"detail": "Kod yuborildi."}`

## `POST /api/v1/auth/otp/verify/`

Creates the parent account on first successful verify — there is no separate
registration step for parents.

| | |
|---|---|
| **Auth** | Ommaviy |
| **Throttle** | `otp_verify`: 15/min (IP) |

Body: `{"phone", "code" (6 digits), "full_name"?}`

`200`: same token shape as login, `user.role == "parent"`.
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
