"""Unit tests for album cover art fetching (all HTTP calls mocked)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from folder2m3u.core import ScanOptions, generate_playlists
from folder2m3u.covers import (
    CoverFetcher,
    clean_name,
    find_existing_cover,
    parse_artist_album,
)


def _touch(path: Path, data: bytes = b"") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_clean_name_strips_noise_tags() -> None:
    assert clean_name("Let It Be (1970) [FLAC]") == "Let It Be"
    assert clean_name("Discovery [320kbps] (Remastered)") == "Discovery"


def test_parse_artist_album_from_folder_structure(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    assert parse_artist_album(root / "The Beatles" / "Let It Be", root) == (
        "The Beatles",
        "Let It Be",
    )
    assert parse_artist_album(root / "Pink Floyd" / "The Wall (1979)" / "Disc 1", root) == (
        "Pink Floyd",
        "The Wall",
    )
    assert parse_artist_album(root / "Daft Punk - Discovery", root) == (
        "Daft Punk",
        "Discovery",
    )
    assert parse_artist_album(root, root) == (None, None)


def test_find_existing_cover_prefers_requested_or_common(tmp_path: Path) -> None:
    folder = tmp_path / "Album"
    folder.mkdir()
    assert find_existing_cover(folder) is None

    front = _touch(folder / "Front.PNG", b"png")
    assert find_existing_cover(folder, "cover.jpg") == front

    preferred = _touch(folder / "cover.jpg", b"jpg")
    assert find_existing_cover(folder, "cover.jpg") == preferred


def test_cover_fetcher_skips_existing_cover(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    album = root / "The Beatles" / "Let It Be"
    _touch(album / "folder.jpg", b"existing")

    fetcher = CoverFetcher(rate_limit_seconds=0)
    with patch("folder2m3u.covers.fetch_musicbrainz_cover") as mb_mock:
        res = fetcher.fetch_for_folder(album, root, overwrite=False)

    assert res.status == "skipped"
    assert res.cover_path == album / "folder.jpg"
    mb_mock.assert_not_called()


def test_cover_fetcher_musicbrainz_primary_success(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    album = root / "The Beatles" / "Let It Be"
    album.mkdir(parents=True)

    fetcher = CoverFetcher(rate_limit_seconds=0)
    with (
        patch("folder2m3u.covers.fetch_musicbrainz_cover", return_value=b"MB_IMG"),
        patch("folder2m3u.covers.fetch_itunes_cover") as itunes_mock,
    ):
        res = fetcher.fetch_for_folder(album, root, cover_filename="cover.jpg")

    assert res.status == "downloaded"
    assert res.source == "musicbrainz"
    assert (album / "cover.jpg").read_bytes() == b"MB_IMG"
    itunes_mock.assert_not_called()


def test_cover_fetcher_falls_back_to_itunes(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    album = root / "Daft Punk" / "Discovery"
    album.mkdir(parents=True)

    fetcher = CoverFetcher(rate_limit_seconds=0)
    with (
        patch("folder2m3u.covers.fetch_musicbrainz_cover", return_value=None),
        patch("folder2m3u.covers.fetch_itunes_cover", return_value=b"ITUNES_IMG"),
    ):
        res = fetcher.fetch_for_folder(album, root, cover_filename="folder.jpg")

    assert res.status == "downloaded"
    assert res.source == "itunes"
    assert (album / "folder.jpg").read_bytes() == b"ITUNES_IMG"


def test_cover_fetcher_dry_run_does_not_hit_network(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    album = root / "Miles Davis" / "Kind of Blue"
    album.mkdir(parents=True)

    fetcher = CoverFetcher(rate_limit_seconds=0)
    with patch("folder2m3u.covers.fetch_musicbrainz_cover") as mb_mock:
        res = fetcher.fetch_for_folder(album, root, dry_run=True)

    assert res.status == "dry_run"
    assert not (album / "cover.jpg").exists()
    mb_mock.assert_not_called()


def test_generate_playlists_integrates_cover_fetching(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    album = root / "The Beatles" / "Abbey Road"
    _touch(album / "01 - Come Together.flac")

    fetcher = CoverFetcher(rate_limit_seconds=0)
    with patch("folder2m3u.covers.fetch_musicbrainz_cover", return_value=b"COVER_BYTES"):
        result = generate_playlists(
            ScanOptions(root_dir=root, fetch_covers=True, cover_filename="cover.jpg"),
            cover_fetcher=fetcher,
        )

    assert result.created_count == 1
    assert result.covers_downloaded_count == 1
    assert (album / "cover.jpg").read_bytes() == b"COVER_BYTES"
