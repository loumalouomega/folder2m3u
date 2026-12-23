<p align="center">
  <img src="assets/icon.svg" alt="folder2m3u icon" width="120" height="120">
</p>

<h1 align="center">folder2m3u</h1>

<p align="center">
  Recursively scan folders and generate <code>.m3u</code> / <code>.m3u8</code> playlists from your audio files.<br>
  For legacy MP3 players… or not.
</p>

<p align="center">
  <a href="https://pypi.org/project/folder2m3u/"><img src="https://img.shields.io/pypi/v/folder2m3u.svg" alt="PyPI Version"></a>
  <a href="https://github.com/loumalouomega/folder2m3u/releases"><img src="https://img.shields.io/github/downloads/loumalouomega/folder2m3u/total.svg" alt="Downloads"></a>
  <a href="https://pypi.org/project/folder2m3u/"><img src="https://img.shields.io/pypi/pyversions/folder2m3u.svg" alt="Python Versions"></a>
  <a href="https://loumalouomega.github.io/folder2m3u/"><img src="https://img.shields.io/badge/download-website-14B8A6.svg" alt="Download Site"></a>
  <a href="https://github.com/loumalouomega/folder2m3u/actions/workflows/ci.yml"><img src="https://github.com/loumalouomega/folder2m3u/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue.svg" alt="MIT License"></a>
</p>

<p align="center">
  <a href="https://loumalouomega.github.io/folder2m3u/"><strong>Download Page</strong></a> ·
  <a href="https://github.com/loumalouomega/folder2m3u/releases">GitHub Releases</a> ·
  <a href="https://pypi.org/project/folder2m3u/">PyPI</a>
</p>

<p align="center">
  <img src="assets/screenshots/gui-main.png" alt="folder2m3u PySide6 GUI screenshot" width="820">
</p>

---

## How It Works

Point `folder2m3u` at a root music directory. It recursively checks every folder and subfolder; whenever audio files are found, it creates a playlist named after the folder structure (excluding the root folder):

```text
Music/
├── The Beatles/
│   └── Let it be/
│       ├── 01 - Two of Us.mp3
│       └── 02 - Dig a Pony.flac
└── Pink Floyd/
    └── The Wall/
        └── Disc 1/
            └── 01 - In the Flesh.mp3
```

Generates:

- `The Beatles - Let it be.m3u`
- `Pink Floyd - The Wall - Disc 1.m3u`

Files placed directly inside `Music/` use the root folder name (`Music.m3u`). Empty folders and folders without audio files are automatically skipped.

## Features

- **Zero-dependency CLI** (Python standard library only).
- **PySide6 desktop GUI** with drag-and-drop folder selection, live progress bar, background worker thread, cancellation, activity log, filterable playlist list, and built-in `.m3u` preview.
- **Wide audio format support** (case-insensitive): `.mp3`, `.flac`, `.wav`, `.ogg`, `.opus`, `.m4a`, `.aac`, `.wma`, `.aiff`, `.aif`, `.ape`, `.wv`, `.alac`, `.mpc`, `.dsf`, `.dff` (customizable via `--ext`).
- **Legacy MP3 player friendly**:
  - Relative paths by default so playlists keep working on SD cards and DAPs.
  - Configurable POSIX (`/`) or Windows (`\`) path separators.
  - Optional CRLF (`\r\n`) line endings and legacy encodings (`latin-1`, `cp1252`, `utf-8-sig`).
  - Automatically skips hidden files and macOS AppleDouble (`._*`) junk files.
- **Natural track sorting** (`Track 2.mp3` comes before `Track 10.mp3`).
- **Optional Extended M3U (`#EXTM3U` / `#EXTINF`)** — uses `mutagen` when installed for track durations and `Artist - Title` tags.
- **Optional automatic album cover fetching** (`--fetch-covers`) — searches **MusicBrainz / Cover Art Archive** with an **iTunes Search API** fallback and saves `cover.jpg` / `folder.jpg` into each album folder (skipping existing covers, zero extra dependencies).
- **Dry-run preview**, **skip existing**, **custom delimiter**, **custom output directory**, and optional **recursive subfolder playlists**.

## Installation

### Core & CLI only (zero dependencies)

```bash
pip install folder2m3u
```

### With PySide6 GUI

```bash
pip install "folder2m3u[gui]"
```

### With GUI + audio tag metadata (`mutagen`)

```bash
pip install "folder2m3u[gui,metadata]"
```

### Development

```bash
pip install -e ".[dev,gui]"
```

## CLI Usage

Run directly inside your music folder:

```bash
folder2m3u
```

Or pass a path and options:

```bash
# Basic recursive scan
folder2m3u /path/to/Music

# Preview without writing files
folder2m3u /path/to/Music --dry-run --verbose

# Save all playlists in a separate folder with CRLF and Windows separators
folder2m3u /path/to/Music -o /path/to/Playlists --windows-paths --crlf

# Extended M3U8 with custom delimiter
folder2m3u /path/to/Music --format m3u8 --extended --delimiter " — "

# Only include MP3 and FLAC files, skip already existing playlists
folder2m3u /path/to/Music --ext mp3,flac --skip-existing

# Include tracks from subfolders inside parent playlists
folder2m3u /path/to/Music --include-subfolders

# Also download missing album covers (cover.jpg by default, or folder.jpg)
folder2m3u /path/to/Music --fetch-covers --cover-name folder.jpg
```

You can also run via Python module:

```bash
python -m folder2m3u /path/to/Music
python -m folder2m3u --gui
```

## GUI Usage

Launch the desktop app:

```bash
folder2m3u-gui
```

- Drag and drop a music folder anywhere onto the window (or click **Browse…**).
- Adjust naming delimiter, format (`.m3u` / `.m3u8`), encoding, path separators, line endings, sorting, and flags.
- Click **Generate Playlists** (enable **Dry run** to preview without touching disk).
- Follow progress in real time, filter the generated list, inspect each playlist's exact content in the preview pane, copy content to the clipboard, or open the output folder/file directly.

## Tips for Legacy MP3 Players

- Keep **relative paths** enabled (default) and save playlists in the root music folder on the player/SD card.
- If your player or car stereo fails to read playlists, try `--windows-paths --crlf` and/or `--encoding latin-1` (or `cp1252`).
- Keep **ignore hidden & `._*` files** enabled if you copy music from macOS.

## Development & Tests

```bash
# Lint & format check
ruff check .
ruff format --check .

# Run core & CLI tests
pytest tests/test_core.py tests/test_cli.py

# Run offscreen GUI smoke test
QT_QPA_PLATFORM=offscreen pytest tests/test_gui.py
```

## License

[MIT](LICENSE) © 2026 Vicente Mataix Ferrándiz
