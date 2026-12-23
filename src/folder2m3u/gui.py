"""PySide6 desktop GUI for folder2m3u with live progress and playlist preview."""

from __future__ import annotations

import sys
import threading
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QSettings, Qt, QThread, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QDragEnterEvent, QDropEvent, QFont, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from folder2m3u import __version__
from folder2m3u.core import (
    LineEnding,
    PathSeparator,
    PlaylistEntry,
    PlaylistFormat,
    ScanOptions,
    ScanResult,
    SortMode,
    generate_playlists,
)

STATUS_BADGES: dict[str, str] = {
    "created": "NEW",
    "updated": "UPD",
    "skipped": "SKIP",
    "dry_run": "DRY",
    "error": "ERR",
}


def find_icon_path() -> Path | None:
    """Locate the bundled app icon (SVG preferred, PNG fallback)."""
    meipass = getattr(sys, "_MEIPASS", None)
    search_dirs: list[Path] = []
    if meipass:
        search_dirs.append(Path(meipass) / "assets")
    search_dirs.append(Path(__file__).resolve().parents[2] / "assets")

    for assets_dir in search_dirs:
        for name in ("icon.svg", "icon.png"):
            candidate = assets_dir / name
            if candidate.is_file():
                return candidate
    return None


class ScanWorker(QObject):
    """Background worker executing playlist generation off the UI thread."""

    progress = Signal(int, int, str, str)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, options: ScanOptions) -> None:
        super().__init__()
        self._options = options
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        try:
            result = generate_playlists(
                self._options,
                progress_callback=lambda cur, total, folder, msg: self.progress.emit(
                    cur, total, str(folder), msg
                ),
                cancel_event=self._cancel_event,
            )
            self.finished.emit(result)
        except Exception as exc:
            self.failed.emit(str(exc))


class MainWindow(QMainWindow):
    """Main desktop window for folder2m3u."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(f"folder2m3u v{__version__}")
        self.resize(1020, 700)
        self.setAcceptDrops(True)

        icon_path = find_icon_path()
        if icon_path is not None:
            self.setWindowIcon(QIcon(str(icon_path)))

        self._settings = QSettings("folder2m3u", "folder2m3u")
        self._thread: QThread | None = None
        self._worker: ScanWorker | None = None
        self._entries: list[PlaylistEntry] = []
        self._last_output_dir: Path | None = None

        self._build_ui()
        self._load_settings()

    def _build_ui(self) -> None:
        central = QWidget(self)
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(12, 12, 12, 12)
        root_layout.setSpacing(10)

        # --- Folder selection ---
        folder_group = QGroupBox("Folders (drag and drop a music folder anywhere)")
        folder_grid = QGridLayout(folder_group)

        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("Select the root music folder to scan recursively...")
        self.source_btn = QPushButton("Browse…")
        self.source_btn.clicked.connect(self._browse_source)

        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Optional (defaults to the root music folder)")
        self.output_btn = QPushButton("Browse…")
        self.output_btn.clicked.connect(self._browse_output)

        folder_grid.addWidget(QLabel("Source folder:"), 0, 0)
        folder_grid.addWidget(self.source_edit, 0, 1)
        folder_grid.addWidget(self.source_btn, 0, 2)
        folder_grid.addWidget(QLabel("Output folder:"), 1, 0)
        folder_grid.addWidget(self.output_edit, 1, 1)
        folder_grid.addWidget(self.output_btn, 1, 2)
        root_layout.addWidget(folder_group)

        # --- Options ---
        options_group = QGroupBox("Playlist Options")
        options_layout = QHBoxLayout(options_group)

        left_form = QFormLayout()
        self.delimiter_edit = QLineEdit(" - ")
        self.delimiter_edit.setMaximumWidth(120)
        self.format_combo = QComboBox()
        self.format_combo.addItems(["m3u", "m3u8"])
        self.encoding_combo = QComboBox()
        self.encoding_combo.addItems(["utf-8", "utf-8-sig", "latin-1", "cp1252"])
        left_form.addRow("Name delimiter:", self.delimiter_edit)
        left_form.addRow("Format:", self.format_combo)
        left_form.addRow("Encoding:", self.encoding_combo)

        mid_form = QFormLayout()
        self.sep_combo = QComboBox()
        self.sep_combo.addItem("POSIX (/)", "posix")
        self.sep_combo.addItem("Windows (\\)", "windows")
        self.sep_combo.addItem("OS Native", "auto")
        self.eol_combo = QComboBox()
        self.eol_combo.addItem("LF (Unix/macOS)", "lf")
        self.eol_combo.addItem("CRLF (Windows/Legacy)", "crlf")
        self.sort_combo = QComboBox()
        self.sort_combo.addItem("Natural (Track 2 < 10)", "natural")
        self.sort_combo.addItem("Alphabetical", "alpha")
        self.sort_combo.addItem("None", "none")
        mid_form.addRow("Path separator:", self.sep_combo)
        mid_form.addRow("Line endings:", self.eol_combo)
        mid_form.addRow("Track sorting:", self.sort_combo)

        checks_layout = QGridLayout()
        self.relative_cb = QCheckBox("Relative paths")
        self.relative_cb.setChecked(True)
        self.extended_cb = QCheckBox("Extended M3U (#EXTM3U)")
        self.subfolders_cb = QCheckBox("Include subfolder tracks")
        self.ignore_hidden_cb = QCheckBox("Ignore hidden && ._* files")
        self.ignore_hidden_cb.setChecked(True)
        self.overwrite_cb = QCheckBox("Overwrite existing")
        self.overwrite_cb.setChecked(True)
        self.dry_run_cb = QCheckBox("Dry run (preview only)")
        self.fetch_covers_cb = QCheckBox("Download album covers")
        self.overwrite_covers_cb = QCheckBox("Overwrite covers")
        self.overwrite_covers_cb.setEnabled(False)
        self.cover_name_combo = QComboBox()
        self.cover_name_combo.setEditable(True)
        self.cover_name_combo.addItems(["cover.jpg", "folder.jpg", "front.jpg"])
        self.cover_name_combo.setEnabled(False)
        self.cover_name_combo.setMaximumWidth(110)
        self.fetch_covers_cb.toggled.connect(self.overwrite_covers_cb.setEnabled)
        self.fetch_covers_cb.toggled.connect(self.cover_name_combo.setEnabled)

        cover_name_row = QHBoxLayout()
        cover_name_row.setContentsMargins(0, 0, 0, 0)
        cover_name_row.addWidget(QLabel("Cover file:"))
        cover_name_row.addWidget(self.cover_name_combo)

        checks_layout.addWidget(self.relative_cb, 0, 0)
        checks_layout.addWidget(self.extended_cb, 1, 0)
        checks_layout.addWidget(self.subfolders_cb, 2, 0)
        checks_layout.addWidget(self.ignore_hidden_cb, 0, 1)
        checks_layout.addWidget(self.overwrite_cb, 1, 1)
        checks_layout.addWidget(self.dry_run_cb, 2, 1)
        checks_layout.addWidget(self.fetch_covers_cb, 3, 0)
        checks_layout.addWidget(self.overwrite_covers_cb, 3, 1)
        checks_layout.addLayout(cover_name_row, 4, 0, 1, 2)

        self.fill_tags_cb = QCheckBox("Fill missing audio tags")
        self.overwrite_tags_cb = QCheckBox("Overwrite tags")
        self.overwrite_tags_cb.setEnabled(False)
        self.fill_tags_cb.toggled.connect(self.overwrite_tags_cb.setEnabled)
        checks_layout.addWidget(self.fill_tags_cb, 5, 0)
        checks_layout.addWidget(self.overwrite_tags_cb, 5, 1)

        options_layout.addLayout(left_form)
        options_layout.addSpacing(16)
        options_layout.addLayout(mid_form)
        options_layout.addSpacing(16)
        options_layout.addLayout(checks_layout)
        options_layout.addStretch(1)
        root_layout.addWidget(options_group)

        # --- Action bar + progress ---
        action_layout = QHBoxLayout()
        self.run_btn = QPushButton("Generate Playlists")
        self.run_btn.setDefault(True)
        self.run_btn.clicked.connect(self._start_scan)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self._cancel_scan)

        self.open_output_btn = QPushButton("Open Output Folder")
        self.open_output_btn.setEnabled(False)
        self.open_output_btn.clicked.connect(self._open_output_folder)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)

        action_layout.addWidget(self.run_btn)
        action_layout.addWidget(self.cancel_btn)
        action_layout.addWidget(self.open_output_btn)
        action_layout.addSpacing(8)
        action_layout.addWidget(self.progress_bar, stretch=1)
        root_layout.addLayout(action_layout)

        self.status_label = QLabel("Ready. Select a music folder to begin.")
        root_layout.addWidget(self.status_label)

        # --- Main split view: playlist list + preview ---
        vertical_splitter = QSplitter(Qt.Orientation.Vertical)
        horizontal_splitter = QSplitter(Qt.Orientation.Horizontal)

        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText("Filter playlists…")
        self.filter_edit.textChanged.connect(self._apply_filter)
        self.playlist_list = QListWidget()
        self.playlist_list.currentItemChanged.connect(self._on_playlist_selected)
        left_layout.addWidget(QLabel("Generated / Previewed Playlists"))
        left_layout.addWidget(self.filter_edit)
        left_layout.addWidget(self.playlist_list)

        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        preview_header = QHBoxLayout()
        self.preview_title = QLabel("Playlist Preview")
        self.copy_btn = QPushButton("Copy Content")
        self.copy_btn.setEnabled(False)
        self.copy_btn.clicked.connect(self._copy_preview)
        self.open_file_btn = QPushButton("Open File")
        self.open_file_btn.setEnabled(False)
        self.open_file_btn.clicked.connect(self._open_selected_file)
        preview_header.addWidget(self.preview_title)
        preview_header.addStretch(1)
        preview_header.addWidget(self.copy_btn)
        preview_header.addWidget(self.open_file_btn)

        self.preview_edit = QPlainTextEdit()
        self.preview_edit.setReadOnly(True)
        self.preview_edit.setPlaceholderText(
            "Select a playlist on the left to preview its M3U content."
        )
        mono = QFont("Monospace")
        mono.setStyleHint(QFont.StyleHint.TypeWriter)
        self.preview_edit.setFont(mono)

        right_layout.addLayout(preview_header)
        right_layout.addWidget(self.preview_edit)

        horizontal_splitter.addWidget(left_panel)
        horizontal_splitter.addWidget(right_panel)
        horizontal_splitter.setStretchFactor(0, 2)
        horizontal_splitter.setStretchFactor(1, 3)

        # --- Log drawer ---
        log_panel = QWidget()
        log_layout = QVBoxLayout(log_panel)
        log_layout.setContentsMargins(0, 0, 0, 0)
        log_layout.addWidget(QLabel("Activity Log"))
        self.log_edit = QPlainTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setFont(mono)
        self.log_edit.setMaximumBlockCount(2000)
        log_layout.addWidget(self.log_edit)

        vertical_splitter.addWidget(horizontal_splitter)
        vertical_splitter.addWidget(log_panel)
        vertical_splitter.setStretchFactor(0, 4)
        vertical_splitter.setStretchFactor(1, 1)
        root_layout.addWidget(vertical_splitter, stretch=1)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                if url.isLocalFile() and Path(url.toLocalFile()).is_dir():
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        for url in event.mimeData().urls():
            if url.isLocalFile():
                path = Path(url.toLocalFile())
                if path.is_dir():
                    self.source_edit.setText(str(path))
                    self.status_label.setText(f"Selected folder: {path}")
                    event.acceptProposedAction()
                    return

    def _browse_source(self) -> None:
        start_dir = self.source_edit.text().strip() or str(Path.home())
        chosen = QFileDialog.getExistingDirectory(self, "Select Music Folder", start_dir)
        if chosen:
            self.source_edit.setText(chosen)

    def _browse_output(self) -> None:
        start_dir = (
            self.output_edit.text().strip() or self.source_edit.text().strip() or str(Path.home())
        )
        chosen = QFileDialog.getExistingDirectory(self, "Select Output Folder", start_dir)
        if chosen:
            self.output_edit.setText(chosen)

    def _build_options(self) -> ScanOptions | None:
        source_text = self.source_edit.text().strip()
        if not source_text:
            QMessageBox.warning(self, "Missing Folder", "Please select a source music folder.")
            return None

        source_path = Path(source_text).expanduser()
        if not source_path.is_dir():
            QMessageBox.warning(
                self,
                "Invalid Folder",
                f"The selected source path is not a directory:\n{source_path}",
            )
            return None

        output_text = self.output_edit.text().strip()
        output_path = Path(output_text).expanduser() if output_text else None

        sep_value: PathSeparator = self.sep_combo.currentData()
        eol_value: LineEnding = self.eol_combo.currentData()
        fmt_value: PlaylistFormat = self.format_combo.currentText()  # type: ignore[assignment]
        sort_value: SortMode = self.sort_combo.currentData()

        return ScanOptions(
            root_dir=source_path,
            output_dir=output_path,
            delimiter=self.delimiter_edit.text(),
            relative_paths=self.relative_cb.isChecked(),
            path_separator=sep_value,
            line_ending=eol_value,
            playlist_format=fmt_value,
            encoding=self.encoding_combo.currentText(),
            sort_mode=sort_value,
            extended=self.extended_cb.isChecked(),
            include_subfolders=self.subfolders_cb.isChecked(),
            ignore_hidden=self.ignore_hidden_cb.isChecked(),
            overwrite=self.overwrite_cb.isChecked(),
            dry_run=self.dry_run_cb.isChecked(),
            fill_tags=self.fill_tags_cb.isChecked(),
            overwrite_tags=self.overwrite_tags_cb.isChecked(),
        )

    def _append_log(self, message: str) -> None:
        stamp = datetime.now().strftime("%H:%M:%S")
        self.log_edit.appendPlainText(f"[{stamp}] {message}")

    def _set_running(self, running: bool) -> None:
        self.run_btn.setEnabled(not running)
        self.cancel_btn.setEnabled(running)
        self.source_btn.setEnabled(not running)
        self.output_btn.setEnabled(not running)

    def _start_scan(self) -> None:
        options = self._build_options()
        if options is None:
            return

        self._save_settings()
        self._entries.clear()
        self.playlist_list.clear()
        self.preview_edit.clear()
        self.preview_title.setText("Playlist Preview")
        self.copy_btn.setEnabled(False)
        self.open_file_btn.setEnabled(False)
        self.progress_bar.setValue(0)
        self.status_label.setText("Scanning folders…")
        self._last_output_dir = options.effective_output_dir
        self._append_log(f"Starting scan in {options.root_dir}")

        self._set_running(True)

        self._thread = QThread(self)
        self._worker = ScanWorker(options)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_finished)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._thread.quit)
        self._worker.failed.connect(self._thread.quit)
        self._thread.finished.connect(self._cleanup_thread)
        self._thread.start()

    def _cancel_scan(self) -> None:
        if self._worker is not None:
            self._worker.cancel()
            self.cancel_btn.setEnabled(False)
            self.status_label.setText("Cancelling…")

    def _on_progress(self, current: int, total: int, _folder: str, message: str) -> None:
        if total > 0:
            self.progress_bar.setValue(int((current / total) * 100))
        self.status_label.setText(message)
        self._append_log(message)

    def _on_finished(self, result: ScanResult) -> None:
        self._set_running(False)
        self._entries = result.entries
        self._last_output_dir = result.output_dir
        self.open_output_btn.setEnabled(result.output_dir.exists())
        self.progress_bar.setValue(100 if not result.cancelled else self.progress_bar.value())

        self._populate_playlist_list()

        if result.cancelled:
            summary = f"Cancelled after scanning {result.folders_scanned} folder(s)."
        elif result.dry_run_count and not (result.created_count or result.updated_count):
            summary = (
                f"[Dry run] Scanned {result.folders_scanned} folder(s) — "
                f"{result.dry_run_count} playlist(s) previewed ({result.total_tracks} tracks)."
            )
        else:
            summary = (
                f"Done! {result.created_count} created, {result.updated_count} updated, "
                f"{result.skipped_count} skipped, {result.error_count} error(s) "
                f"({result.total_tracks} tracks)."
            )
        if result.cover_results:
            summary += (
                f" Covers: {result.covers_downloaded_count} downloaded, "
                f"{result.covers_skipped_count} skipped, "
                f"{result.covers_not_found_count} not found."
            )
        if result.tag_results:
            if result.tags_dry_run_count and not result.tags_updated_count:
                summary += (
                    f" Tags: {result.tags_dry_run_count} would update, "
                    f"{result.tags_skipped_count} skipped."
                )
            else:
                summary += (
                    f" Tags: {result.tags_updated_count} updated, "
                    f"{result.tags_skipped_count} skipped, "
                    f"{result.tags_error_count} error(s)."
                )
            if result.tags_unavailable_count:
                summary += f" ({result.tags_unavailable_count} unavailable — install mutagen)."
        self.status_label.setText(summary)
        self._append_log(summary)

    def _on_failed(self, error_message: str) -> None:
        self._set_running(False)
        self.status_label.setText(f"Error: {error_message}")
        self._append_log(f"FATAL: {error_message}")
        QMessageBox.critical(self, "Error", error_message)

    def _cleanup_thread(self) -> None:
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None
        if self._thread is not None:
            self._thread.deleteLater()
            self._thread = None

    def _populate_playlist_list(self) -> None:
        self.playlist_list.clear()
        query = self.filter_edit.text().strip().casefold()

        for entry in self._entries:
            label = entry.playlist_path.name
            if query and query not in label.casefold():
                continue
            badge = STATUS_BADGES.get(entry.status, entry.status.upper())
            item = QListWidgetItem(f"[{badge}] {label} ({entry.track_count})")
            item.setData(Qt.ItemDataRole.UserRole, entry)
            self.playlist_list.addItem(item)

        if self.playlist_list.count() > 0:
            self.playlist_list.setCurrentRow(0)

    def _apply_filter(self) -> None:
        self._populate_playlist_list()

    def _on_playlist_selected(
        self,
        current: QListWidgetItem | None,
        _previous: QListWidgetItem | None,
    ) -> None:
        if current is None:
            self.preview_edit.clear()
            self.preview_title.setText("Playlist Preview")
            self.copy_btn.setEnabled(False)
            self.open_file_btn.setEnabled(False)
            return

        entry: PlaylistEntry = current.data(Qt.ItemDataRole.UserRole)
        self.preview_title.setText(f"{entry.playlist_path.name} — {entry.track_count} track(s)")
        if entry.status == "error" and entry.error:
            self.preview_edit.setPlainText(f"Error: {entry.error}\n\n{entry.content}")
        else:
            self.preview_edit.setPlainText(entry.content)
        self.copy_btn.setEnabled(True)
        self.open_file_btn.setEnabled(entry.playlist_path.exists())

    def _copy_preview(self) -> None:
        QApplication.clipboard().setText(self.preview_edit.toPlainText())
        self.status_label.setText("Playlist content copied to clipboard.")

    def _open_selected_file(self) -> None:
        item = self.playlist_list.currentItem()
        if item is None:
            return
        entry: PlaylistEntry = item.data(Qt.ItemDataRole.UserRole)
        if entry.playlist_path.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(entry.playlist_path)))

    def _open_output_folder(self) -> None:
        if self._last_output_dir is not None and self._last_output_dir.exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._last_output_dir)))

    def _load_settings(self) -> None:
        source = self._settings.value("source_dir", "", type=str)
        output = self._settings.value("output_dir", "", type=str)
        delimiter = self._settings.value("delimiter", " - ", type=str)
        if source:
            self.source_edit.setText(source)
        if output:
            self.output_edit.setText(output)
        if delimiter is not None:
            self.delimiter_edit.setText(delimiter)

    def _save_settings(self) -> None:
        self._settings.setValue("source_dir", self.source_edit.text().strip())
        self._settings.setValue("output_dir", self.output_edit.text().strip())
        self._settings.setValue("delimiter", self.delimiter_edit.text())

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._save_settings()
        if self._worker is not None:
            self._worker.cancel()
        if self._thread is not None and self._thread.isRunning():
            self._thread.quit()
            self._thread.wait(2000)
        super().closeEvent(event)


def main(argv: Sequence[str] | None = None) -> int:
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName("folder2m3u")
    app.setOrganizationName("folder2m3u")

    icon_path = find_icon_path()
    if icon_path is not None:
        app.setWindowIcon(QIcon(str(icon_path)))

    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
