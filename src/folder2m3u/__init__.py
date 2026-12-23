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

__version__ = "0.2.0"

__all__ = [
    "DEFAULT_AUDIO_EXTENSIONS",
    "PlaylistEntry",
    "ScanOptions",
    "ScanResult",
    "__version__",
    "format_playlist_name",
    "generate_playlists",
    "natural_sort_key",
    "sanitize_filename",
]
