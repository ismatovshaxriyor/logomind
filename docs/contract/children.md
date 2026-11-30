# Children

`/api/v1/`

`children`, `child_diagnoses` (push), `child_access` (invite/redeem/revoke).
See `backend-map.md` "Identity" and "What is not built #2".

## `POST /api/v1/sync/children/`

`_pushChildren` — pushes `children` and `child_diagnoses` together in one
call, matching the device. Always `200`.

| | |
|---|---|
| **Auth** | Bearer JWT |

Body:
```json
{
  "children": [
    {"id": "<uuid>", "full_name": "Aziza", "birth_date": "2020-05-14", "starting_level": 2}
  ],
  "child_diagnoses": [
    {"id": "<uuid>", "child_id": "<uuid>", "code": "apraxia", "label": "Apraksiya"}
  ]
}
```

A child `id` that doesn't exist yet is created with **the pushing user as
owner**. A child `id` that already exists may only be updated by someone
`can_write_child` allows (owner, or a grantee with `can_edit`) — otherwise
that row lands in `rejected`, the request itself still `200`.

`200`:
```json
{
  "children": {"accepted": ["<uuid>"], "rejected": []},
  "child_diagnoses": {"accepted": [], "rejected": []}
}
```

## `DELETE /api/v1/children/{id}/`

Deleting a child stays with the owner alone — a therapist with `can_edit`
access cannot destroy a clinical record. Cascades to diagnoses, sessions,
answers, rewards, assessments, assignments, notes, access grants, invites.

| | |
|---|---|
| **Auth** | Bearer JWT, must be the child's `owner` |

`204` on success. `403` if authenticated but not the owner. `404` if the
child doesn't exist.

## `POST /api/v1/children/{child_id}/invites/`

Owner generates a short-lived, one-time invite code. A therapist must never
discover children by browsing — this is the only way access starts.

| | |
|---|---|
| **Auth** | Bearer JWT, must be the child's owner (else `404`, not `403` — doesn't confirm the child exists to a non-owner) |

Body: `{"can_edit"?: false}` -> `201`:
```json
{"code": "A1B2C3D4", "can_edit": false, "expires_at": "..."}
```
Expiry: `INVITE_TTL_MINUTES` (default 60). The plaintext code is returned
**once**, at creation — only its hash is stored.

## `POST /api/v1/invites/redeem/`

Therapist/center redeems a code shared out-of-band by the parent. Writes one
`child_access` row and marks the invite spent.

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Throttle** | `invite_redeem`: 10/min (user) |

Body: `{"code"}` -> `200`: `{"child_id", "can_edit"}`.
`400`: code wrong/expired/already redeemed, or the caller is the child's own
owner (can't redeem your own invite).

## `GET /api/v1/children/{child_id}/access/`

Who currently has access to this child.

| | |
|---|---|
| **Auth** | Bearer JWT, owner only (else `404`) |

`200` (sahifalangan): `[{"id", "grantee_id", "grantee_name", "grantee_role", "can_edit", "created_at"}]`

## `DELETE /api/v1/children/{child_id}/access/{grant_id}/`

Revokes one grant. Access disappears immediately for the grantee — the next
`caseload` query for them filters through the same `writable_by`/`readable_by`
querysets used everywhere else, no separate cache to clear.

| | |
|---|---|
| **Auth** | Bearer JWT, owner only |

`204` on success, `404` if the grant doesn't exist.

## `GET /api/v1/caseload/`

Children granted to the current (therapist/center) user — never children
they own, since a therapist owns none by design.

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Sahifalash** | Ha |

`200`: `{"results": [{"id", "full_name", "birth_date", "starting_level", "can_edit"}], ...}`
