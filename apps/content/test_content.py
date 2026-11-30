"""Content: public reads (B3), filters, and the import command."""

import io
import json

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from rest_framework.test import APIClient

from apps.common.factories import ParentFactory, auth
from apps.content.models import ContentPack, Exercise

pytestmark = pytest.mark.django_db

PACK_URL = "/api/v1/content/packs/current/"
LIST_URL = "/api/v1/content/exercises/"


def doc(slug, **extra):
    return {
        "slug": slug,
        "module_code": "greetings",
        "level": 1,
        "diagnoses": ["apraxia"],
        "age_months": {"min": 36, "max": 60},
        **extra,
    }


@pytest.fixture
def pack():
    return ContentPack.objects.create(version="1.0.0", channel="stable", is_current=True)


class TestPublicReads:
    """B3 — no credentials needed."""

    def test_current_pack_without_auth(self, api_client, pack):
        resp = api_client.get(PACK_URL)
        assert resp.status_code == 200
        assert set(resp.json()) == {
            "id", "version", "channel", "checksum", "published_at", "is_current",
            "media_url", "download_url", "size_bytes",
            "audio_url_uz", "audio_url_ru", "audio_url_en",
            "audio_size_bytes_uz", "audio_size_bytes_ru", "audio_size_bytes_en",
            "audio_checksum_uz", "audio_checksum_ru", "audio_checksum_en",
        }  # fmt: skip
        assert resp.json()["id"] == str(pack.id)

    def test_exercises_without_auth(self, api_client, pack):
        Exercise.objects.create(pack=pack, slug="a", document=doc("a"))
        resp = api_client.get(LIST_URL)
        assert resp.status_code == 200
        row = resp.json()["results"][0]
        assert set(row) == {
            "id", "pack", "slug", "document", "module_code", "level",
            "diagnoses", "age_min_months", "age_max_months", "updated_at",
        }  # fmt: skip

    @pytest.mark.parametrize("url", [PACK_URL, LIST_URL])
    @pytest.mark.parametrize(
        "header", ["Bearer garbage", "Bearer", "Basic abc", "Token x"], ids=str
    )
    def test_a_bad_or_expired_token_does_not_break_a_public_read(self, pack, url, header):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=header)
        assert client.get(url).status_code == 200

    def test_also_works_signed_in(self, api_client, pack):
        auth(api_client, ParentFactory())
        assert api_client.get(PACK_URL).status_code == 200
        assert api_client.get(LIST_URL).status_code == 200

    @pytest.mark.parametrize("url", [PACK_URL, LIST_URL])
    def test_read_only(self, api_client, url):
        auth(api_client, ParentFactory())
        for method in ("post", "put", "patch", "delete"):
            assert getattr(api_client, method)(url).status_code == 405

    def test_public_endpoints_are_still_rate_limited(self, api_client, pack):
        statuses = [api_client.get(PACK_URL).status_code for _ in range(61)]  # anon: 60/min
        assert statuses[:60] == [200] * 60
        assert statuses[60] == 429


class TestCurrentPack:
    def test_only_the_current_pack_of_the_channel(self, api_client):
        ContentPack.objects.create(version="1", channel="stable", is_current=False)
        current = ContentPack.objects.create(version="2", channel="stable", is_current=True)
        beta = ContentPack.objects.create(version="3", channel="beta", is_current=True)
        assert api_client.get(PACK_URL).json()["id"] == str(current.id)
        assert api_client.get(PACK_URL, {"channel": "beta"}).json()["id"] == str(beta.id)

    def test_promoting_a_pack_demotes_the_previous_one(self):
        first = ContentPack.objects.create(version="1", is_current=True)
        ContentPack.objects.create(version="2", is_current=True)
        first.refresh_from_db()
        assert first.is_current is False

    def test_404_message_when_there_is_none(self, api_client):
        resp = api_client.get(PACK_URL)
        assert resp.status_code == 404
        assert resp.json() == {"detail": "Joriy kontent paketi topilmadi."}

    def test_unknown_channel_is_404(self, api_client, pack):
        assert api_client.get(PACK_URL, {"channel": "nightly"}).status_code == 404


class TestExerciseList:
    def test_filter_by_pack(self, api_client, pack):
        other = ContentPack.objects.create(version="9", channel="beta")
        Exercise.objects.create(pack=pack, slug="in-pack", document=doc("in-pack"))
        Exercise.objects.create(pack=other, slug="elsewhere", document=doc("elsewhere"))
        slugs = [
            r["slug"] for r in api_client.get(LIST_URL, {"pack": str(pack.id)}).json()["results"]
        ]
        assert slugs == ["in-pack"]
        assert api_client.get(LIST_URL).json()["count"] == 2

    def test_since_returns_only_strictly_newer(self, api_client, pack):
        old = Exercise.objects.create(pack=pack, slug="old", document=doc("old"))
        new = Exercise.objects.create(pack=pack, slug="new", document=doc("new"))
        Exercise.objects.filter(pk=old.pk).update(updated_at="2026-01-01T00:00:00Z")
        Exercise.objects.filter(pk=new.pk).update(updated_at="2026-06-01T00:00:00Z")
        got = lambda since: [  # noqa: E731
            r["slug"] for r in api_client.get(LIST_URL, {"since": since}).json()["results"]
        ]
        assert got("2026-03-01T00:00:00Z") == ["new"]
        assert got("2026-01-01T00:00:00Z") == ["new"]  # strictly after
        assert got("2026-06-01T00:00:00Z") == []
        assert sorted(got("2025-01-01T00:00:00Z")) == ["new", "old"]

    def test_naive_since_is_utc(self, api_client, pack):
        ex = Exercise.objects.create(pack=pack, slug="x", document=doc("x"))
        Exercise.objects.filter(pk=ex.pk).update(updated_at="2026-06-01T00:00:00Z")
        assert api_client.get(LIST_URL, {"since": "2026-05-31T23:59:59"}).json()["count"] == 1
        assert api_client.get(LIST_URL, {"since": "2026-06-01T00:00:01"}).json()["count"] == 0

    @pytest.mark.parametrize(
        ("param", "value"),
        [("pack", "not-a-uuid"), ("since", "yesterday"), ("since", "2026-13-45")],
    )
    def test_bad_filters_are_400_not_500(self, api_client, param, value):
        resp = api_client.get(LIST_URL, {param: value})
        assert resp.status_code == 400
        assert param in resp.json()

    def test_pagination_20_per_page(self, api_client, pack):
        for i in range(21):
            Exercise.objects.create(pack=pack, slug=f"e{i:02d}", document=doc(f"e{i:02d}"))
        body = api_client.get(LIST_URL).json()
        assert body["count"] == 21 and len(body["results"]) == 20
        assert len(api_client.get(LIST_URL, {"page": 2}).json()["results"]) == 1

    def test_derived_columns_follow_the_document(self, pack):
        ex = Exercise.objects.create(pack=pack, slug="d", document=doc("d", level=3))
        assert (ex.module_code, ex.level, ex.diagnoses) == ("greetings", 3, ["apraxia"])
        assert (ex.age_min_months, ex.age_max_months) == (36, 60)
        ex.document = doc("d", level=2, diagnoses=["dyslalia"], age_months={"min": 12, "max": 24})
        ex.save()
        ex.refresh_from_db()
        assert (ex.level, ex.diagnoses, ex.age_min_months) == (2, ["dyslalia"], 12)

    def test_content_change_is_not_a_schema_change(self, pack):
        ex = Exercise.objects.create(pack=pack, slug="c", document=doc("c"))
        before = ex.id
        ex.document = {**ex.document, "brand_new_field": {"nested": [1, 2]}}
        ex.save()
        ex.refresh_from_db()
        assert ex.id == before and ex.document["brand_new_field"] == {"nested": [1, 2]}

    def test_no_n_plus_one(self, api_client, pack, django_assert_max_num_queries):
        for i in range(10):
            Exercise.objects.create(pack=pack, slug=f"q{i}", document=doc(f"q{i}"))
        with django_assert_max_num_queries(4):
            api_client.get(LIST_URL)


def _write(tmp_path, data, name="pack.json"):
    path = tmp_path / name
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return str(path)


def _import(path, *args):
    out = io.StringIO()
    call_command("import_content", path, *args, stdout=out)
    return out.getvalue()


class TestImportContent:
    def test_imports_pack_and_exercises(self, tmp_path):
        path = _write(
            tmp_path, {"version": "1.0.0", "checksum": "abc", "exercises": [doc("a"), doc("b")]}
        )
        out = _import(path, "--set-current")
        assert "2 ta mashq" in out
        pack = ContentPack.objects.get()
        assert (pack.version, pack.channel, pack.checksum, pack.is_current) == (
            "1.0.0", "stable", "abc", True,
        )  # fmt: skip
        assert Exercise.objects.filter(pack=pack).count() == 2

    def test_rerun_is_idempotent_and_updates_content(self, tmp_path):
        _import(_write(tmp_path, {"version": "1", "exercises": [doc("a", title="old")]}))
        _import(_write(tmp_path, {"version": "1", "exercises": [doc("a", title="new")]}))
        assert ContentPack.objects.count() == 1 and Exercise.objects.count() == 1
        assert Exercise.objects.get().document["title"] == "new"

    def test_reimport_without_flag_does_not_demote_the_current_pack(self, tmp_path):
        path = _write(tmp_path, {"version": "1", "exercises": [doc("a")]})
        _import(path, "--set-current")
        _import(path)  # a content fix, no promotion
        assert ContentPack.objects.get().is_current is True

    def test_set_current_demotes_the_previous_pack(self, tmp_path):
        _import(
            _write(tmp_path, {"version": "1", "exercises": [doc("a")]}, "1.json"), "--set-current"
        )
        _import(
            _write(tmp_path, {"version": "2", "exercises": [doc("a")]}, "2.json"), "--set-current"
        )
        assert ContentPack.objects.get(is_current=True).version == "2"
        assert ContentPack.objects.filter(is_current=True).count() == 1

    def test_without_flag_a_new_pack_is_not_current(self, tmp_path):
        _import(_write(tmp_path, {"version": "1", "exercises": [doc("a")]}))
        assert ContentPack.objects.get().is_current is False

    def test_beta_channel_is_independent(self, tmp_path):
        _import(
            _write(tmp_path, {"version": "1", "exercises": [doc("a")]}, "s.json"), "--set-current"
        )
        _import(
            _write(tmp_path, {"version": "1", "exercises": [doc("b")]}, "b.json"),
            "--channel", "beta", "--set-current",
        )  # fmt: skip
        assert ContentPack.objects.filter(is_current=True).count() == 2

    @pytest.mark.parametrize(
        ("data", "message"),
        [
            ("not json", "JSON noto'g'ri"),
            ([], "JSON obyekt"),
            ({"exercises": [doc("a")]}, "'version'"),
            ({"version": "1"}, "'exercises'"),
            ({"version": "1", "exercises": []}, "'exercises'"),
            ({"version": "1", "exercises": [{"module_code": "x"}]}, "slug"),
            ({"version": "1", "exercises": [doc("a"), doc("a")]}, "takrorlangan"),
            ({"version": "1", "exercises": [doc("a", level=9)]}, "level"),
            ({"version": "1", "exercises": [doc("a", level="2")]}, "level"),
            ({"version": "1", "exercises": [doc("a", diagnoses="apraxia")]}, "diagnoses"),
            (
                {"version": "1", "exercises": [doc("a", age_months={"min": 60, "max": 36})]},
                "age_months",
            ),
        ],
    )
    def test_invalid_files_fail_cleanly_and_write_nothing(self, tmp_path, data, message):
        with pytest.raises(CommandError, match=message):
            _import(_write(tmp_path, data))
        assert ContentPack.objects.count() == 0 and Exercise.objects.count() == 0

    def test_one_bad_exercise_blocks_the_whole_file(self, tmp_path):
        data = {"version": "1", "exercises": [doc("good"), doc("bad", level=0)]}
        with pytest.raises(CommandError, match="bad"):
            _import(_write(tmp_path, data))
        assert Exercise.objects.count() == 0

    def test_missing_file(self, tmp_path):
        with pytest.raises(CommandError, match="o'qib bo'lmadi"):
            _import(str(tmp_path / "nope.json"))

    def test_unknown_channel_rejected_by_argparse(self, tmp_path):
        path = _write(tmp_path, {"version": "1", "exercises": [doc("a")]})
        with pytest.raises(CommandError):
            _import(path, "--channel", "nightly")


class TestAdminForm:
    def test_an_invalid_document_fails_model_validation(self, pack):
        from django.core.exceptions import ValidationError

        ex = Exercise(pack=pack, slug="v", document=doc("v", level=7))
        with pytest.raises(ValidationError):
            ex.full_clean()
