"""Infer audio metadata from folder structure/filenames and fill missing tags."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

_DISC_FOLDER_RE = re.compile(r"^(?:disc|disk|cd|side)\s*(\d+)$", re.IGNORECASE)
_BRACKET_NOISE_RE = re.compile(
    r"\s*[\[(](?:\d{4}|flac|mp3|wav|alac|ogg|opus|320\s*kbps|24bit|16bit|web|cd|vinyl|"
    r"remaster(?:ed)?|deluxe(?:\s+edition)?|edition|bonus|explicit)[^)\]]*[\])]",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"(?:[\[(]\s*|^)(\d{4})(?:\s*[\])]|\s*[-_.]|$)")
_TRACK_PREFIX_RE = re.compile(r"^\s*(\d{1,3})\s*(?:[-._\s]\s*|\s+)(.+?)\s*$")

TagStatus = Literal["updated", "skipped", "dry_run", "unavailable", "error"]


@dataclass(slots=True)
class InferredMetadata:
    """Metadata values deduced from a track's path relative to ``root_dir``."""

    artist: str | None = None
    album: str | None = None
    genre: str | None = None
    title: str | None = None
    tracknumber: str | None = None
    discnumber: str | None = None
    date: str | None = None

    def as_tag_dict(self) -> dict[str, str]:
        """Return non-empty inferred fields mapped to mutagen easy-tag keys."""
        mapping: dict[str, str | None] = {
            "artist": self.artist,
            "album": self.album,
            "genre": self.genre,
            "title": self.title,
            "tracknumber": self.tracknumber,
            "discnumber": self.discnumber,
            "date": self.date,
        }
        return {k: v for k, v in mapping.items() if v}


@dataclass(slots=True)
class TagResult:
    """Outcome of attempting to populate missing tags on a single audio file."""

    track: Path
    status: TagStatus
    written_fields: list[str] = field(default_factory=list)
    error: str | None = None


def clean_name(text: str) -> str:
    """Remove common release noise tags (year, format, remaster) from folder names."""
    cleaned = _BRACKET_NOISE_RE.sub("", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -_")
    return cleaned or text.strip()


def _extract_year(text: str) -> str | None:
    """Extract a plausible 4-digit release year from a folder name, if present."""
    match = _YEAR_RE.search(text)
    if match:
        year = int(match.group(1))
        if 1900 <= year <= 2099:
            return str(year)
    return None


def _parse_filename(stem: str) -> tuple[str | None, str | None]:
    """Parse ``(tracknumber, title)`` from an audio file stem."""
    cleaned_stem = stem.strip()
    if not cleaned_stem:
        return None, None
    match = _TRACK_PREFIX_RE.match(cleaned_stem)
    if match:
        track_num = str(int(match.group(1)))
        title = match.group(2).strip(" -_")
        return track_num, title or cleaned_stem
    return None, cleaned_stem


def infer_metadata_from_path(track: Path, root_dir: Path) -> InferredMetadata:
    """Infer metadata tags from ``track`` relative to ``root_dir``.

    Directory depth convention (after stripping any trailing disc folder such as
    ``Disc 1`` or ``CD 2``):
      - 0 folder parts (file directly inside ``root_dir``): filename only
      - 1 folder part: ``Artist - Album`` (split on ``" - "``) or ``Album``
      - 2 folder parts: ``Artist / Album``
      - 3+ folder parts: ``Genre / Artist / Album`` (using the 3 closest parents)
    """
    tracknumber, title = _parse_filename(track.stem)
    artist: str | None = None
    album: str | None = None
    genre: str | None = None
    discnumber: str | None = None
    date: str | None = None

    try:
        rel_folder = track.parent.relative_to(root_dir)
    except ValueError:
        rel_folder = Path(track.parent.name) if track.parent.name else Path(".")

    parts = [p for p in rel_folder.parts if p and p != "."]

    if parts:
        disc_match = _DISC_FOLDER_RE.match(parts[-1])
        if disc_match:
            discnumber = str(int(disc_match.group(1)))
            parts = parts[:-1] if len(parts) >= 2 else []

    if len(parts) == 1:
        raw = parts[0]
        date = _extract_year(raw)
        if " - " in raw:
            artist_raw, album_raw = raw.split(" - ", 1)
            artist = clean_name(artist_raw) or None
            album = clean_name(album_raw) or None
        else:
            album = clean_name(raw) or None
    elif len(parts) == 2:
        date = _extract_year(parts[-1])
        artist = clean_name(parts[-2]) or None
        album = clean_name(parts[-1]) or None
    elif len(parts) >= 3:
        date = _extract_year(parts[-1])
        genre = clean_name(parts[-3]) or None
        artist = clean_name(parts[-2]) or None
        album = clean_name(parts[-1]) or None

    return InferredMetadata(
        artist=artist,
        album=album,
        genre=genre,
        title=title,
        tracknumber=tracknumber,
        discnumber=discnumber,
        date=date,
    )


def apply_missing_tags(
    track: Path,
    inferred: InferredMetadata,
    *,
    overwrite: bool = False,
    dry_run: bool = False,
) -> TagResult:
    """Write inferred metadata tags to ``track`` via mutagen when missing.

    If ``overwrite`` is False (default), existing non-empty tags are preserved.
    If ``mutagen`` is not installed, returns ``TagResult(status="unavailable")``.
    """
    candidates = inferred.as_tag_dict()
    if not candidates:
        return TagResult(track=track, status="skipped")

    try:
        import mutagen  # type: ignore[import-not-found]
    except ImportError:
        return TagResult(
            track=track,
            status="unavailable",
            error='mutagen is not installed (install with: pip install "folder2m3u[metadata]")',
        )

    try:
        audio = mutagen.File(track, easy=True)
    except Exception as exc:
        return TagResult(track=track, status="error", error=str(exc))

    if audio is None:
        return TagResult(
            track=track,
            status="error",
            error="Unsupported audio format for metadata writing",
        )

    written_fields: list[str] = []
    for key, value in candidates.items():
        if not value:
            continue
        existing = None
        if getattr(audio, "tags", None) is not None and hasattr(audio, "get"):
            raw_vals = audio.get(key)
            if raw_vals:
                first = str(raw_vals[0]).strip()
                if first:
                    existing = first

        if existing is not None and not overwrite:
            continue

        written_fields.append(key)

    if not written_fields:
        return TagResult(track=track, status="skipped")

    if dry_run:
        return TagResult(track=track, status="dry_run", written_fields=written_fields)

    try:
        if getattr(audio, "tags", None) is None and hasattr(audio, "add_tags"):
            audio.add_tags()
        for key in written_fields:
            audio[key] = [candidates[key]]
        audio.save()
    except Exception as exc:
        return TagResult(track=track, status="error", error=str(exc))

    return TagResult(track=track, status="updated", written_fields=written_fields)
