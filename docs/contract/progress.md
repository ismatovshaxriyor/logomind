# Progress sync

`/api/v1/sync/`

`sessions`, `answers`, `rewards`, `assessments` — device -> server, **write
only**. There is no read endpoint under `/sync/`, and there never should be
(the therapist/parent read path is the separate `children/{id}/…` endpoints
at the end of this file — B1): SQLite on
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

---

# Reading a child's results (B1)

Separate from `/sync/` — the device never reads through these. All four are
`GET`, Bearer JWT, scoped by `Child.objects.readable_by` (owner, or any
grant, read-only grants included). A child the caller cannot read answers
`404`, identical to a child that does not exist. Any write method is `405`.

Common query: `from`, `to` — ISO dates (`2026-08-01`), **both inclusive**,
read as calendar days in `Asia/Tashkent`. A malformed date or `from > to` is
`400` (`{"from": [...]}`). All timestamps on the wire are UTC (`…Z`).

| Endpoint | Rows | Extra query |
|---|---|---|
| `GET /children/{id}/sessions/` | `{id, child_id, exercise_slug, started_at, finished_at, answers: [{round_index, is_correct, answered_at, response}]}`, newest first, **unfinished sessions included** | `exercise_slug` |
| `GET /children/{id}/rewards/` | `{id, child_id, session_id, kind, awarded_at}` | |
| `GET /children/{id}/assessments/` | `{id, child_id, starting_level, assessed_at}` (`starting_level` is the intake band enum) | |

All three are paginated (`page`, 20). Answers are nested in `sessions` (one
request per screen, no N+1); they are ordered by `round_index`.

## `GET /children/{id}/summary/?from=&to=`

```json
{
  "exercises_completed": 84, "days_practised": 22, "active_seconds": 9400,
  "first_try_rate": 0.61, "median_response_ms": 1180,
  "by_module": [{"module_code": "cognitive", "exercises": 30, "rounds": 180,
                 "first_try_rate": 0.72, "median_response_ms": 980}],
  "trend": {"first_try_rate": "up", "median_response_ms": "flat"}
}
```

The contract names the fields but not how they are computed; these are the
definitions used (see `apps/progress/summary.py`):

* a *scored round* is any stored answer;
* `exercises_completed` — sessions with `finished_at` (abandoned ones don't count);
* `days_practised` — distinct local days with **any** session started — the
  child showed up, finished or not;
* `active_seconds` — sum of `finished_at - started_at` over finished sessions;
* `first_try_rate` — correct rounds with `response.attempts == 1` (absent
  counts as 1) divided by scored rounds, 2 decimals; `null` with no rounds;
* `median_response_ms` — median of numeric, non-negative
  `response.response_ms` (anything else is ignored), `null` if none;
* `by_module` — by the exercise's `module_code`; **a module needs ≥ 5 scored
  rounds** to get a row. Sessions whose exercise is not in the catalogue count
  in the totals but get no module row.
* `trend` — present only when **both** `from` and `to` are given. Compares with
  the equal-length period right before; a measure is `up`/`down` only if it
  moved by **more than 10 %**, otherwise `flat`; `null` unless both periods
  have ≥ 5 scored rounds. `down` for `median_response_ms` means *faster*.
  (`trend` is an addition to the requested shape; clients may ignore it.)
