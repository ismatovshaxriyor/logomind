# Progress sync

`/api/v1/sync/`

`sessions`, `answers`, `rewards`, `assessments` — device -> server, **write
only**. There is no read endpoint here, and there never should be: SQLite on
the device is the source of truth for a child's own progress; this is a
backup channel and the read path a therapist uses (see `clinical.md`). See
`backend-map.md` "The rule everything follows".

All three endpoints below always respond `200` with
`{"accepted": [...], "rejected": [{"id", "errors"}]}` (or, for
`sync/sessions/`, one such object per nested table) — a bad row never fails
the whole batch. Every row's `id` is client-generated (UUIDv4); retrying with
the same `id` updates in place rather than duplicating.

## `POST /api/v1/sync/sessions/`

`_pushSessions` — each session row carries its own nested `answers` array,
exactly like the device sends it.

| | |
|---|---|
| **Auth** | Bearer JWT |

Body:
```json
{
  "sessions": [
    {
      "id": "<uuid>", "child_id": "<uuid>", "exercise_slug": "greeting-1",
      "started_at": "2026-08-01T10:00:00Z", "finished_at": null,
      "answers": [
        {"id": "<uuid>", "round_index": 0, "is_correct": true, "response": {}, "answered_at": "..."}
      ]
    }
  ]
}
```

- `finished_at` is nullable and never backfilled by the server — an
  unfinished session means the child disengaged, which is clinical signal.
- `answers` idempotency key is **`(session, round_index)`**, not `id` — a
  retry with a different client-generated `id` for the same pair updates
  the existing row rather than creating a duplicate.
- Each row is rejected if the pushing user is not `can_write_child` for
  `child_id` (sessions) or for the answer's session's child (answers).

`200`:
```json
{"sessions": {"accepted": [...], "rejected": []}, "answers": {"accepted": [...], "rejected": []}}
```

## `POST /api/v1/sync/rewards/`

Flat array body (unlike sessions, not nested).

| | |
|---|---|
| **Auth** | Bearer JWT |

Body: `[{"id", "child_id", "session_id"?, "kind", "awarded_at"}, ...]`

`session_id`, if given, must belong to `child_id` or the row is rejected.

`200`: `{"accepted": [...], "rejected": [...]}`

## `POST /api/v1/sync/assessments/`

| | |
|---|---|
| **Auth** | Bearer JWT |

Body: `[{"id", "child_id", "starting_level", "assessed_at"}, ...]`

**`starting_level` here is the intake band enum**
(`foundation`\|`intermediate`\|`advanced`) — **not** the same thing as
`children.starting_level` (a 1-4 difficulty tier), despite the identical
wire field name. This is "defect 1" in `backend-map.md`: a tier-like value
(e.g. `"3"`) is rejected, never silently coerced.

`200`: `{"accepted": [...], "rejected": [...]}`
