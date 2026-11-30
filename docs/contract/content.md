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
| **Auth** | Ommaviy (`AllowAny`) — B3. Authorization sarlavhasi e'tiborga olinmaydi (eskirgan token ham 401 bermaydi) |

Query: `channel` (default `stable`; also `beta`).

`200`:
```json
{
  "id": "<uuid>", "version": "5", "channel": "stable",
  "checksum": "sha256:…", "published_at": "…", "is_current": true,
  "media_url": "https://…/packs/stable/5/media.zip",
  "download_url": "https://…/packs/stable/5/media.zip",
  "size_bytes": 8412300,
  "audio_url_uz": "https://…/packs/stable/5/audio-uz.zip",
  "audio_size_bytes_uz": 5100000, "audio_checksum_uz": "sha256:…",
  "audio_url_ru": null, "audio_size_bytes_ru": null, "audio_checksum_ru": null,
  "audio_url_en": null, "audio_size_bytes_en": null, "audio_checksum_en": null
}
```
`404`: no current pack for that channel yet.

### Media archives (B2)

* `media_url` — shared archive (images and anything language-neutral);
  `download_url` is the same URL under the name the first draft used.
  `size_bytes` and `checksum` (`sha256:<hex>`) describe it; the client
  verifies both after download (a truncated zip is worse than none).
* **Audio is split per language** — `audio_url_{uz,ru,en}` with
  `audio_size_bytes_*` and `audio_checksum_*`, so a family downloads only its
  own language.
* Every one of these is `null` until published; a pack may have images long
  before it has audio.
* Archives are **flat**, matching the paths inside exercise documents
  (`images/dog.svg`, `audio/vo/uz/it.mp3`, `photos/market.jpg`). Entries with
  absolute paths or `..` are refused at publish time.
* The files are plain static files served by Caddy (resumable: `Range`
  requests work) — not by Django, and the API accepts no uploads. See
  `publish_media` below and `docs/DEPLOY.md`.

## `GET /api/v1/content/exercises/`

| | |
|---|---|
| **Auth** | Ommaviy (`AllowAny`) — B3 |
| **Sahifalash** | Ha |

Query: `pack` (uuid, filter to one pack's exercises), `since` (ISO
datetime, incremental sync — returns only exercises updated **strictly
after** it; a value without a zone is read as UTC). A malformed `pack` or
`since` is `400` (`{"pack": [...]}` / `{"since": [...]}`).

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

The whole file is validated first (`level` 1-4 integer, `diagnoses` list of
strings, `age_months.min <= max`, unique slugs); on any problem nothing is
written and the command exits with the list of problems. Re-running is
idempotent. Re-importing a pack without `--set-current` never demotes it.

## `manage.py publish_media <version> [--channel stable|beta]`

Records a pack's archives (B2). Put the zips in
`packs/<channel>/<version>/` as `media.zip`, `audio-uz.zip`, `audio-ru.zip`,
`audio-en.zip`, then run the command: whatever exists is measured (size,
sha256), checked (valid zip, no path traversal) and written to the pack.
Missing files are left alone, so audio can follow the images. A bad archive
blocks the whole publish. Needs `PACKS_BASE_URL`.
