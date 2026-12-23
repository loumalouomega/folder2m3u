# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.6.1] - 2026-12-23

### Fixed
- Fixed `ruff format --check` failures in `src/folder2m3u/cli.py` and `src/folder2m3u/covers.py`.

## [0.6.0] - 2026-12-23

### Added
- **Automatic metadata inference & missing tag filling** (`src/folder2m3u/metadata.py`, optional `mutagen` extra):
  - Infers `genre`, `artist`, `album`, `date` (year), `discnumber`, `tracknumber`, and `title` from paths relative to the scan root (`Genre/Artist/Album`, `Artist/Album`, `Artist - Album`, `Album`, including multi-disc `Disc N` / `CD N` / `Side N` subfolders and release noise stripping).
  - Writes only missing tags by default via `mutagen.File(..., easy=True)` (supports `add_tags()` for untagged files and `--overwrite-tags` when replacing existing tags is desired).
  - Falls back to path-inferred `artist - title` for `#EXTINF` playlist headers when `--fill-tags` is combined with `--extended`.
- **CLI flags**: `--fill-tags` and `--overwrite-tags`, with tag summary counts and a warning when `mutagen` is not installed.
- **GUI controls**: **Fill missing audio tags** and **Overwrite tags** checkboxes, plus tag summary counts in the status bar and activity log.
- **Unit & integration tests** in `tests/test_metadata.py` covering folder-depth inference, multi-disc folders, missing-only writes, overwrite mode, dry-run, untagged files, missing `mutagen`, `#EXTINF` fallback, and CLI integration.

### Changed
- Reused shared `_DISC_FOLDER_RE` and `clean_name()` helpers from `folder2m3u.metadata` in `src/folder2m3u/covers.py`.

## [0.5.0] - 2026-12-23

### Security
- Resolved all 25 SonarCloud code-scanning alerts:
  - Committed `uv.lock` dependency lock file (`text:S8565`).
  - Moved write permissions from workflow level to job level in `.github/workflows/release.yml` and set `contents: read` at workflow level in `ci.yml` and `release.yml` (`githubactions:S8233`).
  - Pinned external GitHub Actions (`softprops/action-gh-release` and `pypa/gh-action-pypi-publish`) to full commit SHAs (`githubactions:S7637`).
  - Added `--only-binary :all:` and pinned exact package versions (or `--no-deps -e .`) on every `pip install` command in `ci.yml` and `release.yml` (`githubactions:S8541`, `githubactions:S8544`).

### Changed
- Added `tests/test_covers.py` to the `test` matrix job in `.github/workflows/ci.yml`.

## [0.4.1] - 2026-12-23

### Fixed
- Split the macOS release build in `.github/workflows/release.yml` into a separate optional job (`continue-on-error: true`, `timeout-minutes: 15`) so GitHub macOS runner capacity outages no longer block or fail the Linux, Windows, and PyPI release publish. When macOS succeeds, it attaches `folder2m3u-macos.tar.gz` directly to the release.

## [0.4.0] - 2026-12-23

### Changed
- Updated `site/index.html` installation commands to install directly from PyPI (`pip install folder2m3u` / `pip install "folder2m3u[gui]"`) instead of `git+https://...`.

### Fixed
- Updated `.github/workflows/release.yml` so `Create GitHub Release` still publishes available platform binaries (`linux-x86_64`, `windows-x64`, etc.) even if another hosted OS runner (such as macOS) times out waiting for capacity.

## [0.3.0] - 2026-12-23

### Added
- **Automatic album cover fetching** (`src/folder2m3u/covers.py`, zero extra required dependencies using stdlib `urllib`):
  - Infers `(artist, album)` from audio tags (when `mutagen` is installed) or from the folder structure (`Artist/Album`, `Artist/Album/Disc 1`, `Artist - Album`), stripping common noise tags like `(1970)`, `[FLAC]`, and `(Remastered)`.
  - Queries **MusicBrainz + Cover Art Archive** (`front-500`) with a polite `User-Agent` and 1 req/s rate limiting, falling back automatically to the **iTunes Search API** (`600x600`).
  - Skips folders that already contain a cover image (`cover.jpg`, `folder.jpg`, `front.png`, etc.) unless overwriting is enabled.
- **CLI flags**: `--fetch-covers`, `--cover-name FILENAME` (default: `cover.jpg`), and `--overwrite-covers`.
- **GUI controls**: **Download album covers** checkbox, **Overwrite covers** checkbox, editable **Cover file** selector (`cover.jpg` / `folder.jpg` / `front.jpg`), and cover summary counts in the status bar & activity log.
- **Unit tests** in `tests/test_covers.py` covering parsing, noise stripping, existing-cover detection, MusicBrainz primary fetch, iTunes fallback, dry-run behavior, and core integration (all HTTP calls mocked).

## [0.2.0] - 2026-12-23

### Added
- **PyPI badges & installation docs** in `README.md` (PyPI version, GitHub Releases downloads, Python versions, and `pip install folder2m3u` commands).
- **Python 3.13 and 3.14 support** in `pyproject.toml` classifiers and the GitHub Actions CI matrix.
- **Real PySide6 GUI screenshots** captured and committed under `assets/screenshots/` and `site/screenshots/`:
  - `gui-main.png` — Recursive scan with generated playlists, live M3U preview, progress bar, and activity log.
  - `gui-extended.png` — Extended `.m3u8` (`#EXTM3U` / `#EXTINF`) dry-run preview.
  - `gui-legacy.png` — Legacy MP3 player configuration (separate `Playlists/` folder, Windows `\` separators, CRLF endings, `latin-1` encoding).
- **GUI screenshot** embedded in `README.md`.
- **Gallery section** on the GitHub Pages download site (`site/index.html`) with a click-to-zoom lightbox modal and top navigation link.
- **`CHANGELOG.md`** documenting all releases.

### Changed
- Updated `.github/workflows/pages.yml` to sync `assets/screenshots/*.png` into `site/screenshots/` during GitHub Pages deployment.
- Replaced the lagging `pypi/dm` downloads badge in `README.md` with the live GitHub Releases downloads badge.

### Fixed
- Escaped the ampersand in the `Ignore hidden && ._* files` checkbox label in the PySide6 GUI so Qt displays `&` literally instead of treating it as a keyboard mnemonic accelerator.

## [0.1.0] - 2026-12-23

### Added
- **Core engine** (`src/folder2m3u/core.py`):
  - Recursive audio scanning across 16 common audio extensions (`.mp3`, `.flac`, `.wav`, `.ogg`, `.opus`, `.m4a`, `.aac`, `.wma`, `.aiff`, `.aif`, `.ape`, `.wv`, `.alac`, `.mpc`, `.dsf`, `.dff`).
  - Folder-structure playlist naming (e.g., `Music/The Beatles/Let it be` → `The Beatles - Let it be.m3u`), illegal character sanitization, and collision avoidance.
  - Natural track sorting (`Track 2` before `Track 10`), alphabetical, and unsorted modes.
  - Legacy MP3 player compatibility: relative/absolute paths, POSIX (`/`) or Windows (`\`) separators, LF/CRLF line endings, configurable encodings (`utf-8`, `utf-8-sig`, `latin-1`, `cp1252`), and skipping hidden / macOS AppleDouble (`._*`) files.
  - Optional Extended M3U (`#EXTM3U` / `#EXTINF`) headers using `mutagen` metadata when installed.
  - Dry-run preview, overwrite/skip existing, optional recursive subfolder playlists, progress callbacks, and cancellation support.
- **Zero-dependency CLI** (`folder2m3u` / `python -m folder2m3u`) built with stdlib `argparse`.
- **PySide6 desktop GUI** (`folder2m3u-gui`) with drag-and-drop folder selection, options panel, background `QThread` worker, live progress bar, cancel button, filterable playlist list, monospace M3U preview pane with copy/open actions, activity log, `QSettings` persistence, and PyInstaller `_MEIPASS` icon resolution.
- **Custom vector icon** (`assets/icon.svg`).
- **Static download website** (`site/index.html`) with OS-aware download buttons powered by the GitHub Releases API and copyable `pip` commands.
- **Test suite** (`tests/test_core.py`, `tests/test_cli.py`, `tests/test_gui.py`) with headless offscreen Qt smoke testing.
- **GitHub Actions workflows**:
  - `ci.yml` — Ruff lint/format, `pytest` matrix, and offscreen GUI smoke test.
  - `pages.yml` — Automated GitHub Pages deployment for `site/`.
  - `release.yml` — Builds standalone Linux, Windows, and macOS binaries with PyInstaller on `v*` tags / published releases and publishes to **PyPI** via Trusted Publishing (OIDC).

[0.6.1]: https://github.com/loumalouomega/folder2m3u/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/loumalouomega/folder2m3u/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/loumalouomega/folder2m3u/compare/v0.4.1...v0.5.0
[0.4.1]: https://github.com/loumalouomega/folder2m3u/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/loumalouomega/folder2m3u/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/loumalouomega/folder2m3u/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/loumalouomega/folder2m3u/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/loumalouomega/folder2m3u/releases/tag/v0.1.0
