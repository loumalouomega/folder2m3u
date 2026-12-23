"""Unit tests for folder2m3u.core."""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from folder2m3u.core import (
    ScanOptions,
    format_playlist_name,
    generate_playlists,
    natural_sort_key,
    sanitize_filename,
)


def _touch(path: Path, content: bytes = b"") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return path


def test_format_playlist_name_nested_folders(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    album = root / "The Beatles" / "Let it be"
    assert format_playlist_name(album, root) == "The Beatles - Let it be.m3u"
    assert (
        format_playlist_name(album, root, delimiter=" -- ", playlist_format="m3u8")
        == "The Beatles -- Let it be.m3u8"
    )


def test_format_playlist_name_root_folder(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    assert format_playlist_name(root, root) == "Music.m3u"


def test_sanitize_filename_removes_illegal_chars() -> None:
    assert sanitize_filename("AC/DC: Back? *Live*") == "AC_DC_ Back_ _Live_"


def test_natural_sort_key_orders_numbers_numerically() -> None:
    names = ["Track 10.mp3", "Track 2.mp3", "Track 1.mp3"]
    assert sorted(names, key=natural_sort_key) == [
        "Track 1.mp3",
        "Track 2.mp3",
        "Track 10.mp3",
    ]


def test_generate_playlists_basic_recursive(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    _touch(root / "The Beatles" / "Let it be" / "02 - Dig a Pony.mp3")
    _touch(root / "The Beatles" / "Let it be" / "10 - Across the Universe.flac")
    _touch(root / "The Beatles" / "Let it be" / "1 - Two of Us.mp3")
    _touch(root / "The Beatles" / "Let it be" / "cover.jpg")
    _touch(root / "Empty Folder" / "notes.txt")
    _touch(root / "._hidden_track.mp3")

    options = ScanOptions(root_dir=root)
    result = generate_playlists(options)

    assert result.created_count == 1
    assert result.error_count == 0
    assert result.total_tracks == 3

    playlist = root / "The Beatles - Let it be.m3u"
    assert playlist.exists()
    lines = playlist.read_text(encoding="utf-8").splitlines()
    assert lines == [
        "The Beatles/Let it be/1 - Two of Us.mp3",
        "The Beatles/Let it be/02 - Dig a Pony.mp3",
        "The Beatles/Let it be/10 - Across the Universe.flac",
    ]


def test_generate_playlists_custom_output_and_windows_crlf(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    out = tmp_path / "Playlists"
    _touch(root / "Artist" / "Album" / "song.mp3")

    options = ScanOptions(
        root_dir=root,
        output_dir=out,
        path_separator="windows",
        line_ending="crlf",
    )
    result = generate_playlists(options)
    assert result.created_count == 1

    playlist = out / "Artist - Album.m3u"
    raw = playlist.read_bytes()
    assert raw == b"..\\Music\\Artist\\Album\\song.mp3\r\n"


def test_generate_playlists_absolute_and_extended(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    track = _touch(root / "Jazz" / "Blue Note" / "Take Five.flac")

    options = ScanOptions(root_dir=root, relative_paths=False, extended=True)
    result = generate_playlists(options)
    assert result.created_count == 1

    lines = (root / "Jazz - Blue Note.m3u").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "#EXTM3U"
    assert lines[1].startswith("#EXTINF:")
    assert lines[1].endswith(",Take Five")
    assert lines[2] == track.resolve().as_posix()


def test_generate_playlists_dry_run_does_not_write(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    _touch(root / "Rock" / "Album" / "track.mp3")

    result = generate_playlists(ScanOptions(root_dir=root, dry_run=True))
    assert result.dry_run_count == 1
    assert result.created_count == 0
    assert not (root / "Rock - Album.m3u").exists()
    assert "Rock/Album/track.mp3" in result.entries[0].content


def test_generate_playlists_skip_existing_and_update(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    _touch(root / "Pop" / "Hit" / "track.mp3")

    first = generate_playlists(ScanOptions(root_dir=root))
    assert first.created_count == 1

    skipped = generate_playlists(ScanOptions(root_dir=root, overwrite=False))
    assert skipped.skipped_count == 1

    updated = generate_playlists(ScanOptions(root_dir=root, overwrite=True))
    assert updated.updated_count == 1


def test_generate_playlists_include_subfolders(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    _touch(root / "Artist" / "Disc 1" / "01.mp3")
    _touch(root / "Artist" / "Disc 2" / "02.mp3")

    result = generate_playlists(ScanOptions(root_dir=root, include_subfolders=True))
    names = sorted(e.playlist_path.name for e in result.entries)
    assert names == ["Artist - Disc 1.m3u", "Artist - Disc 2.m3u", "Artist.m3u", "Music.m3u"]


def test_generate_playlists_cancellation(tmp_path: Path) -> None:
    root = tmp_path / "Music"
    _touch(root / "A" / "1.mp3")
    _touch(root / "B" / "2.mp3")

    cancel = threading.Event()
    cancel.set()

    result = generate_playlists(ScanOptions(root_dir=root), cancel_event=cancel)
    assert result.cancelled is True
    assert result.created_count == 0


def test_generate_playlists_invalid_root(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"
    with pytest.raises(FileNotFoundError):
        generate_playlists(ScanOptions(root_dir=missing))

    file_path = _touch(tmp_path / "file.mp3")
    with pytest.raises(NotADirectoryError):
        generate_playlists(ScanOptions(root_dir=file_path))
