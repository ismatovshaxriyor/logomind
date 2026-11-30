# App requests (B1–B11)

Flutter ilovasi backend'dan so'ragan endpoint va xatti-harakatlar. Quyidagi
jadval — backend holati; ostida ilovadan kelgan asl matn o'zgartirilmasdan
turibdi.

> Asl hujjatda faqat **B1, B2, B3, B9, B10, B11** bor. **B4–B8 raqamlari
> hujjatda umuman uchramaydi** (bo'sh joy, yo'qolgan so'rov emas — aks holda
> egasi aniqlashtirsin).

| # | So'rov | Holat |
|---|---|---|
| B1 | Logoped bolaning natijalarini o'qishi (`children/{id}/sessions|rewards|assessments|summary`) | **Bajarilgan** — [progress.md](progress.md#reading-a-childs-results-b1); `trend` qo'shimcha maydon |
| B2 | Media arxivlari (`download_url`, `size_bytes`, til bo'yicha bo'lingan) | **Bajarilgan** — [content.md](content.md#media-archives-b2) |
| B3 | `content/packs/current/` va `content/exercises/` ochiq (`AllowAny`) | **Bajarilgan** — [content.md](content.md) |
| B9 | Ovoz yozuvlari | **Bajarilgan** — [progress.md](progress.md#voice-recordings-b9); serverning yopiq diskida, imzolangan havola, 180 kun saqlanadi |
| B10 | `DELETE /api/v1/auth/me/` → `204` | **Bajarilgan** — [accounts.md](accounts.md) |
| B11 | App Review uchun kirish (`REVIEW_PHONE` / `REVIEW_OTP`) | **Bajarilgan** — [accounts.md](accounts.md) |

**B11 bo'yicha farq:** asl matn "SMS yuborishdan *va rate limit'lardan*
chiqarilgan" deydi. Bajarilganda SMS yuborilmaydi, lekin IP bo'yicha throttle
(`otp_request` 5/min, `otp_verify` 15/min) saqlangan: qat'iy kod uchun verify
throttle'ni o'chirish 6 xonali kodni brute-force qilishga yo'l ochardi.

---

# Endpoints the app is waiting on

Written for whoever maintains the Django service. Both are blocking a feature
that is otherwise finished on the client: the code, the screens and the tests
exist, and each is one repository implementation away from working.

Current state: 23 endpoints deployed, neither of these among them.

---

## B1 — a therapist reading a child's results

**Blocks:** the therapist side of the app. A clinician can see who is in their
caseload, assign exercises and write notes — but not how the child did. The
caseload screen says so on screen rather than looking empty, which is honest
and also the whole feature missing.

**Why it does not exist yet.** `progress.md` describes `/sync/*` as write-only
and points at `clinical.md` for the read path; `clinical.md` has assignments and
notes and no progress. The read half was specified away by accident.

### `GET /api/v1/children/{child_id}/sessions/`

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Permission** | `can_read_child` — the same queryset scoping every other child endpoint uses |
| **Pagination** | Yes |

Query: `from`, `to` (ISO dates, inclusive), `exercise_slug`.

```json
{
  "count": 42,
  "next": null,
  "results": [
    {
      "id": "<uuid>",
      "child_id": "<uuid>",
      "exercise_slug": "cog_home_l1",
      "started_at": "2026-08-01T10:00:00Z",
      "finished_at": "2026-08-01T10:04:00Z",
      "answers": [
        {
          "round_index": 0,
          "is_correct": true,
          "answered_at": "2026-08-01T10:01:00Z",
          "response": {"response_ms": 900, "attempts": 1, "prompt_repeats": 0}
        }
      ]
    }
  ]
}
```

**Answers nested, not a separate endpoint.** They are already pushed nested, and
a therapist reading a session always wants its rounds — `response_ms` and
`attempts` are the clinically useful fields, not the fact that the session
happened. A separate `/answers/` endpoint would mean N+1 requests to render one
screen.

**Include unfinished sessions.** `finished_at: null` means the child disengaged,
which is signal a clinician wants. They are already accepted on the write side.

### `GET /api/v1/children/{child_id}/rewards/` and `/assessments/`

Same auth, same scoping, same pagination. Straight reads of what
`/sync/rewards/` and `/sync/assessments/` already accept — no reshaping.

### Optional, and worth more than the three above put together

### `GET /api/v1/children/{child_id}/summary/?from=&to=`

One aggregate instead of paging a year of sessions to compute an average.

```json
{
  "exercises_completed": 84,
  "days_practised": 22,
  "active_seconds": 9400,
  "first_try_rate": 0.61,
  "median_response_ms": 1180,
  "by_module": [
    {"module_code": "cognitive", "exercises": 30, "rounds": 180,
     "first_try_rate": 0.72, "median_response_ms": 980}
  ]
}
```

The client already computes exactly this shape locally — see
`ProgressReportBuilder`. If the server produces the same fields, the therapist
screen reuses the renderer the parent screen already has, and a caseload of
thirty children costs thirty small requests rather than thirty paginated
crawls.

**Two rules to keep, both already true on the client.** A measure moves by more
than 10% before it is reported as having moved: response times from a small
child swing with mood more than with therapy. And a module needs at least five
scored rounds before it earns a row — one lucky guess must not mark a whole
section a weakness.

### After it lands, on the app side

`ClinicalRepository` grows three reads; `CaseloadChildPage` gains a results
section that reuses `ProgressReport`. Roughly a day, most of it screen work.

---

## B2 — somewhere to download media from

**Blocks:** new exercises arriving with their artwork. Documents already sync —
`ContentSyncService` pulls them, installs them and calls
`MediaResolver.invalidate()` — but the images and audio they reference have no
URL, so a newly published exercise renders a neutral placeholder.

### Add to `GET /api/v1/content/packs/current/`

```json
{
  "id": "<uuid>",
  "version": "5",
  "channel": "stable",
  "checksum": "sha256:…",
  "download_url": "https://…/packs/5/media.zip",
  "size_bytes": 8412300,
  "published_at": "…",
  "is_current": true
}
```

`checksum` is already in the schema and unused — that field existing is what
suggests an archive was the original intent. Keep it: the client verifies after
download, because a truncated zip is worse than no zip.

`size_bytes` so the app can warn before pulling 40 MB over mobile data. A
family in a village on a metered connection is the normal case here.

### The archive

Flat, matching the paths inside exercise documents:

```
images/dog.svg
images/apple.svg
audio/vo/uz/it.mp3
photos/market.jpg
```

`MediaResolver` already looks in `packRoot` first and falls back to bundled
assets, so unpacking into that directory is all the client has to do. `dio` and
`archive` are already dependencies for exactly this.

### One decision worth making now, not later

**Split the archive per language.** Voice-over is 258 phrases × 3 languages;
once recorded it will dwarf the images. A family that uses only Uzbek should not
download Russian and English audio.

```
GET /content/packs/current/?channel=stable
  → media_url,      images and shared assets
  → audio_url_uz,  audio_url_ru,  audio_url_en
```

Doing this after the first pack ships means re-cutting every archive and
shipping a client that understands both layouts. Doing it now costs one extra
field.

### After it lands, on the app side

`ContentSyncService` gains a download step: fetch, verify the checksum, unpack
into `packRoot`, invalidate the resolver. Resumable, and skipped entirely on a
metered connection unless the user says otherwise. Roughly a day.

---

## B3 — content without an account (smaller, but it decides who benefits)

Every `/content/` endpoint requires a bearer token today, so the family the app
was built for — offline-first, no account, phone auth not yet switched on —
never receives a content update at all. Only signed-in users do.

Either `AllowAny` on the two read endpoints, or a device token issued without a
sign-up. Content is published, identical for everyone, and about nobody.

---

## B9 — somewhere to send voice recordings

Newly relevant. The `speak` engine now records a child saying a word, and those
recordings are accumulating on devices with nowhere to go: the whole point is a
therapist listening to them.

### `POST /api/v1/children/{child_id}/recordings/`

Multipart: `file` (m4a, a few tens of KB), `exercise_slug`, `prompt_id`,
`session_id` (optional), `recorded_at`, `duration_ms`, and a client-generated
`id` so a retry updates rather than duplicating.

`can_write_child`, and **only** that: this is a child's voice, and the access
rule has to be the same one guarding everything else about them.

`GET /api/v1/children/{child_id}/recordings/` for the therapist, returning a
short-lived signed URL per row rather than the bytes.

The client already tracks upload state (`recording_rows.uploaded_at`), prunes
delivered recordings after 60 days and caps the pending queue at 200. It needs
the endpoint and nothing else.

---

## B10 — deleting the account (store blocker)

**Blocks:** App Store submission. Guideline 5.1.1(v): an app that lets people
create an account must let them delete it from inside the app. Google Play asks
for the same in its data-deletion declaration.

### `DELETE /api/v1/auth/me/`

| | |
|---|---|
| **Auth** | Bearer JWT |
| **Response** | `204 No Content` |

Deletes the user and everything they own — children, sessions, recordings,
access grants, refresh tokens. A therapist's account removes their notes and
assignments but not the children, who belong to the parent. Not a soft delete
with a 30-day restore unless the privacy policy says so.

The client already calls it, last, from Profile → Privacy → Delete everything
(`DataDeletionService`). Until it exists the endpoint answers 404 and the app
tells the family the deletion was only partial — honest, but App Review will
reject it.

## B11 — a sign-in for App Review (store blocker)

Parents sign in by SMS code. An Apple or Google reviewer has no Uzbek phone
number, and "the reviewer could not sign in" is a rejection.

Either a fixed test number whose OTP is always the same code (e.g.
`+998 90 000 00 00` → `000000`), excluded from SMS sending and rate limits; or
a review-only email/password account. Its credentials go in App Store Connect →
App Review Information, and in Play Console → App access.

---

## Priority

| | Why |
|---|---|
| **B10** | App Store rejects the build without it |
| **B11** | Reviewers on both stores cannot get past sign-in without it |
| **B1** | The therapist role is half-built without it — the caseload screen currently admits this to the user |
| **B2** | Every content update ships without its artwork until this exists |
| **B9** | Recordings are being made now and have nowhere to go |
| **B3** | Cheap, and decides whether updates reach families without accounts |

B1's optional `summary` endpoint is the highest value-per-hour of anything on
this page: it is the difference between a therapist screen that works for a
caseload of thirty and one that pages through a year of sessions to draw an
average.
