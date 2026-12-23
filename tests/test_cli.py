"""End-to-end tests for the folder2m3u CLI."""

from __future__ import annotations

from pathlib import Path

from folder2m3u.cli import main


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def test_cli_creates_playlists(tmp_path: Path, capsys) -> None:
    root = tmp_path / "Music"
    _touch(root / "The Beatles" / "Let it be" / "01 - Two of Us.mp3")
    _touch(root / "The Beatles" / "Let it be" / "02 - Dig a Pony.flac")

    exit_code = main([str(root), "--verbose"])
    assert exit_code == 0

    playlist = root / "The Beatles - Let it be.m3u"
    assert playlist.exists()
    out = capsys.readouterr().out
    assert "1 created" in out
    assert "2 track(s)" in out


def test_cli_dry_run_and_custom_format(tmp_path: Path, capsys) -> None:
    root = tmp_path / "Music"
    _touch(root / "Daft Punk" / "Discovery" / "01 - One More Time.mp3")

    exit_code = main([str(root), "--dry-run", "--format", "m3u8"])
    assert exit_code == 0
    assert not (root / "Daft Punk - Discovery.m3u8").exists()
    assert "[Dry run]" in capsys.readouterr().out


def test_cli_missing_directory_returns_error(tmp_path: Path, capsys) -> None:
    exit_code = main([str(tmp_path / "missing")])
    assert exit_code == 1
    assert "Error:" in capsys.readouterr().err
