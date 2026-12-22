"""What both download clients share: the types and the helpers around categories and ids."""

import pytest
from pydantic import ValidationError

from filmarr.integrations.download_clients.base import (
    ClientOverview,
    ConnectionState,
    Download,
    DownloadProtocol,
    DownloadState,
    InvalidDownloadIdError,
    category_names,
    download_key,
    required_categories,
    without_link_secrets,
)


def download(**values: object) -> Download:
    defaults: dict[str, object] = {
        "download_id": "ABC",
        "protocol": DownloadProtocol.TORRENT,
        "name": "A.Download",
        "state": DownloadState.DOWNLOADING,
        "client_state": "downloading",
        "progress": 0.5,
    }
    return Download.model_validate({**defaults, **values})


def test_ids_are_compared_without_regard_to_case() -> None:
    from_radarr = "0A1B2C3D4E5F60718293A4B5C6D7E8F901234567"
    from_qbittorrent = " 0a1b2c3d4e5f60718293a4b5c6d7e8f901234567 "

    assert download_key(from_radarr) == download_key(from_qbittorrent)
    assert download_key("SABnzbd_nzo_p86tgx") == "sabnzbd_nzo_p86tgx"


def test_what_a_download_is_without_details() -> None:
    plain = download()

    assert plain.model_dump() == {
        "download_id": "ABC",
        "protocol": DownloadProtocol.TORRENT,
        "name": "A.Download",
        "category": "",
        "state": DownloadState.DOWNLOADING,
        "client_state": "downloading",
        "stage": None,
        "progress": 0.5,
        "size_bytes": None,
        "remaining_bytes": None,
        "download_speed": None,
        "eta": None,
        "added_at": None,
        "completed_at": None,
        "error": None,
        "torrent": None,
        "usenet": None,
    }
    assert ClientOverview().model_dump() == {
        "download_speed": 0,
        "upload_speed": None,
        "paused": False,
        "pause_ends_in": None,
        "free_space_bytes": None,
        "total_space_bytes": None,
        "connection": ConnectionState.UNKNOWN,
    }


def test_what_adapters_hand_over_cannot_be_changed() -> None:
    plain = download()

    with pytest.raises(ValidationError):
        plain.state = DownloadState.ERROR  # type: ignore[misc]
    with pytest.raises(ValidationError):
        ClientOverview().paused = True  # type: ignore[misc]


@pytest.mark.parametrize("progress", [-0.1, 1.1])
def test_progress_is_a_share_of_one(progress: float) -> None:
    with pytest.raises(ValidationError):
        download(progress=progress)


def test_states_are_words_everybody_can_store() -> None:
    assert [state.value for state in DownloadState] == [
        "queued",
        "downloading",
        "stalled",
        "paused",
        "processing",
        "seeding",
        "completed",
        "error",
    ]
    assert issubclass(InvalidDownloadIdError, ValueError)


def test_categories_of_a_reading_call() -> None:
    assert category_names(None) is None
    assert category_names([]) == frozenset()
    assert category_names(["movies", " tv ", "movies"]) == frozenset({"movies", "tv"})
    assert category_names({"movies"}) == frozenset({"movies"})
    assert category_names("movies") == frozenset({"movies"}), "one name, not six letters"
    assert category_names([""]) == frozenset({""}), "the downloads without a category"


def test_categories_of_a_changing_call() -> None:
    assert required_categories(["movies", "", " tv "]) == {"movies", "tv"}
    assert required_categories("movies") == {"movies"}

    for nothing in ([], [""], ["  "], "", None):
        with pytest.raises(ValueError, match="a category is required"):
            required_categories(nothing)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("text", "clean"),
    [
        (
            "Big.Buck.Bunny.2008.1080p.BluRay.x264-DEMO",
            "Big.Buck.Bunny.2008.1080p.BluRay.x264-DEMO",
        ),
        (
            "https://indexer.test/api?t=get&id=1&apikey=secret-key-123",
            "https://indexer.test/[...]",
        ),
        (
            "failed: http://prowlarr.test:9696/1/download?apikey=secret-key-123&link=abc (404)",
            "failed: http://prowlarr.test/[...] (404)",
        ),
        (
            "HTTPS://user:secret-password@indexer.test/get/4711.nzb",
            "https://indexer.test/[...]",
        ),
        (
            "Aborted, cannot be completed - https://sabnzbd.org/not-complete",
            "Aborted, cannot be completed - https://sabnzbd.org/not-complete",
        ),
        (
            "two links https://a.test/x?key=1 and https://b.test/y?key=2",
            "two links https://a.test/[...] and https://b.test/[...]",
        ),
        (
            "magnet:?xt=urn:btih:abc&tr=https://tracker.test/announce?passkey=secret-key-123",
            "magnet:?xt=urn:btih:abc&tr=https://tracker.test/[...]",
        ),
        ("https://[not-an-address/x?key=secret-key-123", "[link]"),
        ("", ""),
    ],
)
def test_links_lose_what_can_carry_credentials(text: str, clean: str) -> None:
    assert without_link_secrets(text) == clean
    assert "secret" not in without_link_secrets(text)
