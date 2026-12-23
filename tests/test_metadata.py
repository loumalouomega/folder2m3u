"""Tests for folder-structure metadata inference and missing-tag filling."""

from __future__ import annotations

import builtins
import sys
from pathlib import Path
from types import SimpleNamespace

from folder2m3u.cli import main as cli_main
from folder2m3u.core import ScanOptions, _read_extinf_metadata, generate_playlists
from folder2m3u.metadata import InferredMetadata, apply_missing_tags, infer_metadata_from_path


class _FakeAudio:
    def __init__(self, initial: dict[str, list[str]] | None = None, *, has_tags: bool = True):
        self._data: dict[str, list[str]] = dict(initial or {})
        self.tags: dict[str, list[str]] | None = self._data if has_tags else None
        self.saved = False
        self.added_tags = False

    def get(self, key: str):
        if self.tags is None:
            return None
        return self.tags.get(key)

    def add_tags(self) -> None:
        self.added_tags = True
        self.tags = self._data

    def __setitem__(self, key: str, value: list[str]) -> None:
        assert self.tags is not None
        self.tags[key] = value

    def save(self) -> None:
        self.saved = True


def _install_fake_mutagen(monkeypatch, factory):
    monkeypatch.setitem(sys.modules, "mutagen", SimpleNamespace(File=factory))


def test_infer_metadata_three_levels_genre_artist_album(tmp_path: Path) -> None:
    track = (
        tmp_path / "Rock" / "The Beatles" / "Abbey Road [1969] (FLAC)" / "01 - Come Together.flac"
    )
    meta = infer_metadata_from_path(track, tmp_path)

    assert meta.genre == "Rock"
    assert meta.artist == "The Beatles"
    assert meta.album == "Abbey Road"
    assert meta.date == "1969"
    assert meta.tracknumber == "1"
    assert meta.title == "Come Together"
    assert meta.discnumber is None


def test_infer_metadata_deeper_than_three_levels_uses_closest_parents(tmp_path: Path) -> None:
    track = (
        tmp_path / "Library" / "Jazz" / "Miles Davis" / "Kind of Blue (1959)" / "01. So What.mp3"
    )
    meta = infer_metadata_from_path(track, tmp_path)

    assert meta.genre == "Jazz"
    assert meta.artist == "Miles Davis"
    assert meta.album == "Kind of Blue"
    assert meta.date == "1959"
    assert meta.tracknumber == "1"
    assert meta.title == "So What"


def test_infer_metadata_two_levels_artist_album(tmp_path: Path) -> None:
    track = tmp_path / "Pink Floyd" / "Animals" / "02 Dogs.mp3"
    meta = infer_metadata_from_path(track, tmp_path)

    assert meta.genre is None
    assert meta.artist == "Pink Floyd"
    assert meta.album == "Animals"
    assert meta.tracknumber == "2"
    assert meta.title == "Dogs"


def test_infer_metadata_one_level_artist_dash_album_and_plain_album(tmp_path: Path) -> None:
    split_track = tmp_path / "Daft Punk - Discovery (2001)" / "03 Digital Love.mp3"
    split_meta = infer_metadata_from_path(split_track, tmp_path)
    assert split_meta.genre is None
    assert split_meta.artist == "Daft Punk"
    assert split_meta.album == "Discovery"
    assert split_meta.date == "2001"
    assert split_meta.tracknumber == "3"
    assert split_meta.title == "Digital Love"

    plain_track = tmp_path / "Greatest Hits" / "Song.mp3"
    plain_meta = infer_metadata_from_path(plain_track, tmp_path)
    assert plain_meta.genre is None
    assert plain_meta.artist is None
    assert plain_meta.album == "Greatest Hits"
    assert plain_meta.tracknumber is None
    assert plain_meta.title == "Song"


def test_infer_metadata_zero_levels_does_not_leak_parent_dirs(tmp_path: Path) -> None:
    track = tmp_path / "04 - Loose Track.mp3"
    meta = infer_metadata_from_path(track, tmp_path)

    assert meta.genre is None
    assert meta.artist is None
    assert meta.album is None
    assert meta.tracknumber == "4"
    assert meta.title == "Loose Track"


def test_infer_metadata_multidisc_subfolder(tmp_path: Path) -> None:
    track = (
        tmp_path
        / "Electronic"
        / "Boards of Canada"
        / "Geogaddi"
        / "Disc 2"
        / "01 Music Is Math.flac"
    )
    meta = infer_metadata_from_path(track, tmp_path)

    assert meta.genre == "Electronic"
    assert meta.artist == "Boards of Canada"
    assert meta.album == "Geogaddi"
    assert meta.discnumber == "2"
    assert meta.tracknumber == "1"
    assert meta.title == "Music Is Math"


def test_apply_missing_tags_preserves_existing_and_saves_only_missing(
    tmp_path: Path, monkeypatch
) -> None:
    track = tmp_path / "01 Track.mp3"
    track.write_bytes(b"fake")
    fake = _FakeAudio({"artist": ["Existing Artist"], "album": ["  "]})
    _install_fake_mutagen(monkeypatch, lambda _path, easy=True: fake)

    inferred = InferredMetadata(
        artist="Folder Artist",
        album="Folder Album",
        genre="Rock",
        title="Track",
    )
    res = apply_missing_tags(track, inferred)

    assert res.status == "updated"
    assert set(res.written_fields) == {"album", "genre", "title"}
    assert fake._data["artist"] == ["Existing Artist"]
    assert fake._data["album"] == ["Folder Album"]
    assert fake._data["genre"] == ["Rock"]
    assert fake.saved is True


def test_apply_missing_tags_overwrite_replaces_existing(tmp_path: Path, monkeypatch) -> None:
    track = tmp_path / "01 Track.mp3"
    track.write_bytes(b"fake")
    fake = _FakeAudio({"artist": ["Old Artist"]})
    _install_fake_mutagen(monkeypatch, lambda _path, easy=True: fake)

    inferred = InferredMetadata(artist="New Artist", album="New Album")
    res = apply_missing_tags(track, inferred, overwrite=True)

    assert res.status == "updated"
    assert set(res.written_fields) == {"artist", "album"}
    assert fake._data["artist"] == ["New Artist"]
    assert fake.saved is True


def test_apply_missing_tags_dry_run_does_not_save(tmp_path: Path, monkeypatch) -> None:
    track = tmp_path / "01 Track.mp3"
    track.write_bytes(b"fake")
    fake = _FakeAudio()
    _install_fake_mutagen(monkeypatch, lambda _path, easy=True: fake)

    res = apply_missing_tags(track, InferredMetadata(album="Test Album"), dry_run=True)

    assert res.status == "dry_run"
    assert res.written_fields == ["album"]
    assert fake.saved is False


def test_apply_missing_tags_adds_header_for_untagged_file(tmp_path: Path, monkeypatch) -> None:
    track = tmp_path / "01 Track.mp3"
    track.write_bytes(b"fake")
    fake = _FakeAudio(has_tags=False)
    _install_fake_mutagen(monkeypatch, lambda _path, easy=True: fake)

    res = apply_missing_tags(track, InferredMetadata(artist="Artist", album="Album"))

    assert res.status == "updated"
    assert fake.added_tags is True
    assert fake.saved is True
    assert fake._data["artist"] == ["Artist"]
    assert fake._data["album"] == ["Album"]


def test_apply_missing_tags_skips_when_all_present(tmp_path: Path, monkeypatch) -> None:
    track = tmp_path / "01 Track.mp3"
    track.write_bytes(b"fake")
    fake = _FakeAudio({"artist": ["Artist"], "album": ["Album"]})
    _install_fake_mutagen(monkeypatch, lambda _path, easy=True: fake)

    res = apply_missing_tags(track, InferredMetadata(artist="Other", album="Other"))

    assert res.status == "skipped"
    assert res.written_fields == []
    assert fake.saved is False


def test_apply_missing_tags_reports_unavailable_without_mutagen(
    tmp_path: Path, monkeypatch
) -> None:
    track = tmp_path / "01 Track.mp3"
    track.write_bytes(b"fake")
    monkeypatch.delitem(sys.modules, "mutagen", raising=False)
    real_import = builtins.__import__

    def _block_mutagen(name, *args, **kwargs):
        if name == "mutagen":
            raise ImportError("No module named 'mutagen'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_mutagen)

    res = apply_missing_tags(track, InferredMetadata(album="Album"))

    assert res.status == "unavailable"
    assert res.error is not None and "mutagen" in res.error


def test_extinf_falls_back_to_inferred_artist_and_title(tmp_path: Path, monkeypatch) -> None:
    track = tmp_path / "Rock" / "Nirvana" / "Nevermind" / "01 - Smells Like Teen Spirit.mp3"
    track.parent.mkdir(parents=True)
    track.write_bytes(b"fake")
    monkeypatch.delitem(sys.modules, "mutagen", raising=False)
    real_import = builtins.__import__

    def _block_mutagen(name, *args, **kwargs):
        if name == "mutagen":
            raise ImportError("No module named 'mutagen'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _block_mutagen)

    duration, display = _read_extinf_metadata(track, root_dir=tmp_path)
    assert duration == -1
    assert display == "Nirvana - Smells Like Teen Spirit"


def test_generate_playlists_with_fill_tags_and_cli(tmp_path: Path, monkeypatch, capsys) -> None:
    album_dir = tmp_path / "Jazz" / "John Coltrane" / "A Love Supreme"
    album_dir.mkdir(parents=True)
    track = album_dir / "01 - Acknowledgement.mp3"
    track.write_bytes(b"fake")

    fake = _FakeAudio()
    _install_fake_mutagen(monkeypatch, lambda _path, easy=True: fake)

    options = ScanOptions(root_dir=tmp_path, extended=True, fill_tags=True, dry_run=True)
    result = generate_playlists(options)

    assert result.tags_dry_run_count == 1
    assert fake.saved is False
    assert "#EXTINF:-1,John Coltrane - Acknowledgement" in result.entries[0].content

    exit_code = cli_main([str(tmp_path), "--fill-tags", "--dry-run"])
    captured = capsys.readouterr()
    assert exit_code == 0
    assert "Tags: 1 would update" in captured.out
