"""Headless offscreen smoke tests for the PySide6 GUI."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

PySide6 = pytest.importorskip("PySide6")

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from folder2m3u.core import ScanOptions, generate_playlists  # noqa: E402
from folder2m3u.gui import MainWindow  # noqa: E402


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    if app is None:
        app = QApplication([])
    return app  # type: ignore[return-value]


def test_gui_window_initializes_and_previews_result(qapp: QApplication, tmp_path: Path) -> None:
    root = tmp_path / "Music"
    album = root / "The Beatles" / "Let it be"
    album.mkdir(parents=True)
    (album / "01 - Two of Us.mp3").write_bytes(b"")

    window = MainWindow()
    result = generate_playlists(ScanOptions(root_dir=root, dry_run=True))
    window._on_finished(result)

    assert window.playlist_list.count() == 1
    assert "The Beatles - Let it be.m3u" in window.playlist_list.item(0).text()
    assert "The Beatles/Let it be/01 - Two of Us.mp3" in window.preview_edit.toPlainText()
    window.close()
