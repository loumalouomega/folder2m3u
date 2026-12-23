"""folder2m3u — Recursively generate M3U/M3U8 playlists from audio folders."""

from folder2m3u.core import (
    DEFAULT_AUDIO_EXTENSIONS,
    PlaylistEntry,
    ScanOptions,
    ScanResult,
    format_playlist_name,
    generate_playlists,
    natural_sort_key,
    sanitize_filename,
)
from folder2m3u.covers import CoverFetcher, CoverResult, parse_artist_album

__version__ = "0.5.0"

__all__ = [
    "DEFAULT_AUDIO_EXTENSIONS",
    "CoverFetcher",
    "CoverResult",
    "PlaylistEntry",
    "ScanOptions",
    "ScanResult",
    "__version__",
    "format_playlist_name",
    "generate_playlists",
    "natural_sort_key",
    "parse_artist_album",
    "sanitize_filename",
]
