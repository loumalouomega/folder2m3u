"""Automatic album cover search and download using MusicBrainz/CAA and iTunes."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

USER_AGENT = "folder2m3u/0.3.0 (https://github.com/loumalouomega/folder2m3u)"

COMMON_COVER_NAMES: frozenset[str] = frozenset(
    {
        "cover.jpg",
        "cover.jpeg",
        "cover.png",
        "folder.jpg",
        "folder.jpeg",
        "folder.png",
        "front.jpg",
        "front.jpeg",
        "front.png",
        "albumart.jpg",
        "albumart.jpeg",
        "albumart.png",
    }
)

_DISC_FOLDER_RE = re.compile(r"^(?:disc|disk|cd|side)\s*\d+$", re.IGNORECASE)
_BRACKET_NOISE_RE = re.compile(
    r"\s*[\[(](?:\d{4}|flac|mp3|wav|alac|ogg|opus|320\s*kbps|24bit|16bit|web|cd|vinyl|"
    r"remaster(?:ed)?|deluxe(?:\s+edition)?|edition|bonus|explicit)[^)\]]*[\])]",
    re.IGNORECASE,
)

CoverStatus = Literal["downloaded", "skipped", "not_found", "dry_run", "error"]


@dataclass(slots=True)
class CoverResult:
    """Outcome of attempting to fetch cover art for one folder."""

    folder: Path
    cover_path: Path | None
    status: CoverStatus
    source: str | None = None
    artist: str | None = None
    album: str | None = None
    error: str | None = None


def clean_name(text: str) -> str:
    """Remove common release noise tags (year, format, remaster) from folder names."""
    cleaned = _BRACKET_NOISE_RE.sub("", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_")
    return cleaned or text.strip()


def find_existing_cover(folder: Path, preferred_filename: str = "cover.jpg") -> Path | None:
    """Return an existing cover image file inside ``folder``, if present."""
    if not folder.is_dir():
        return None

    preferred_lower = preferred_filename.lower()
    entries = {p.name.lower(): p for p in folder.iterdir() if p.is_file()}

    if preferred_lower in entries:
        return entries[preferred_lower]
    for name in sorted(COMMON_COVER_NAMES):
        if name in entries:
            return entries[name]
    return None


def _read_artist_album_from_tags(tracks: Sequence[Path]) -> tuple[str | None, str | None]:
    """Read (artist, album) from the first track using mutagen if installed."""
    if not tracks:
        return None, None
    try:
        import mutagen  # type: ignore[import-not-found]
    except ImportError:
        return None, None

    for track in tracks[:3]:
        try:
            audio = mutagen.File(track, easy=True)
        except Exception:
            continue
        if audio is None or not hasattr(audio, "get"):
            continue
        album_vals = audio.get("album")
        artist_vals = audio.get("albumartist") or audio.get("artist")
        album = str(album_vals[0]).strip() if album_vals else None
        artist = str(artist_vals[0]).strip() if artist_vals else None
        if album:
            return artist, album
    return None, None


def parse_artist_album(
    folder: Path,
    root_dir: Path,
    tracks: Sequence[Path] | None = None,
) -> tuple[str | None, str | None]:
    """Infer ``(artist, album)`` from tags (if available) or folder structure."""
    if tracks:
        tag_artist, tag_album = _read_artist_album_from_tags(tracks)
        if tag_album:
            return tag_artist, tag_album

    try:
        rel = folder.relative_to(root_dir)
    except ValueError:
        rel = Path(folder.name)

    parts = [p for p in rel.parts if p and p != "."]
    if not parts:
        return None, None

    # Strip trailing "Disc 1" / "CD 2" subfolder so we match the parent album
    if len(parts) >= 2 and _DISC_FOLDER_RE.match(parts[-1]):
        parts = parts[:-1]

    if len(parts) == 1:
        part = parts[0]
        if " - " in part:
            artist_raw, album_raw = part.split(" - ", 1)
            return clean_name(artist_raw), clean_name(album_raw)
        return None, clean_name(part)

    album = clean_name(parts[-1])
    artist = clean_name(parts[-2])
    return artist or None, album or None


def _http_get_bytes(url: str, *, timeout: float = 10.0, user_agent: str = USER_AGENT) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": user_agent})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return resp.read()


def _http_get_json(url: str, *, timeout: float = 10.0, user_agent: str = USER_AGENT) -> dict:
    raw = _http_get_bytes(url, timeout=timeout, user_agent=user_agent)
    return json.loads(raw.decode("utf-8"))


def search_musicbrainz_release_ids(
    artist: str | None,
    album: str,
    *,
    timeout: float = 10.0,
    user_agent: str = USER_AGENT,
    limit: int = 3,
) -> list[str]:
    """Search MusicBrainz for release MBIDs matching ``artist`` and ``album``."""
    query_parts = [f'release:"{album}"']
    if artist:
        query_parts.append(f'artist:"{artist}"')
    query = urllib.parse.urlencode(
        {"query": " AND ".join(query_parts), "fmt": "json", "limit": str(limit)}
    )
    url = f"https://musicbrainz.org/ws/2/release/?{query}"
    data = _http_get_json(url, timeout=timeout, user_agent=user_agent)
    releases = data.get("releases") or []
    return [str(r["id"]) for r in releases if isinstance(r, dict) and r.get("id")]


def fetch_musicbrainz_cover(
    artist: str | None,
    album: str,
    *,
    timeout: float = 10.0,
    user_agent: str = USER_AGENT,
    size: int = 500,
) -> bytes | None:
    """Attempt to download front cover art from MusicBrainz + Cover Art Archive."""
    mbids = search_musicbrainz_release_ids(artist, album, timeout=timeout, user_agent=user_agent)
    for mbid in mbids:
        url = f"https://coverartarchive.org/release/{mbid}/front-{size}"
        try:
            data = _http_get_bytes(url, timeout=timeout, user_agent=user_agent)
            if data:
                return data
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                continue
            raise
    return None


def fetch_itunes_cover(
    artist: str | None,
    album: str,
    *,
    timeout: float = 10.0,
    user_agent: str = USER_AGENT,
    size: int = 600,
) -> bytes | None:
    """Attempt to download album cover art from the iTunes Search API."""
    term = f"{artist} {album}" if artist else album
    query = urllib.parse.urlencode({"entity": "album", "limit": "3", "term": term})
    url = f"https://itunes.apple.com/search?{query}"
    data = _http_get_json(url, timeout=timeout, user_agent=user_agent)
    results = data.get("results") or []
    for item in results:
        if not isinstance(item, dict):
            continue
        artwork_url = item.get("artworkUrl100")
        if not isinstance(artwork_url, str) or not artwork_url:
            continue
        hi_res = re.sub(r"\d+x\d+bb", f"{size}x{size}bb", artwork_url)
        img = _http_get_bytes(hi_res, timeout=timeout, user_agent=user_agent)
        if img:
            return img
    return None


class CoverFetcher:
    """Stateful helper that enforces polite rate limiting across requests."""

    def __init__(
        self,
        *,
        timeout: float = 10.0,
        rate_limit_seconds: float = 1.0,
        user_agent: str = USER_AGENT,
    ) -> None:
        self.timeout = timeout
        self.rate_limit_seconds = rate_limit_seconds
        self.user_agent = user_agent
        self._last_mb_request = 0.0

    def _wait_mb_rate_limit(self) -> None:
        if self.rate_limit_seconds <= 0:
            return
        elapsed = time.monotonic() - self._last_mb_request
        if elapsed < self.rate_limit_seconds and self._last_mb_request > 0:
            time.sleep(self.rate_limit_seconds - elapsed)
        self._last_mb_request = time.monotonic()

    def fetch_for_folder(
        self,
        folder: Path,
        root_dir: Path,
        *,
        tracks: Sequence[Path] | None = None,
        cover_filename: str = "cover.jpg",
        overwrite: bool = False,
        dry_run: bool = False,
    ) -> CoverResult:
        """Find and save cover art for ``folder``."""
        target = folder / cover_filename
        artist, album = parse_artist_album(folder, root_dir, tracks=tracks)

        if not overwrite:
            existing = find_existing_cover(folder, preferred_filename=cover_filename)
            if existing is not None:
                return CoverResult(
                    folder=folder,
                    cover_path=existing,
                    status="skipped",
                    artist=artist,
                    album=album,
                )

        if not album:
            return CoverResult(
                folder=folder,
                cover_path=None,
                status="not_found",
                artist=artist,
                album=None,
            )

        if dry_run:
            return CoverResult(
                folder=folder,
                cover_path=target,
                status="dry_run",
                artist=artist,
                album=album,
            )

        errors: list[str] = []

        # 1. Try MusicBrainz + Cover Art Archive
        try:
            self._wait_mb_rate_limit()
            image = fetch_musicbrainz_cover(
                artist, album, timeout=self.timeout, user_agent=self.user_agent
            )
            if image:
                target.write_bytes(image)
                return CoverResult(
                    folder=folder,
                    cover_path=target,
                    status="downloaded",
                    source="musicbrainz",
                    artist=artist,
                    album=album,
                )
        except Exception as exc:
            errors.append(f"MusicBrainz: {exc}")

        # 2. Fallback to iTunes Search API
        try:
            image = fetch_itunes_cover(
                artist, album, timeout=self.timeout, user_agent=self.user_agent
            )
            if image:
                target.write_bytes(image)
                return CoverResult(
                    folder=folder,
                    cover_path=target,
                    status="downloaded",
                    source="itunes",
                    artist=artist,
                    album=album,
                )
        except Exception as exc:
            errors.append(f"iTunes: {exc}")

        if errors:
            return CoverResult(
                folder=folder,
                cover_path=None,
                status="error",
                artist=artist,
                album=album,
                error="; ".join(errors),
            )

        return CoverResult(
            folder=folder,
            cover_path=None,
            status="not_found",
            artist=artist,
            album=album,
        )
