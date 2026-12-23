"""Command-line interface for folder2m3u (zero external dependencies)."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from folder2m3u import __version__
from folder2m3u.core import (
    DEFAULT_AUDIO_EXTENSIONS,
    PathSeparator,
    ScanOptions,
    generate_playlists,
)


def _parse_extensions(raw: str) -> frozenset[str]:
    parts = [item.strip() for item in raw.split(",") if item.strip()]
    if not parts:
        raise argparse.ArgumentTypeError("At least one extension must be provided.")
    return frozenset(parts)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="folder2m3u",
        description=(
            "Recursively scan a folder for audio files and generate M3U/M3U8 "
            "playlists named after their folder structure."
        ),
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Root folder to scan recursively (default: current directory).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output folder for generated playlists (default: same as root folder).",
    )
    parser.add_argument(
        "-d",
        "--delimiter",
        default=" - ",
        help='Separator used to join folder names (default: " - ").',
    )
    parser.add_argument(
        "--ext",
        type=_parse_extensions,
        default=DEFAULT_AUDIO_EXTENSIONS,
        metavar="LIST",
        help=(
            "Comma-separated audio extensions to include "
            "(default: mp3,flac,wav,ogg,opus,m4a,aac,wma,aiff,aif,ape,wv,alac,mpc,dsf,dff)."
        ),
    )
    parser.add_argument(
        "--absolute",
        action="store_true",
        help="Write absolute track paths instead of paths relative to the playlist.",
    )
    parser.add_argument(
        "--windows-paths",
        action="store_true",
        help=r"Use backslash (\) path separators inside playlists.",
    )
    parser.add_argument(
        "--native-paths",
        action="store_true",
        help="Use OS-native path separators inside playlists instead of POSIX '/'.",
    )
    parser.add_argument(
        "--crlf",
        action="store_true",
        help="Use Windows CRLF line endings (helpful for some legacy MP3 players).",
    )
    parser.add_argument(
        "--format",
        choices=("m3u", "m3u8"),
        default="m3u",
        help="Playlist file extension (default: m3u).",
    )
    parser.add_argument(
        "--encoding",
        default="utf-8",
        help="Text encoding for playlist files (default: utf-8; e.g. utf-8-sig, latin-1, cp1252).",
    )
    parser.add_argument(
        "--sort",
        choices=("natural", "alpha", "none"),
        default="natural",
        help="Track sorting order (default: natural).",
    )
    parser.add_argument(
        "--extended",
        action="store_true",
        help="Write extended M3U (#EXTM3U / #EXTINF) headers (uses mutagen if installed).",
    )
    parser.add_argument(
        "--include-subfolders",
        action="store_true",
        help="Include tracks from nested subfolders in parent folder playlists.",
    )
    parser.add_argument(
        "--include-hidden",
        action="store_true",
        help="Do not skip hidden files/folders and macOS AppleDouble (._*) files.",
    )
    parser.add_argument(
        "--skip-existing",
        action="store_true",
        help="Skip playlists that already exist instead of overwriting them.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview playlists that would be generated without writing files.",
    )
    parser.add_argument(
        "--fetch-covers",
        action="store_true",
        help=(
            "Search and download album cover art (via MusicBrainz/Cover Art Archive "
            "with iTunes fallback) into each album folder."
        ),
    )
    parser.add_argument(
        "--cover-name",
        default="cover.jpg",
        metavar="FILENAME",
        help='Filename for downloaded cover art (default: "cover.jpg", e.g. "folder.jpg").',
    )
    parser.add_argument(
        "--overwrite-covers",
        action="store_true",
        help="Overwrite existing cover images instead of skipping them.",
    )
    parser.add_argument(
        "--fill-tags",
        action="store_true",
        help=(
            "Infer missing audio tags (album, artist, genre, title, track/disc number, year) "
            "from folder structure and write them via mutagen."
        ),
    )
    parser.add_argument(
        "--overwrite-tags",
        action="store_true",
        help="Overwrite existing audio tags when used with --fill-tags.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Print progress for every scanned folder.",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress summary output (errors are still printed to stderr).",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Launch the PySide6 graphical interface.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.gui:
        from folder2m3u.gui import main as gui_main

        return gui_main([])

    if args.windows_paths:
        path_separator: PathSeparator = "windows"
    elif args.native_paths:
        path_separator = "auto"
    else:
        path_separator = "posix"

    options = ScanOptions(
        root_dir=Path(args.path),
        output_dir=Path(args.output) if args.output else None,
        delimiter=args.delimiter,
        extensions=args.ext,
        relative_paths=not args.absolute,
        path_separator=path_separator,
        line_ending="crlf" if args.crlf else "lf",
        playlist_format=args.format,
        encoding=args.encoding,
        sort_mode=args.sort,
        extended=args.extended,
        include_subfolders=args.include_subfolders,
        ignore_hidden=not args.include_hidden,
        overwrite=not args.skip_existing,
        dry_run=args.dry_run,
        fetch_covers=args.fetch_covers,
        cover_filename=args.cover_name,
        overwrite_covers=args.overwrite_covers,
        fill_tags=args.fill_tags,
        overwrite_tags=args.overwrite_tags,
    )

    def _on_progress(current: int, total: int, _folder: Path, message: str) -> None:
        if args.verbose and not args.quiet:
            print(f"[{current}/{total}] {message}")

    try:
        result = generate_playlists(options, progress_callback=_on_progress)
    except (FileNotFoundError, NotADirectoryError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    for entry in result.entries:
        if entry.status == "error":
            print(f"Error: {entry.playlist_path.name}: {entry.error}", file=sys.stderr)

    if result.tags_unavailable_count > 0:
        print(
            'Warning: mutagen is not installed; skipped filling audio tags '
            '(install with: pip install "folder2m3u[metadata]").',
            file=sys.stderr,
        )

    if not args.quiet:
        prefix = "[Dry run] " if options.dry_run else ""
        if options.dry_run:
            counts = f"{result.dry_run_count} playlist(s) previewed"
        else:
            counts = (
                f"{result.created_count} created, "
                f"{result.updated_count} updated, "
                f"{result.skipped_count} skipped, "
                f"{result.error_count} error(s)"
            )
        cover_summary = ""
        if options.fetch_covers and result.cover_results:
            cover_summary = (
                f" Covers: {result.covers_downloaded_count} downloaded, "
                f"{result.covers_skipped_count} skipped, "
                f"{result.covers_not_found_count} not found, "
                f"{result.covers_error_count} error(s)."
            )
        tag_summary = ""
        if options.fill_tags and result.tag_results:
            if options.dry_run:
                tag_summary = (
                    f" Tags: {result.tags_dry_run_count} would update, "
                    f"{result.tags_skipped_count} skipped, "
                    f"{result.tags_unavailable_count} unavailable, "
                    f"{result.tags_error_count} error(s)."
                )
            else:
                tag_summary = (
                    f" Tags: {result.tags_updated_count} updated, "
                    f"{result.tags_skipped_count} skipped, "
                    f"{result.tags_unavailable_count} unavailable, "
                    f"{result.tags_error_count} error(s)."
                )
        print(
            f"{prefix}Scanned {result.folders_scanned} folder(s) — "
            f"{counts} ({result.total_tracks} track(s) total).{cover_summary}{tag_summary}"
        )

    return 1 if result.error_count > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
