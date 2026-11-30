"""B9: voice recordings — the strictest access rule in the service."""

import io
import logging
import uuid
from datetime import timedelta

import pytest
from django.core import signing
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone

from apps.accounts.models import User
from apps.common.factories import ChildFactory, LogopedFactory, ParentFactory, auth, grant
from apps.progress import recordings
from apps.progress.models import Recording, Session

pytestmark = pytest.mark.django_db

ROLES = ["owner", "editor", "reader", "stranger"]
# upload: owner/editor write; reader can see the child but not write; stranger can't see it.
UPLOAD_STATUS = {"owner": 201, "editor": 201, "reader": 403, "stranger": 404}
READABLE = {"owner": True, "editor": True, "reader": True, "stranger": False}

M4A = b"\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00M4A mp42isom" + b"\x01" * 200


@pytest.fixture
def world():
    owner = ParentFactory()
    child = ChildFactory(owner=owner)
    editor, reader, stranger = LogopedFactory(), LogopedFactory(), LogopedFactory()
    grant(child, editor, can_edit=True)
    grant(child, reader, can_edit=False)
    return {
        "child": child,
        "owner": owner,
        "editor": editor,
        "reader": reader,
        "stranger": stranger,
    }


def url(child):
    return f"/api/v1/children/{child.id}/recordings/"


def payload(**over):
    body = {
        "id": str(uuid.uuid4()),
        "file": SimpleUploadedFile("a.m4a", M4A, content_type="audio/mp4"),
        "exercise_slug": "speak_it",
        "prompt_id": "it",
        "recorded_at": "2026-08-01T10:00:00Z",
        "duration_ms": 1800,
    }
    body.update(over)
    return {k: v for k, v in body.items() if v is not None}


def upload(client, child, **over):
    return client.post(url(child), payload(**over), format="multipart")


class TestAccessMatrix:
    def test_401(self, api_client, world):
        assert (
            api_client.post(url(world["child"]), payload(), format="multipart").status_code == 401
        )
        assert api_client.get(url(world["child"])).status_code == 401

    @pytest.mark.parametrize("role", ROLES)
    def test_upload(self, api_client, world, role):
        auth(api_client, world[role])
        resp = upload(api_client, world["child"])
        assert resp.status_code == UPLOAD_STATUS[role]
        stored = Recording.objects.count()
        assert stored == (1 if resp.status_code == 201 else 0)
        if stored:
            assert recordings.path_for(Recording.objects.get()).read_bytes() == M4A
        else:
            assert not list(
                recordings.path_for(
                    Recording(child=world["child"], id=uuid.uuid4())
                ).parent.parent.glob("*/*")
            )

    @pytest.mark.parametrize("role", ROLES)
    def test_list(self, api_client, world, role):
        auth(api_client, world["owner"])
        upload(api_client, world["child"])
        auth(api_client, world[role])
        resp = api_client.get(url(world["child"]))
        assert resp.status_code == (200 if READABLE[role] else 404)

    def test_unknown_child_is_404_for_both(self, api_client, world):
        auth(api_client, world["owner"])
        ghost = ChildFactory.build(id=uuid.uuid4())
        assert upload(api_client, ghost).status_code == 404
        assert api_client.get(url(ghost)).status_code == 404

    def test_another_childs_recordings_never_appear(self, api_client, world):
        other = ChildFactory()
        other_owner = other.owner
        auth(api_client, other_owner)
        upload(api_client, other)
        auth(api_client, world["owner"])
        mine = upload(api_client, world["child"]).json()["id"]
        ids = [r["id"] for r in api_client.get(url(world["child"])).json()["results"]]
        assert ids == [mine]

    def test_revoked_grant_stops_listing_and_uploading(self, api_client, world):
        auth(api_client, world["editor"])
        assert upload(api_client, world["child"]).status_code == 201
        world["child"].access_grants.filter(grantee=world["editor"]).delete()
        assert upload(api_client, world["child"]).status_code == 404
        assert api_client.get(url(world["child"])).status_code == 404

    def test_a_downgraded_grant_can_no_longer_upload(self, api_client, world):
        auth(api_client, world["editor"])
        world["child"].access_grants.filter(grantee=world["editor"]).update(can_edit=False)
        assert upload(api_client, world["child"]).status_code == 403

    def test_there_is_no_delete_or_put(self, api_client, world):
        auth(api_client, world["owner"])
        for method in ("put", "patch", "delete"):
            assert getattr(api_client, method)(url(world["child"])).status_code == 405


class TestUpload:
    def test_response_shape(self, api_client, world):
        auth(api_client, world["owner"])
        session = Session.objects.create(
            child=world["child"], exercise_slug="x", started_at=timezone.now()
        )
        body = upload(api_client, world["child"], session_id=str(session.id)).json()
        assert set(body) == {
            "id", "child_id", "session_id", "exercise_slug", "prompt_id", "recorded_at",
            "duration_ms", "size_bytes", "file_url", "file_url_expires_at",
        }  # fmt: skip
        assert body["child_id"] == str(world["child"].id) and body["session_id"] == str(session.id)
        assert body["size_bytes"] == len(M4A) and body["recorded_at"] == "2026-08-01T10:00:00Z"
        assert "/api/v1/recordings/" in body["file_url"] and "token=" in body["file_url"]

    def test_session_is_optional(self, api_client, world):
        auth(api_client, world["owner"])
        assert upload(api_client, world["child"]).json()["session_id"] is None

    def test_empty_session_field_in_multipart_means_none(self, api_client, world):
        auth(api_client, world["owner"])
        assert upload(api_client, world["child"], session_id="").json()["session_id"] is None

    def test_session_of_another_child_is_rejected(self, api_client, world):
        foreign = Session.objects.create(
            child=ChildFactory(), exercise_slug="x", started_at=timezone.now()
        )
        auth(api_client, world["owner"])
        resp = upload(api_client, world["child"], session_id=str(foreign.id))
        assert resp.status_code == 400 and "session_id" in resp.json()
        assert not Recording.objects.exists()

    def test_deleting_the_session_keeps_the_recording(self, api_client, world):
        session = Session.objects.create(
            child=world["child"], exercise_slug="x", started_at=timezone.now()
        )
        auth(api_client, world["owner"])
        rec_id = upload(api_client, world["child"], session_id=str(session.id)).json()["id"]
        session.delete()
        assert Recording.objects.get(pk=rec_id).session_id is None
        assert recordings.path_for(Recording.objects.get()).exists()

    @pytest.mark.parametrize(
        ("over", "field"),
        [
            ({"id": None}, "id"),
            ({"id": "nope"}, "id"),
            ({"file": None}, "file"),
            ({"exercise_slug": None}, "exercise_slug"),
            ({"exercise_slug": "x" * 151}, "exercise_slug"),
            ({"prompt_id": None}, "prompt_id"),
            ({"recorded_at": None}, "recorded_at"),
            ({"recorded_at": "yesterday"}, "recorded_at"),
            ({"duration_ms": None}, "duration_ms"),
            ({"duration_ms": 0}, "duration_ms"),
            ({"duration_ms": -5}, "duration_ms"),
            ({"duration_ms": "long"}, "duration_ms"),
            ({"duration_ms": 120_001}, "duration_ms"),
        ],
    )
    def test_invalid_fields_are_400_and_store_nothing(self, api_client, world, over, field):
        auth(api_client, world["owner"])
        resp = upload(api_client, world["child"], **over)
        assert resp.status_code == 400 and field in resp.json()
        assert not Recording.objects.exists()
        assert not recordings.path_for(
            Recording(child=world["child"], id=uuid.uuid4())
        ).parent.exists()

    @pytest.mark.parametrize(
        "content",
        [
            b"RIFF....WAVEfmt ",
            b"ID3\x03\x00\x00\x00\x00\x00\x00data",
            b"<html>nope</html>" * 5,
            b"short",
        ],
        ids=["wav", "mp3", "html", "tiny"],
    )
    def test_only_mp4_audio_is_accepted(self, api_client, world, content):
        auth(api_client, world["owner"])
        file = SimpleUploadedFile("a.m4a", content, content_type="audio/mp4")  # name/type lie
        resp = upload(api_client, world["child"], file=file)
        assert resp.status_code == 400 and "file" in resp.json()
        assert not Recording.objects.exists()

    def test_empty_file_rejected(self, api_client, world):
        auth(api_client, world["owner"])
        resp = upload(api_client, world["child"], file=SimpleUploadedFile("a.m4a", b""))
        assert resp.status_code == 400

    def test_too_large_file_rejected(self, api_client, world, settings):
        settings.RECORDINGS_MAX_BYTES = 100
        auth(api_client, world["owner"])
        resp = upload(api_client, world["child"])  # 224 bytes
        assert resp.status_code in (400, 413)
        assert not Recording.objects.exists()

    def test_oversized_request_is_refused_before_parsing(self, api_client, world, settings):
        settings.RECORDINGS_MAX_BYTES = 100
        auth(api_client, world["owner"])
        big = SimpleUploadedFile("a.m4a", M4A + b"\x00" * (70 * 1024))
        resp = upload(api_client, world["child"], file=big)
        assert resp.status_code == 413 and not Recording.objects.exists()

    def test_other_content_types_are_not_parsed(self, api_client, world):
        auth(api_client, world["owner"])
        resp = api_client.post(url(world["child"]), {"id": str(uuid.uuid4())}, format="json")
        assert resp.status_code == 415

    def test_disabled_hosts_refuse_with_503_and_store_nothing(self, api_client, world, settings):
        settings.RECORDINGS_ENABLED = False
        auth(api_client, world["owner"])
        resp = upload(api_client, world["child"])
        assert resp.status_code == 503
        assert resp.json() == {"detail": "Ovoz yozuvlari bu serverda yoqilmagan."}
        assert not Recording.objects.exists()
        assert api_client.get(url(world["child"])).status_code == 200  # reading still works

    def test_per_child_cap(self, api_client, world, settings):
        settings.RECORDINGS_MAX_PER_CHILD = 2
        auth(api_client, world["owner"])
        assert upload(api_client, world["child"]).status_code == 201
        assert upload(api_client, world["child"]).status_code == 201
        assert upload(api_client, world["child"]).status_code == 400
        assert Recording.objects.count() == 2

    def test_upload_rate_limit(self, api_client, world, settings):
        from rest_framework.throttling import SimpleRateThrottle

        auth(api_client, world["owner"])
        original = SimpleRateThrottle.THROTTLE_RATES
        SimpleRateThrottle.THROTTLE_RATES = {**original, "recording_upload": "2/hour"}
        try:
            codes = [upload(api_client, world["child"]).status_code for _ in range(3)]
        finally:
            SimpleRateThrottle.THROTTLE_RATES = original
        assert codes == [201, 201, 429]

    def test_the_file_is_named_by_uuids_only(self, api_client, world):
        auth(api_client, world["owner"])
        evil = SimpleUploadedFile("../../etc/passwd.m4a", M4A)
        upload(api_client, world["child"], file=evil)
        rec = Recording.objects.get()
        path = recordings.path_for(rec)
        assert path.name == f"{rec.id}.m4a" and path.parent.name == str(world["child"].id)
        assert path.resolve().is_relative_to(recordings.path_for(rec).parent.parent.resolve())


class TestIdempotency:
    def test_retry_with_the_same_id_updates_not_duplicates(self, api_client, world):
        auth(api_client, world["owner"])
        rid = str(uuid.uuid4())
        first = upload(api_client, world["child"], id=rid)
        again = upload(api_client, world["child"], id=rid, duration_ms=2500)
        assert (first.status_code, again.status_code) == (201, 200)
        assert Recording.objects.count() == 1
        assert Recording.objects.get().duration_ms == 2500
        assert len(list(recordings.path_for(Recording.objects.get()).parent.iterdir())) == 1

    def test_retry_with_a_new_file_replaces_the_old_one(self, api_client, world):
        auth(api_client, world["owner"])
        rid = str(uuid.uuid4())
        upload(api_client, world["child"], id=rid)
        newer = M4A + b"EXTRA"
        upload(api_client, world["child"], id=rid, file=SimpleUploadedFile("a.m4a", newer))
        rec = Recording.objects.get()
        assert recordings.path_for(rec).read_bytes() == newer and rec.size_bytes == len(newer)

    def test_an_id_that_belongs_to_another_child_is_never_overwritten(self, api_client, world):
        other = ChildFactory()
        auth(api_client, other.owner)
        rid = upload(api_client, other).json()["id"]
        original = recordings.path_for(Recording.objects.get(pk=rid)).read_bytes()
        auth(api_client, world["owner"])
        resp = upload(
            api_client, world["child"], id=rid, file=SimpleUploadedFile("a.m4a", M4A + b"HACK")
        )
        assert resp.status_code == 400 and "id" in resp.json()
        rec = Recording.objects.get(pk=rid)
        assert rec.child_id == other.id
        assert recordings.path_for(rec).read_bytes() == original


class TestListing:
    def test_newest_first_with_filters_and_pagination(self, api_client, world):
        auth(api_client, world["owner"])
        for day, slug in ((1, "a"), (2, "b"), (3, "a")):
            upload(
                api_client,
                world["child"],
                exercise_slug=slug,
                recorded_at=f"2026-08-0{day}T10:00:00Z",
            )
        get = lambda **q: api_client.get(url(world["child"]), q).json()  # noqa: E731
        assert [r["recorded_at"][:10] for r in get()["results"]] == [
            "2026-08-03",
            "2026-08-02",
            "2026-08-01",
        ]
        assert get(exercise_slug="a")["count"] == 2
        assert get(**{"from": "2026-08-02", "to": "2026-08-02"})["count"] == 1
        assert api_client.get(url(world["child"]), {"from": "x"}).status_code == 400

    def test_paginated_no_n_plus_one(self, api_client, world, django_assert_max_num_queries):
        auth(api_client, world["owner"])
        for _ in range(22):
            upload(api_client, world["child"])
        with django_assert_max_num_queries(6):
            body = api_client.get(url(world["child"])).json()
        assert body["count"] == 22 and len(body["results"]) == 20

    def test_a_reader_gets_working_links_too(self, api_client, world):
        auth(api_client, world["owner"])
        upload(api_client, world["child"])
        auth(api_client, world["reader"])
        link = api_client.get(url(world["child"])).json()["results"][0]["file_url"]
        anon = type(api_client)()
        resp = anon.get(link)
        assert resp.status_code == 200 and b"".join(resp.streaming_content) == M4A


def file_url(client, child, rec_id):
    rows = client.get(url(child)).json()["results"]
    return next(r["file_url"] for r in rows if r["id"] == rec_id)


class TestSignedFile:
    @pytest.fixture
    def rec(self, api_client, world):
        auth(api_client, world["owner"])
        body = upload(api_client, world["child"]).json()
        return body, body["file_url"], type(api_client)()  # anonymous client

    def test_serves_the_bytes_with_safe_headers(self, rec):
        body, link, anon = rec
        resp = anon.get(link)
        assert resp.status_code == 200
        assert b"".join(resp.streaming_content) == M4A
        assert resp["Content-Type"] == "audio/mp4" and resp["Content-Length"] == str(len(M4A))
        assert resp["Cache-Control"] == "private, no-store"
        assert resp["X-Content-Type-Options"] == "nosniff"

    def test_needs_no_bearer_token(self, rec):
        _, link, anon = rec
        anon.credentials(HTTP_AUTHORIZATION="Bearer garbage")
        assert anon.get(link).status_code == 200

    @pytest.mark.parametrize("query", ["", "?token=", "?token=garbage", "?token=a:b:c"])
    def test_missing_or_bad_token_is_403(self, rec, query):
        body, _, anon = rec
        assert anon.get(f"/api/v1/recordings/{body['id']}/file/{query}").status_code == 403

    def test_a_token_is_bound_to_its_recording(self, api_client, world, rec):
        body, link, anon = rec
        other = upload(api_client, world["child"]).json()
        token = link.split("token=")[1]
        assert anon.get(f"/api/v1/recordings/{other['id']}/file/?token={token}").status_code == 403

    def test_token_signed_for_something_else_is_refused(self, rec):
        body, _, anon = rec
        forged = signing.dumps({"r": body["id"]}, salt="some-other-salt")
        assert anon.get(f"/api/v1/recordings/{body['id']}/file/?token={forged}").status_code == 403

    def test_link_expires(self, rec, settings):
        body, link, anon = rec
        assert anon.get(link).status_code == 200
        settings.RECORDING_URL_TTL_SECONDS = -1
        assert anon.get(link).status_code == 403

    def test_deleted_recording_is_404_not_a_crash(self, rec):
        body, link, anon = rec
        Recording.objects.all().delete()
        assert anon.get(link).status_code == 404

    def test_row_without_file_is_404(self, rec):
        body, link, anon = rec
        recordings.path_for(Recording.objects.get()).unlink()
        assert anon.get(link).status_code == 404

    def test_only_get(self, rec):
        body, link, anon = rec
        assert anon.post(link).status_code == 405


class TestDeletion:
    def make(self, api_client, owner, child, n=2):
        auth(api_client, owner)
        return [upload(api_client, child).json()["id"] for _ in range(n)]

    def test_deleting_a_child_deletes_the_audio(
        self, api_client, world, django_capture_on_commit_callbacks
    ):
        self.make(api_client, world["owner"], world["child"])
        folder = recordings.path_for(Recording.objects.first()).parent
        assert len(list(folder.iterdir())) == 2
        with django_capture_on_commit_callbacks(execute=True):
            assert api_client.delete(f"/api/v1/children/{world['child'].id}/").status_code == 204
        assert not Recording.objects.exists()
        assert not folder.exists()

    def test_b10_account_deletion_removes_rows_and_files(
        self, api_client, world, django_capture_on_commit_callbacks
    ):
        self.make(api_client, world["owner"], world["child"])
        root = recordings.path_for(Recording.objects.first()).parent.parent
        with django_capture_on_commit_callbacks(execute=True):
            assert api_client.delete("/api/v1/auth/me/").status_code == 204
        assert not Recording.objects.exists()
        assert not any(root.rglob("*.m4a")) and not any(root.rglob("*"))
        assert not User.objects.filter(pk=world["owner"].pk).exists()

    def test_a_therapist_deleting_their_account_leaves_the_childs_recordings(
        self, api_client, world
    ):
        self.make(api_client, world["editor"], world["child"], n=1)
        auth(api_client, world["editor"])
        assert api_client.delete("/api/v1/auth/me/").status_code == 204
        assert Recording.objects.count() == 1
        assert recordings.path_for(Recording.objects.get()).exists()

    def test_other_childrens_files_survive(
        self, api_client, world, django_capture_on_commit_callbacks
    ):
        other = ChildFactory()
        self.make(api_client, other.owner, other, n=1)
        keep = recordings.path_for(Recording.objects.get())
        self.make(api_client, world["owner"], world["child"])
        with django_capture_on_commit_callbacks(execute=True):
            api_client.delete(f"/api/v1/children/{world['child'].id}/")
        assert keep.exists()

    def test_a_rolled_back_delete_keeps_the_file(
        self, api_client, world, django_capture_on_commit_callbacks
    ):
        self.make(api_client, world["owner"], world["child"], n=1)
        rec = Recording.objects.get()
        path = recordings.path_for(rec)  # a deleted instance loses its pk
        with django_capture_on_commit_callbacks(execute=False) as callbacks:
            rec.delete()
        assert path.exists()  # nothing happens until the commit
        for callback in callbacks:
            callback()
        assert not path.exists()


class TestRetention:
    def test_purge_expired_removes_old_recordings_and_their_files(
        self, api_client, world, settings
    ):
        settings.RECORDINGS_RETENTION_DAYS = 180
        auth(api_client, world["owner"])
        old_id = upload(api_client, world["child"]).json()["id"]
        new_id = upload(api_client, world["child"]).json()["id"]
        Recording.objects.filter(pk=old_id).update(created_at=timezone.now() - timedelta(days=181))
        out = io.StringIO()
        call_command("purge_expired", stdout=out)
        assert not Recording.objects.filter(pk=old_id).exists()
        assert Recording.objects.filter(pk=new_id).exists()
        assert recordings.path_for(Recording.objects.get()).exists()
        assert "1 ovoz yozuvi" in out.getvalue()

    def test_zero_disables_retention(self, api_client, world, settings):
        settings.RECORDINGS_RETENTION_DAYS = 0
        auth(api_client, world["owner"])
        rid = upload(api_client, world["child"]).json()["id"]
        Recording.objects.filter(pk=rid).update(created_at=timezone.now() - timedelta(days=9999))
        call_command("purge_expired", stdout=io.StringIO())
        assert Recording.objects.filter(pk=rid).exists()


class TestPrivacy:
    @pytest.fixture
    def captured(self, caplog):
        caplog.set_level(logging.DEBUG)
        django_logger = logging.getLogger("django")
        django_logger.addHandler(caplog.handler)
        yield caplog
        django_logger.removeHandler(caplog.handler)

    def test_logs_never_carry_the_prompt_slug_or_token(self, api_client, world, captured):
        auth(api_client, world["owner"])
        body = upload(api_client, world["child"], exercise_slug="very-secret-slug").json()
        type(api_client)().get(body["file_url"])
        type(api_client)().get(f"/api/v1/recordings/{body['id']}/file/?token=bad")
        text = "\n".join(captured.messages)
        assert "very-secret-slug" not in text
        assert body["file_url"].split("token=")[1] not in text

    def test_tokens_in_a_log_line_are_masked(self):
        from apps.common.privacy import redact

        line = 'GET /api/v1/recordings/x/file/?token=abc:def:ghi&x=1 HTTP/1.1" 200'
        assert redact(line) == 'GET /api/v1/recordings/x/file/?token=***&x=1 HTTP/1.1" 200'

    def test_no_recording_model_in_the_admin(self):
        from django.contrib import admin

        assert Recording not in admin.site._registry

    def test_files_are_private_to_the_filesystem(self, api_client, world):
        auth(api_client, world["owner"])
        upload(api_client, world["child"])
        path = recordings.path_for(Recording.objects.get())
        assert (path.parent.stat().st_mode & 0o077) == 0  # no group/other access
