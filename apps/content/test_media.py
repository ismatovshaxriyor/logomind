"""B2: media archive metadata on the current pack, and `publish_media`."""

import hashlib
import io
import zipfile

import pytest
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.content.models import ContentPack

pytestmark = pytest.mark.django_db

PACK_URL = "/api/v1/content/packs/current/"
BASE = "https://api.example.uz/packs"
SHA = "sha256:" + "a" * 64


@pytest.fixture
def pack():
    return ContentPack.objects.create(version="5", channel="stable", is_current=True)


@pytest.fixture
def packs_dir(tmp_path, settings):
    settings.PACKS_DIR = tmp_path
    settings.PACKS_BASE_URL = BASE
    return tmp_path


def make_zip(path, files=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in (files or {"images/dog.svg": b"<svg/>"}).items():
            zf.writestr(name, data)
    return path


def publish(version="5", *args):
    out = io.StringIO()
    call_command("publish_media", version, *args, stdout=out)
    return out.getvalue()


class TestPackResponse:
    def test_no_archives_means_nulls(self, api_client, pack):
        body = api_client.get(PACK_URL).json()
        for key in (
            "media_url",
            "download_url",
            "size_bytes",
            "audio_url_uz",
            "audio_size_bytes_ru",
        ):
            assert body[key] is None
        assert body["checksum"] == ""

    def test_published_archives(self, api_client, pack):
        pack.archives = {
            "media": {"url": f"{BASE}/stable/5/media.zip", "size_bytes": 8412300, "checksum": SHA},
            "audio_uz": {
                "url": f"{BASE}/stable/5/audio-uz.zip",
                "size_bytes": 900,
                "checksum": "sha256:" + "b" * 64,
            },
        }
        pack.full_clean()
        pack.save()
        body = api_client.get(PACK_URL).json()
        assert body["media_url"] == body["download_url"] == f"{BASE}/stable/5/media.zip"
        assert body["size_bytes"] == 8412300 and body["checksum"] == SHA
        assert body["audio_url_uz"].endswith("audio-uz.zip")
        assert body["audio_size_bytes_uz"] == 900
        assert body["audio_checksum_uz"] == "sha256:" + "b" * 64
        assert body["audio_url_ru"] is None and body["audio_url_en"] is None  # not published

    def test_response_is_still_public(self, api_client, pack):
        assert api_client.get(PACK_URL).status_code == 200


class TestArchivesValidation:
    GOOD = {"url": f"{BASE}/x.zip", "size_bytes": 1, "checksum": SHA}

    def check(self, archives, pack):
        pack.archives = archives
        pack.full_clean()

    def test_valid(self, pack):
        self.check({"media": self.GOOD, "audio_en": self.GOOD}, pack)

    @pytest.mark.parametrize(
        "archives",
        [
            [],
            {"video": GOOD},
            {"media": "x"},
            {"media": {**GOOD, "extra": 1}},
            {"media": {"url": GOOD["url"], "size_bytes": 1}},
            {"media": {**GOOD, "url": "http://insecure.example/x.zip"}},
            {"media": {**GOOD, "url": "ftp://x"}},
            {"media": {**GOOD, "size_bytes": -1}},
            {"media": {**GOOD, "size_bytes": True}},
            {"media": {**GOOD, "size_bytes": "9"}},
            {"media": {**GOOD, "checksum": "abc"}},
            {"media": {**GOOD, "checksum": "sha256:" + "A" * 64}},
            {"media": {**GOOD, "checksum": "md5:" + "a" * 32}},
        ],
    )
    def test_invalid(self, pack, archives):
        with pytest.raises(ValidationError):
            self.check(archives, pack)


class TestPublishMedia:
    def test_records_size_hash_and_url(self, packs_dir, pack):
        path = make_zip(packs_dir / "stable" / "5" / "media.zip")
        publish()
        pack.refresh_from_db()
        media = pack.archives["media"]
        assert media["url"] == f"{BASE}/stable/5/media.zip"
        assert media["size_bytes"] == path.stat().st_size
        assert media["checksum"] == "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
        assert pack.checksum == media["checksum"]

    def test_only_present_archives_are_recorded(self, packs_dir, pack):
        make_zip(packs_dir / "stable" / "5" / "media.zip")
        make_zip(packs_dir / "stable" / "5" / "audio-uz.zip", {"audio/vo/uz/it.mp3": b"x"})
        out = publish()
        pack.refresh_from_db()
        assert set(pack.archives) == {"media", "audio_uz"}
        assert "2 ta arxiv" in out

    def test_audio_can_follow_later_without_losing_the_images(self, packs_dir, pack):
        make_zip(packs_dir / "stable" / "5" / "media.zip")
        publish()
        make_zip(packs_dir / "stable" / "5" / "audio-ru.zip", {"audio/vo/ru/it.mp3": b"x"})
        publish()
        pack.refresh_from_db()
        assert set(pack.archives) == {"media", "audio_ru"}

    def test_rerun_after_replacing_a_file_refreshes_size_and_hash(self, packs_dir, pack):
        path = make_zip(packs_dir / "stable" / "5" / "media.zip")
        publish()
        before = ContentPack.objects.get().archives["media"]
        make_zip(path, {"images/dog.svg": b"<svg/>" * 100})
        publish()
        after = ContentPack.objects.get().archives["media"]
        assert (
            after["checksum"] != before["checksum"] and after["size_bytes"] > before["size_bytes"]
        )

    def test_beta_channel_uses_its_own_folder_and_pack(self, packs_dir):
        beta = ContentPack.objects.create(version="5", channel="beta")
        make_zip(packs_dir / "beta" / "5" / "media.zip")
        publish("5", "--channel", "beta")
        beta.refresh_from_db()
        assert beta.archives["media"]["url"] == f"{BASE}/beta/5/media.zip"

    def test_base_url_trailing_slash_is_tolerated(self, packs_dir, pack, settings):
        settings.PACKS_BASE_URL = BASE  # base.py strips it from the env value
        make_zip(packs_dir / "stable" / "5" / "media.zip")
        publish()
        assert "//stable" not in ContentPack.objects.get().archives["media"]["url"].replace(
            "https://", ""
        )

    @pytest.mark.parametrize("version", ["../etc", "5/../../x", "a b", "", "-x", "x" * 40, "v\n1"])
    def test_unsafe_versions_never_touch_the_filesystem(self, packs_dir, version):
        with pytest.raises(CommandError, match="version"):
            publish(version)

    def test_needs_a_base_url(self, packs_dir, pack, settings):
        settings.PACKS_BASE_URL = ""
        make_zip(packs_dir / "stable" / "5" / "media.zip")
        with pytest.raises(CommandError, match="PACKS_BASE_URL"):
            publish()

    def test_unknown_pack(self, packs_dir):
        with pytest.raises(CommandError, match="import_content"):
            publish("99")

    def test_nothing_to_publish(self, packs_dir, pack):
        with pytest.raises(CommandError, match="topilmadi"):
            publish()

    def test_not_a_zip_is_refused(self, packs_dir, pack):
        path = packs_dir / "stable" / "5" / "media.zip"
        path.parent.mkdir(parents=True)
        path.write_bytes(b"this is not a zip")
        with pytest.raises(CommandError, match="zip arxiv emas"):
            publish()
        pack.refresh_from_db()
        assert pack.archives == {}

    @pytest.mark.parametrize("evil", ["../evil.txt", "/etc/passwd", "a/../../b"])
    def test_zip_slip_entries_are_refused(self, packs_dir, pack, evil):
        make_zip(packs_dir / "stable" / "5" / "media.zip", {evil: b"x"})
        with pytest.raises(CommandError, match="xavfli"):
            publish()
        pack.refresh_from_db()
        assert pack.archives == {}

    def test_a_bad_archive_blocks_the_whole_publish(self, packs_dir, pack):
        make_zip(packs_dir / "stable" / "5" / "media.zip")
        (packs_dir / "stable" / "5" / "audio-uz.zip").write_bytes(b"junk")
        with pytest.raises(CommandError):
            publish()
        pack.refresh_from_db()
        assert pack.archives == {}  # not even the good one was recorded
