# Aether Audio Archivist Pro v2

**Architected by Matthew Bubb**

A Spotify-to-Library audio archivist featuring a **native .NET 8 WPF GUI**, a **Textual TUI**, and a **single standalone Windows `.exe`** release (no `.zip`, no `.bat`). It uses Playwright for virtualized Spotify playlist & album metadata harvesting and `yt-dlp` + `ffmpeg` + `mutagen` for high-fidelity audio extraction and tagging.

---

## Screenshots

### Native WPF GUI (Default Mode — Windows Desktop)

> Styled with the built-in Chroma-Shift palettes (`matrix`, `cyberpunk`, `molten`) rendered directly from `MainWindow.xaml` and `ThemePalette.cs`.

#### Launchpad (Matrix Theme)
![WPF GUI Launchpad](docs/screenshots/gui_launchpad.png)

#### Operations & Live Kernel Log (Matrix Theme)
![WPF GUI Operations](docs/screenshots/gui_operations.png)

#### Watchdog Clipboard Queue (Cyberpunk Theme)
![WPF GUI Watchdog](docs/screenshots/gui_watchdog.png)

#### Mission History & Track Breakdown (Matrix Theme)
![WPF GUI Mission History](docs/screenshots/gui_history.png)

---

### Textual Terminal UI (`--tui` Mode)

> Live captures from the refactored Textual TUI (`aether/tui/app.py`).

#### TUI Launchpad (Matrix Theme)
![Textual TUI Launchpad - Matrix](docs/screenshots/tui_launchpad.png)

#### TUI Launchpad (Cyberpunk Theme)
![Textual TUI Launchpad - Cyberpunk](docs/screenshots/tui_cyberpunk.png)

#### TUI Operations & Live Sparkline
![Textual TUI Operations](docs/screenshots/tui_operations.png)

---

## Quick Start (Windows Single EXE)

1. Download **`AetherArchivist.exe`** from the latest [GitHub Release](https://github.com/thebubbsy/Aether_Audio_Archivist_Pro/releases/latest).
2. Double-click **`AetherArchivist.exe`** — **no `.zip` extraction, no `.bat` launcher, and no Python installation required**.
3. On first launch, FFmpeg/FFprobe and Playwright Chromium are automatically downloaded and cached in `%LocalAppData%\AetherArchivist` and `%LocalAppData%\ms-playwright` with live progress shown in the UI.

### Launch Modes

| Mode | Command |
|------|---------|
| **Native WPF GUI (default)** | `AetherArchivist.exe` or `AetherArchivist.exe --gui` |
| **Textual Terminal UI** | `AetherArchivist.exe --tui` |
| **Switch inside GUI** | Click **Launch TUI (Ctrl+T)** or press `Ctrl+T` |
| **Switch inside TUI** | Press `G` or click **LAUNCH GUI** on the Launchpad |
| **Version / Help** | `AetherArchivist.exe --version` / `AetherArchivist.exe --help` |

Both GUI and TUI accept optional prefill flags:

```powershell
AetherArchivist.exe --tui --url "https://open.spotify.com/playlist/..." --library MyLib --threads 16 --engine cpu --theme cyberpunk --format mp3 --quality 320 --output-dir "D:\Music" --include-recommended
```

---

## Key Features

- **Native WPF GUI + Full Textual TUI Parity**
  - **Launchpad:** Spotify playlist & album URL support (auto-strips `/intl-xx/` and `?si=...`), clipboard Paste, Library Name, Output Folder picker (`OpenFolderDialog`), Concurrency Threads slider (`1–64`), Engine (`cpu` / `gpu` CUDA), Format (`mp3` / `m4a` / `flac`), MP3 Quality (`320` / `V0` / `192`), Include Recommended toggle, Auto-Open Folder toggle, and live Chroma-Shift theme selector (`matrix` / `cyberpunk` / `molten`).
  - **Operations (Archivist):** Track checklist (`Select All` / `Deselect All` / per-track toggle), live color-coded status badges, live download speed / final size, progress bar, harvest & ingest timers, throughput rate, live sparkline graph, Cancel with temp-file cleanup, and resizable live kernel log (copy/clear/auto-scroll).
  - **Ambiguity Resolution:** Non-blocking per-request resolution dialog with candidate score, channel, verified badge, duration, views, custom YouTube URL input, and deadlock-free Skip.
  - **Watchdog Mode:** Non-blocking clipboard monitoring, retroactive Windows WinRT clipboard history scan, manual URL add, concurrent background scanning, Playlist Preview & track selection checklist (preserving deselections), Start Selected, Process All, Remove, Clear.
  - **Mission History & Stats Report:** Persistent `mission_history.json` archive with per-mission track breakdown, re-run, open folder, delete entry, and summary stats modal with outcome ratio bar, temporal & storage analysis.
- **Improved Reliability & Core Architecture**
  - Clean modular `aether/` package (`core`, `bridge`, `tui`, `cli`) with zero import-time side effects.
  - Separate `settings.json` (user preferences, auto-migrating legacy `session_state.json` theme) and `session_checkpoint.json` (mission recovery).
  - Collision-free temp files (`tmp_{index}_{id}`), multi-artist channel scoring, full 5-query search fallback, bounded search cache, single-shot mission completion guard, safe writable data dir resolution, and Windows reserved filename sanitization.

---

## Architecture

```text
Aether_Audio_Archivist_Pro/
├── Aether_Audio_Archivist_Pro.py   # Thin entrypoint + backward-compatible re-exports
├── aether/
│   ├── core/                       # UI-agnostic models, paths, settings, bootstrap,
│   │                               # scraper, search, downloader, tagger, history,
│   │                               # clipboard, ArchivistEngine, WatchdogEngine
│   ├── bridge/rpc.py               # NDJSON stdio RPC server for WPF GUI
│   ├── tui/app.py                  # Enhanced Textual TUI (all 7 screens)
│   └── cli.py                      # Unified --gui / --tui / --rpc CLI parser
├── gui/
│   ├── AetherArchivist.sln
│   ├── AetherArchivist.Core/       # Cross-platform .NET 8 DTOs, CLI, themes, locator
│   ├── AetherArchivist.Wpf/        # Native .NET 8 WPF desktop app (embeds AetherEngine.exe)
│   └── AetherArchivist.Core.Tests/ # xUnit unit tests
├── docs/screenshots/               # GUI & TUI screenshots
├── scripts/build_exe.ps1           # Local single-EXE Windows build script
└── tests/                          # Consolidated Python pytest suite
```

---

## Running from Source

### Prerequisites
- Python 3.10+
- FFmpeg (`winget install FFmpeg.FFmpeg` on Windows, `apt install ffmpeg` on Ubuntu)
- .NET 8 SDK (only needed to run/build the WPF GUI from source)

### Setup & Launch TUI

```powershell
git clone https://github.com/thebubbsy/Aether_Audio_Archivist_Pro.git
cd Aether_Audio_Archivist_Pro

python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

# Launch Textual TUI
python Aether_Audio_Archivist_Pro.py --tui
```

### Build Single Standalone `.exe` Locally (Windows)

```powershell
.\scripts\build_exe.ps1
# Output: dist\release\AetherArchivist.exe
```

---

## Testing

```bash
# Python test suite
pytest -v

# .NET Core unit tests
dotnet test gui/AetherArchivist.Core.Tests/AetherArchivist.Core.Tests.csproj -c Release

# Full WPF project compile check (works on Windows and Linux via EnableWindowsTargeting)
dotnet build gui/AetherArchivist.Wpf/AetherArchivist.Wpf.csproj -c Release
```

---

**CREDIT:** Architected and developed by **Matthew Bubb**.
