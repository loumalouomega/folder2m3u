"""Core scanning, naming, sorting, and M3U/M3U8 playlist generation logic."""

from __future__ import annotations

import os
import re
import threading
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from folder2m3u.covers import CoverFetcher, CoverResult
from folder2m3u.metadata import TagResult, apply_missing_tags, infer_metadata_from_path

DEFAULT_AUDIO_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".mp3",
        ".flac",
        ".wav",
        ".ogg",
        ".opus",
        ".m4a",
        ".aac",
        ".wma",
        ".aiff",
        ".aif",
        ".ape",
        ".wv",
        ".alac",
        ".mpc",
        ".dsf",
        ".dff",
    }
)

INVALID_FILENAME_CHARS_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
NATURAL_SORT_RE = re.compile(r"(\d+)")

PathSeparator = Literal["auto", "posix", "windows"]
LineEnding = Literal["lf", "crlf"]
PlaylistFormat = Literal["m3u", "m3u8"]
SortMode = Literal["natural", "alpha", "none"]
EntryStatus = Literal["created", "updated", "skipped", "dry_run", "error"]

ProgressCallback = Callable[[int, int, Path, str], None]


@dataclass(slots=True)
class ScanOptions:
    """Configuration for scanning folders and writing M3U/M3U8 playlists."""

    root_dir: Path
    output_dir: Path | None = None
    delimiter: str = " - "
    extensions: frozenset[str] = field(default_factory=lambda: DEFAULT_AUDIO_EXTENSIONS)
    relative_paths: bool = True
    path_separator: PathSeparator = "posix"
    line_ending: LineEnding = "lf"
    playlist_format: PlaylistFormat = "m3u"
    encoding: str = "utf-8"
    sort_mode: SortMode = "natural"
    extended: bool = False
    include_subfolders: bool = False
    ignore_hidden: bool = True
    overwrite: bool = True
    dry_run: bool = False
    fetch_covers: bool = False
    cover_filename: str = "cover.jpg"
    overwrite_covers: bool = False
    fill_tags: bool = False
    overwrite_tags: bool = False

    def __post_init__(self) -> None:
        self.root_dir = Path(self.root_dir).expanduser().resolve()
        if self.output_dir is not None:
            self.output_dir = Path(self.output_dir).expanduser().resolve()
        self.extensions = normalize_extensions(self.extensions)

    @property
    def effective_output_dir(self) -> Path:
        return self.output_dir if self.output_dir is not None else self.root_dir


@dataclass(slots=True)
class PlaylistEntry:
    """Represents one generated, skipped, previewed, or failed playlist."""

    playlist_path: Path
    source_folder: Path
    tracks: list[Path]
    content: str
    status: EntryStatus
    error: str | None = None

    @property
    def track_count(self) -> int:
        return len(self.tracks)


@dataclass(slots=True)
class ScanResult:
    """Summary returned by :func:`generate_playlists`."""

    root_dir: Path
    output_dir: Path
    entries: list[PlaylistEntry] = field(default_factory=list)
    cover_results: list[CoverResult] = field(default_factory=list)
    tag_results: list[TagResult] = field(default_factory=list)
    folders_scanned: int = 0
    cancelled: bool = False

    @property
    def created_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "created")

    @property
    def updated_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "updated")

    @property
    def skipped_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "skipped")

    @property
    def dry_run_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "dry_run")

    @property
    def error_count(self) -> int:
        return sum(1 for e in self.entries if e.status == "error")

    @property
    def total_tracks(self) -> int:
        return sum(e.track_count for e in self.entries if e.status != "error")

    @property
    def covers_downloaded_count(self) -> int:
        return sum(1 for c in self.cover_results if c.status == "downloaded")

    @property
    def covers_skipped_count(self) -> int:
        return sum(1 for c in self.cover_results if c.status == "skipped")

    @property
    def covers_not_found_count(self) -> int:
        return sum(1 for c in self.cover_results if c.status == "not_found")

    @property
    def covers_error_count(self) -> int:
        return sum(1 for c in self.cover_results if c.status == "error")

    @property
    def tags_updated_count(self) -> int:
        return sum(1 for t in self.tag_results if t.status == "updated")

    @property
    def tags_skipped_count(self) -> int:
        return sum(1 for t in self.tag_results if t.status == "skipped")

    @property
    def tags_dry_run_count(self) -> int:
        return sum(1 for t in self.tag_results if t.status == "dry_run")

    @property
    def tags_unavailable_count(self) -> int:
        return sum(1 for t in self.tag_results if t.status == "unavailable")

    @property
    def tags_error_count(self) -> int:
        return sum(1 for t in self.tag_results if t.status == "error")


def normalize_extensions(extensions: Iterable[str]) -> frozenset[str]:
    """Normalize audio extensions to lowercase with a leading dot."""
    normalized: set[str] = set()
    for ext in extensions:
        cleaned = ext.strip().lower()
        if not cleaned:
            continue
        if not cleaned.startswith("."):
            cleaned = f".{cleaned}"
        normalized.add(cleaned)
    return frozenset(normalized)


def natural_sort_key(value: str | Path) -> list[int | str]:
    """Sort key ordering embedded numbers numerically (e.g., Track 2 < Track 10)."""
    text = value.name if isinstance(value, Path) else value
    parts = NATURAL_SORT_RE.split(text.casefold())
    return [int(part) if part.isdigit() else part for part in parts]


def sanitize_filename(name: str, replacement: str = "_") -> str:
    """Replace characters that are illegal in common filesystems."""
    sanitized = INVALID_FILENAME_CHARS_RE.sub(replacement, name).strip().strip(".")
    sanitized = re.sub(r"\s+", " ", sanitized)
    return sanitized or "playlist"


def format_playlist_name(
    folder: Path,
    root_dir: Path,
    *,
    delimiter: str = " - ",
    playlist_format: PlaylistFormat = "m3u",
) -> str:
    """Build a playlist filename from a folder's path relative to ``root_dir``.

    Examples:
        ``Music/The Beatles/Let it be`` (root ``Music``) -> ``The Beatles - Let it be.m3u``
        ``Music`` (root ``Music``) -> ``Music.m3u``
    """
    rel = folder.relative_to(root_dir)
    if rel == Path(".") or not rel.parts:
        stem = root_dir.name or "playlist"
    else:
        stem = delimiter.join(rel.parts)

    safe_stem = sanitize_filename(stem)
    ext = playlist_format.lstrip(".").lower() or "m3u"
    return f"{safe_stem}.{ext}"


def _is_hidden_name(name: str) -> bool:
    """Return True for dotfiles and macOS AppleDouble metadata files."""
    return name.startswith(".") or name == "__MACOSX"


def _sort_paths(paths: list[Path], sort_mode: SortMode) -> list[Path]:
    if sort_mode == "natural":
        return sorted(paths, key=lambda p: (natural_sort_key(p.as_posix()), p.as_posix()))
    if sort_mode == "alpha":
        return sorted(paths, key=lambda p: p.as_posix().casefold())
    return paths


def _format_track_path(
    track: Path,
    output_dir: Path,
    *,
    relative_paths: bool,
    path_separator: PathSeparator,
) -> str:
    raw = os.path.relpath(track, start=output_dir) if relative_paths else str(track)

    if path_separator == "posix":
        return raw.replace("\\", "/")
    if path_separator == "windows":
        return raw.replace("/", "\\")
    return raw


def _read_extinf_metadata(track: Path, root_dir: Path | None = None) -> tuple[int, str]:
    """Read (duration_seconds, display_title) via mutagen, falling back to path inference."""
    duration = -1
    title = ""
    artist = ""

    try:
        import mutagen  # type: ignore[import-not-found]
    except ImportError:
        mutagen = None  # type: ignore[assignment]

    if mutagen is not None:
        try:
            audio = mutagen.File(track, easy=True)
        except Exception:
            audio = None

        if audio is not None:
            info = getattr(audio, "info", None)
            length = getattr(info, "length", None)
            if isinstance(length, (int, float)) and length > 0:
                duration = round(length)

            title_values = audio.get("title") if hasattr(audio, "get") else None
            artist_values = audio.get("artist") if hasattr(audio, "get") else None

            title = str(title_values[0]).strip() if title_values else ""
            artist = str(artist_values[0]).strip() if artist_values else ""

    if root_dir is not None and (not title or not artist):
        inferred = infer_metadata_from_path(track, root_dir)
        if not artist and inferred.artist:
            artist = inferred.artist
        if not title and inferred.title:
            title = inferred.title

    if artist and title:
        display = f"{artist} - {title}"
    elif title:
        display = title
    else:
        display = track.stem

    return duration, display


def build_playlist_content(tracks: list[Path], options: ScanOptions) -> str:
    """Render the text contents of an M3U/M3U8 playlist."""
    newline = "\r\n" if options.line_ending == "crlf" else "\n"
    output_dir = options.effective_output_dir
    lines: list[str] = []

    if options.extended:
        lines.append("#EXTM3U")

    for track in tracks:
        if options.extended:
            duration, display_title = _read_extinf_metadata(
                track,
                root_dir=options.root_dir if options.fill_tags else None,
            )
            lines.append(f"#EXTINF:{duration},{display_title}")

        lines.append(
            _format_track_path(
                track,
                output_dir,
                relative_paths=options.relative_paths,
                path_separator=options.path_separator,
            )
        )

    return newline.join(lines) + newline if lines else ""


def _collect_folders_and_tracks(
    options: ScanOptions,
) -> tuple[list[Path], dict[Path, list[Path]]]:
    """Walk ``options.root_dir`` and collect direct audio files per folder."""
    folders: list[Path] = []
    direct_tracks: dict[Path, list[Path]] = {}

    for dirpath, dirnames, filenames in os.walk(options.root_dir):
        if options.ignore_hidden:
            dirnames[:] = [d for d in dirnames if not _is_hidden_name(d)]
        dirnames.sort(key=lambda d: natural_sort_key(d) if options.sort_mode == "natural" else d)

        folder = Path(dirpath)
        folders.append(folder)

        audio_files: list[Path] = []
        for filename in filenames:
            if options.ignore_hidden and _is_hidden_name(filename):
                continue
            file_path = folder / filename
            if file_path.suffix.lower() in options.extensions:
                audio_files.append(file_path)

        if audio_files:
            direct_tracks[folder] = _sort_paths(audio_files, options.sort_mode)

    return folders, direct_tracks


def _resolve_folder_tracks(
    folder: Path,
    direct_tracks: dict[Path, list[Path]],
    options: ScanOptions,
) -> list[Path]:
    if not options.include_subfolders:
        return list(direct_tracks.get(folder, []))

    collected: list[Path] = []
    for candidate_folder, tracks in direct_tracks.items():
        if candidate_folder == folder or folder in candidate_folder.parents:
            collected.extend(tracks)
    return _sort_paths(collected, options.sort_mode)


def _deduplicate_path(target: Path, used_keys: set[str]) -> Path:
    """Ensure generated playlist filenames do not collide (case-insensitively)."""
    candidate = target
    counter = 2
    while str(candidate).casefold() in used_keys:
        candidate = target.with_name(f"{target.stem} ({counter}){target.suffix}")
        counter += 1
    used_keys.add(str(candidate).casefold())
    return candidate


def generate_playlists(
    options: ScanOptions,
    *,
    progress_callback: ProgressCallback | None = None,
    cancel_event: threading.Event | None = None,
    cover_fetcher: CoverFetcher | None = None,
) -> ScanResult:
    """Recursively scan ``options.root_dir`` and generate M3U/M3U8 playlists.

    Raises:
        FileNotFoundError: If ``options.root_dir`` does not exist.
        NotADirectoryError: If ``options.root_dir`` is not a directory.
    """
    if not options.root_dir.exists():
        raise FileNotFoundError(f"Directory does not exist: {options.root_dir}")
    if not options.root_dir.is_dir():
        raise NotADirectoryError(f"Path is not a directory: {options.root_dir}")

    output_dir = options.effective_output_dir
    result = ScanResult(root_dir=options.root_dir, output_dir=output_dir)

    folders, direct_tracks = _collect_folders_and_tracks(options)
    total_folders = len(folders)
    result.folders_scanned = total_folders

    if not options.dry_run:
        output_dir.mkdir(parents=True, exist_ok=True)

    active_fetcher = cover_fetcher or (CoverFetcher() if options.fetch_covers else None)
    used_paths: set[str] = set()

    for index, folder in enumerate(folders, start=1):
        if cancel_event is not None and cancel_event.is_set():
            result.cancelled = True
            if progress_callback is not None:
                progress_callback(index - 1, total_folders, folder, "Cancelled.")
            break

        tracks = _resolve_folder_tracks(folder, direct_tracks, options)
        rel_display = (
            "." if folder == options.root_dir else folder.relative_to(options.root_dir).as_posix()
        )

        if not tracks:
            if progress_callback is not None:
                progress_callback(
                    index,
                    total_folders,
                    folder,
                    f"Skipped empty folder: {rel_display}",
                )
            continue

        if options.fill_tags and folder in direct_tracks:
            for track in direct_tracks[folder]:
                if cancel_event is not None and cancel_event.is_set():
                    break
                inferred = infer_metadata_from_path(track, options.root_dir)
                tag_res = apply_missing_tags(
                    track,
                    inferred,
                    overwrite=options.overwrite_tags,
                    dry_run=options.dry_run,
                )
                result.tag_results.append(tag_res)
                if progress_callback is not None:
                    fields_str = ", ".join(tag_res.written_fields)
                    if tag_res.status == "updated":
                        tmsg = f"Tags updated ({fields_str}): {track.name}"
                    elif tag_res.status == "dry_run":
                        tmsg = f"[Dry run] Would write tags ({fields_str}): {track.name}"
                    elif tag_res.status == "skipped":
                        tmsg = f"Tags complete (skipped): {track.name}"
                    elif tag_res.status == "unavailable":
                        tmsg = f"Tag fill unavailable: {tag_res.error}"
                    else:
                        tmsg = f"Tag error ({track.name}): {tag_res.error}"
                    progress_callback(index, total_folders, folder, tmsg)

        filename = format_playlist_name(
            folder,
            options.root_dir,
            delimiter=options.delimiter,
            playlist_format=options.playlist_format,
        )
        playlist_path = _deduplicate_path(output_dir / filename, used_paths)
        content = build_playlist_content(tracks, options)

        if options.dry_run:
            entry = PlaylistEntry(
                playlist_path=playlist_path,
                source_folder=folder,
                tracks=tracks,
                content=content,
                status="dry_run",
            )
            result.entries.append(entry)
            if progress_callback is not None:
                progress_callback(
                    index,
                    total_folders,
                    folder,
                    f"[Dry run] Would write {playlist_path.name} ({len(tracks)} tracks)",
                )
        elif (existed := playlist_path.exists()) and not options.overwrite:
            entry = PlaylistEntry(
                playlist_path=playlist_path,
                source_folder=folder,
                tracks=tracks,
                content=content,
                status="skipped",
            )
            result.entries.append(entry)
            if progress_callback is not None:
                progress_callback(
                    index,
                    total_folders,
                    folder,
                    f"Skipped existing: {playlist_path.name}",
                )
        else:
            try:
                with playlist_path.open("w", encoding=options.encoding, newline="") as fh:
                    fh.write(content)
                status: EntryStatus = "updated" if existed else "created"
                entry = PlaylistEntry(
                    playlist_path=playlist_path,
                    source_folder=folder,
                    tracks=tracks,
                    content=content,
                    status=status,
                )
                result.entries.append(entry)
                if progress_callback is not None:
                    progress_callback(
                        index,
                        total_folders,
                        folder,
                        f"{status.capitalize()}: {playlist_path.name} ({len(tracks)} tracks)",
                    )
            except (OSError, UnicodeEncodeError) as exc:
                entry = PlaylistEntry(
                    playlist_path=playlist_path,
                    source_folder=folder,
                    tracks=tracks,
                    content=content,
                    status="error",
                    error=str(exc),
                )
                result.entries.append(entry)
                if progress_callback is not None:
                    progress_callback(
                        index,
                        total_folders,
                        folder,
                        f"Error writing {playlist_path.name}: {exc}",
                    )

        if active_fetcher is not None and folder in direct_tracks:
            cover_res = active_fetcher.fetch_for_folder(
                folder,
                options.root_dir,
                tracks=direct_tracks[folder],
                cover_filename=options.cover_filename,
                overwrite=options.overwrite_covers,
                dry_run=options.dry_run,
            )
            result.cover_results.append(cover_res)
            if progress_callback is not None:
                if cover_res.status == "downloaded":
                    msg = (
                        f"Cover saved ({cover_res.source}): {rel_display}/{options.cover_filename}"
                    )
                elif cover_res.status == "skipped":
                    msg = f"Cover exists (skipped): {rel_display}"
                elif cover_res.status == "dry_run":
                    msg = f"[Dry run] Would fetch cover for: {rel_display}"
                elif cover_res.status == "not_found":
                    msg = f"No cover found for: {rel_display}"
                else:
                    msg = f"Cover error ({rel_display}): {cover_res.error}"
                progress_callback(index, total_folders, folder, msg)

    return result
