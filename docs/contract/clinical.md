# Clinical

`/api/v1/`

`assignments`, `session_notes`. See `backend-map.md` "What is not built #3"
and "#4".

## `GET /api/v1/assignments/`

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Sahifalash** | Ha |

Query: `child` (uuid), `outstanding` (`true` -> only `completed_at IS NULL`).
Returns assignments for children `readable_by` the caller — a parent sees
their own child's assignments, a therapist sees assignments on children
they have a grant for.

`200`: paginated `{"id", "child", "exercise_slug", "assigned_by", "due_at", "note", "created_at", "completed_at"}`.

## `POST /api/v1/assignments/`

Therapist assigns an exercise slug to a child. A parent never assigns — the
direction of initiative here is therapist -> child, the reverse of invites.

| | |
|---|---|
| **Auth** | Bearer JWT, role `logoped` or `center` |
| **Ruxsat** | `can_write_child` on `child` |

Body: `{"child", "exercise_slug", "due_at"?, "note"?}` -> `201`.
`403` if the caller's role is `parent`. `400` if the caller lacks
`can_write_child` on `child` (e.g. a read-only grant).

## `POST /api/v1/assignments/{id}/complete/`

Sets `completed_at`. Idempotent — the **first** completion time is the one
that sticks; calling it again is a no-op that returns the same timestamp.

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Ruxsat** | `can_write_child` on the assignment's child |

`200`: the updated assignment.

## `GET /api/v1/notes/`

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Sahifalash** | Ha |

Query: `child` (uuid). Returns notes for children `readable_by` the caller.

`200`: paginated `{"id", "child", "author", "session", "body", "created_at"}`.

## `POST /api/v1/notes/`

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Ruxsat** | `can_write_child` on `child` |

Body: `{"child", "session"?, "body"}` (`body` 1-4000 chars — enforced by a
DB check constraint, not just the serializer). `session`, if given, must
belong to `child`.

`201` on success. `400` if the caller lacks write access to `child`, or if
`session` doesn't belong to `child`.

## `GET/PATCH/DELETE /api/v1/notes/{id}/`

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Ruxsat** | Read: `can_read_child`. Write (PATCH/DELETE): `can_write_child` |

`session` is nullable and `ON DELETE SET NULL` at the DB level — a note
about a child's week is not about one session, and deleting a session must
never erase a clinician's observation. Deleting the note itself, though, is
a normal `can_write_child`-gated action.

`PUT` yo'q (`405`). Eslatmani boshqa bolaga ko'chirib bo'lmaydi (`400`);
PATCH'dagi `session` eslatmaning o'z bolasiga nisbatan tekshiriladi. Yozish
huquqi yo'q, lekin o'qiy oladigan foydalanuvchi PATCH/DELETE'da `403`, begona
odam `404` oladi. Bo'sh yoki faqat probeldan iborat `body` — `400`.
Mavjud bo'lmagan bola va ruxsat yo'q bola bir xil `400` beradi (bola id'sining
mavjudligi sezdirilmaydi).
