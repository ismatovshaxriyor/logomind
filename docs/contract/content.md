# Content

`/api/v1/content/`

`content_packs`, `exercises` — server -> device only, read-only from the
app's point of view. Never touches the progress path. See
`backend-map.md` "The rule everything follows" and "Column rules that are
not obvious".

## `GET /api/v1/content/packs/current/`

The currently published pack for a channel. Only one pack per channel is
`is_current` at a time.

| | |
|---|---|
| **Auth** | Bearer JWT |

Query: `channel` (default `stable`; also `beta`).

`200`: `{"id", "version", "channel", "checksum", "published_at", "is_current"}`
`404`: no current pack for that channel yet.

## `GET /api/v1/content/exercises/`

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Sahifalash** | Ha |

Query: `pack` (uuid, filter to one pack's exercises), `since` (ISO
datetime, incremental sync — returns only exercises updated after it).

`200`: paginated list of
`{"id", "pack", "slug", "document", "module_code", "level", "diagnoses", "age_min_months", "age_max_months", "updated_at"}`.

`document` is the single source of truth for exercise content — a content
change never requires a schema migration. `module_code`/`level`/`diagnoses`/
`age_min_months`/`age_max_months` are duplicated out of it purely so they can
be indexed and filtered on; they are re-derived from `document` on every
save and are never editable directly (see `manage.py import_content`).

### Import content (operator-only, not an HTTP endpoint)

```bash
python manage.py import_content path/to/pack.json --channel stable --set-current
```

Expects `{"version", "checksum"?, "exercises": [{"slug", "module_code", "level", "diagnoses", "age_months": {"min", "max"}, ...}]}`.
