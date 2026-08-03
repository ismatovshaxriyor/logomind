# Backend map (original spec)

This is the original contract this backend was built from, kept verbatim for
reference. It was written for a Supabase/Postgres backend with RLS policies
and `client.from(...)` calls straight from Dart. **This project implements it
on Django instead** — see
[`BACKEND_SETUP.md` on the `main` branch](https://github.com/ismatovshaxriyor/logomind/blob/main/BACKEND_SETUP.md)
for what that changes and what it doesn't.

*(This branch, `api-docs`, carries only the API reference docs — the files
below, flattened to the repo root — so you can pull it into another
project's working files without the Django source. Full source + this same
content under `docs/` lives on `main`.)*

The short version: every rule below still holds. `can_read_child` /
`can_write_child` are no longer SQL functions — they're
`apps.children.access.ChildQuerySet.readable_by` / `.writable_by`, the single
place that decides child access, called from every viewset that touches a
child-scoped table. RLS policies became DRF permissions + queryset scoping.
`auth.users` + `profiles` collapsed into one `apps.accounts.User` model. The
`session_notes` migration below was applied as a Django migration on
`apps.clinical.SessionNote` with the same columns, constraints, and indexes.

---

The contract between the app and Postgres, table by table.

BACKEND_SETUP.md tells an operator how to stand the project up. This file
tells an engineer what each table is *for*, which Dart file talks to it, and
what still has to be built. Read it before adding a column, a policy, or a
call to `client.from(...)`.

## The rule everything follows

**SQLite is the source of truth for everything a child does. Postgres is a
backup and the channel a therapist reads through.**

Every consequence below follows from that sentence:

- The app is fully usable with no keys, no account and no signal. Backend work
  must never introduce a screen that breaks without a network.
- Progress sync is one-directional, device → server. There is no merge
  logic because there is nothing to merge.
- Content flows the other way — server → device — but through versioned content
  packs, never through the progress path.
- A failed push is not an error state. Rows keep a null `synced_at` and the
  next tick retries.

Anything that violates this is a design change, not an implementation detail.

## Identity

| Concept | Where it lives | Notes |
|---|---|---|
| Account | auth.users (Supabase) | Created by sign-up. The app never writes here. |
| Profile | public.profiles | Created by the on_auth_user_created trigger, never by the client. |
| Role | profiles.role — parent \| logoped \| center | Also cached locally in SettingRows so the UI has a role before any network call. |
| Child | public.children | Has an owner_id, never a user account. Children never sign in. |

Access to a child is decided by two SECURITY DEFINER functions, and nothing
else may re-implement that logic:

```
can_read_child(uuid)   -- owner, or anyone with a child_access grant
can_write_child(uuid)  -- owner, or a grant with can_edit = true
```

Deleting a child stays with the owner alone — a therapist with edit access
cannot destroy a clinical record.

## Table map

Local is the Drift table in `lib/data/local/tables.dart`. Direction is which
way rows move.

| Postgres table | Local | Direction | Written by | Read by | Status |
|---|---|---|---|---|---|
| profiles | SettingRows (role only) | ← server | trigger | app, on sign-in | ❌ not wired |
| children | ChildRows | → server | _pushChildren | therapist | ⚠️ push only |
| child_diagnoses | ChildDiagnosisRows | → server | _pushChildren | therapist | ⚠️ push only |
| child_access | — | ↔ | owner (grant), grantee (read) | both | ❌ not wired |
| exercises | ExerciseRows | ← server | CMS / service role | app | ❌ not wired |
| content_packs | — | ← server | CMS / service role | app | ❌ not wired |
| sessions | SessionRows | → server | _pushSessions | therapist | ✅ |
| answers | AnswerRows | → server | _pushSessions | therapist | ✅ |
| rewards | RewardRows | → server | _pushRewards | therapist | ✅ |
| assessments | AssessmentRows | → server | _pushAssessments | therapist | ⚠️ see defect 1 |
| assignments | — | ← server | therapist | parent app | ❌ not wired |
| session_notes | — | ↔ | therapist | therapist | ❌ table does not exist |

Everything marked ❌ has schema (or needs schema) but no Dart calling it. That
list is the backend backlog.

### Column rules that are not obvious

- `children` has no avatar column, deliberately. Photographs of children
  stay on the device. Adding one turns a local app into a processor of
  biometric data about minors — see COMPLIANCE.md.
- `sessions.finished_at` is nullable and never backfilled. An unfinished
  session means a child disengaged, which is clinical signal, not dirty data.
- `answers` is keyed `(session_id, round_index)`. That is what makes a retry
  idempotent. Do not add a surrogate key as the conflict target.
- `exercises.document` is `jsonb`. A content change must never be a schema
  migration. Selection columns (`module_code`, level, diagnoses,
  `age_*_months`) are duplicated out of the document only so they can be
  indexed.
- **`children.starting_level` is smallint 1–4, but assessments.starting_level
  is the enum foundation|intermediate|advanced.** They are different things:
  one is a difficulty tier, the other an intake band. Locally both are the
  matching type already. (Django note: this is "defect 1" — see
  `apps.progress.models.Assessment.intake_band`, which uses
  `db_column="starting_level"` so the wire/JSON shape is unchanged while the
  Python types stay distinct.)

## What is not built

Each item below is a self-contained piece of work. Acceptance criteria are
written so they can be checked without reading the implementation.

### 1. Sign-in (`profiles`)

Nothing in the app ever calls signIn. SyncService.pushPending() reaches
`if (client.auth.currentUser == null) return;` on every tick and stops there —
the entire backend is unreachable today, not partly reachable.

- Email + password for therapists and centres; phone OTP for parents, who
  frequently have no email address.
- On success, read profiles.role and cache it locally.
- With no Supabase keys compiled in, the sign-in entry point is not shown at
  all — it is not a disabled button, it is absent.

*Done when:* a signed-in account survives an app restart, and signing out stops
sync without deleting a single local row.

### 2. Grant access to a child (`child_access`)

A therapist must never discover children by browsing. The parent initiates.

- Parent generates a short-lived invite for one child.
- Therapist redeems it; that writes one child_access row.
- Parent can revoke, which deletes that row and removes access immediately —
  RLS enforces this, so no client-side filtering is involved.

*Done when:* a therapist's caseload query returns a child after redemption and
returns nothing after revocation, with no app-side filtering in between.

### 3. Assignments (`assignments`)

The table exists and has an index. There is no UI and no query.

- Therapist assigns an exercise slug to a child, optionally with a due date and
  a note.
- The parent's home screen shows outstanding assignments above the daily plan.
- Completing the exercise sets completed_at.

*Done when:* an assignment created on a therapist's device appears on the
parent's home screen after one sync cycle, and disappears when done.

### 4. Session notes — new migration required

There is no session_notes table. Add one:

```sql
create table session_notes (
  id         uuid        primary key default gen_random_uuid(),
  child_id   uuid        not null references children (id) on delete cascade,
  author_id  uuid        not null references profiles (id) on delete cascade,
  session_id uuid        references sessions (id) on delete set null,
  body       text        not null check (char_length(body) between 1 and 4000),
  created_at timestamptz not null default now()
);

create index session_notes_child_idx on session_notes (child_id, created_at desc);

alter table session_notes enable row level security;

create policy session_notes_read on session_notes
  for select using (can_read_child(child_id));
create policy session_notes_write on session_notes
  for all using (can_write_child(child_id)) with check (can_write_child(child_id));
```

session_id is nullable and on delete set null: a note about a child's week
is not about one session, and deleting a session must not erase a clinician's
observation.

Also add, in the same migration:

```sql
create index assignments_author_idx on assignments (assigned_by, created_at desc);
```
