"""Enhanced Textual TUI wired to aether.core engines."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from rich.segment import Segment
from rich.style import Style
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical
from textual.message import Message
from textual.reactive import reactive
from textual.screen import Screen
from textual.strip import Strip
from textual.widget import Widget
from textual.widgets import (
    Button,
    Checkbox,
    DataTable,
    Footer,
    Header,
    Input,
    Label,
    Log,
    ProgressBar,
    Select,
    Static,
)

from aether.core.clipboard import read_clipboard_text
from aether.core.engine import ArchivistEngine, WatchdogEngine
from aether.core.history import compute_mission_metrics, load_mission_history
from aether.core.models import (
    STATUS_MAP,
    THEMES,
    AppSettings,
    normalize_spotify_url,
)
from aether.core.paths import get_app_data_dir, open_directory, resolve_library_dir
from aether.core.search import parse_duration
from aether.core.settings import SettingsManager


def _make_ratio_bar(
    complete: int, no_match: int, failed: int, total: int, width: int = 38
) -> Text:
    """ASCII proportion bar for StatsScreen."""
    if total == 0:
        return Text("─" * width, style="dim")
    c_w = int((complete / total) * width)
    n_w = int((no_match / total) * width)
    f_w = max(width - c_w - n_w, 0)
    bar = Text()
    bar.append("█" * c_w, style="bright_green")
    bar.append("▓" * n_w, style="yellow")
    bar.append("░" * f_w, style="red")
    return bar


def render_status_badge(status: str) -> Text:
    """Fixed-width status badging with architect aesthetics."""
    badge_data = STATUS_MAP.get(status, ("[ ???? ]", "white"))
    label, color = badge_data
    return Text.assemble(("■ ", color), (f"{label:<12}", f"bold {color}"))


class MiniSparkline(Widget):
    """Throughput monitor using Rich Segment API."""

    DEFAULT_CSS = "MiniSparkline { height: 1; width: 24; }"

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._buckets: list[int] = []

    def set_buckets(self, buckets: list[int]) -> None:
        self._buckets = list(buckets)
        self.refresh()

    def push_event(self) -> None:
        if not self._buckets:
            self._buckets = [0] * 24
        self._buckets[-1] += 1
        self.refresh()

    def render_line(self, y: int) -> Strip:
        if y != 0:
            return Strip.blank(self.size.width)
        width = self.size.width
        if not self._buckets or max(self._buckets) == 0:
            return Strip([Segment("▬" * width, Style(color="#333333"))])
        buckets = self._buckets[-width:]
        if len(buckets) < width:
            buckets = [0] * (width - len(buckets)) + buckets
        mx = max(buckets) or 1
        blocks = " ▂▃▄▅▆▇█"
        segments = []
        for v in buckets:
            bi = int((v / mx) * (len(blocks) - 1))
            color = "bright_green" if bi > 4 else "green"
            segments.append(Segment(blocks[bi], Style(color=color)))
        return Strip(segments)


class TrackUpdate(Message):
    """Event vector for track status synchronization."""

    def __init__(self, index: int, status: str, color: str = "white") -> None:
        self.index = index
        self.status = status
        self.color = color
        super().__init__()


class ResolveFailed(Message):
    """Request user input to resolve an ambiguous match."""

    def __init__(
        self,
        request_id: str,
        index: int,
        artist: str,
        title: str,
        candidates: list[dict],
    ) -> None:
        self.request_id = request_id
        self.index = index
        self.artist = artist
        self.title = title
        self.candidates = candidates
        super().__init__()


def _find_gui_executable() -> Path | None:
    """Locate AetherArchivist.exe alongside the script or frozen engine."""
    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        exe_parent = Path(sys.executable).resolve().parent
        candidates.append(exe_parent / "AetherArchivist.exe")
        candidates.append(exe_parent.parent / "AetherArchivist.exe")
    else:
        repo_root = Path(__file__).resolve().parents[2]
        candidates.append(repo_root / "AetherArchivist.exe")
        candidates.append(repo_root / "dist" / "release" / "AetherArchivist.exe")
    for c in candidates:
        if c.exists():
            return c
    on_path = shutil.which("AetherArchivist.exe")
    return Path(on_path) if on_path else None


class Launchpad(Screen):
    """The High-Fidelity Command Interface."""

    BINDINGS = [
        Binding("h", "mission_history", "History Archive"),
        Binding("g", "launch_gui", "Launch GUI"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        yield Container(
            Static("==================================================", id="title-line-1"),
            Static("      AETHER AUDIO ARCHIVIST PRO // M. BUBB       ", id="title-line-2"),
            Static("==================================================", id="title-line-3"),
            Label("SPOTIFY PLAYLIST / ALBUM SOURCE (URL):"),
            Horizontal(
                Input(
                    value=self.app.default_url,
                    placeholder="https://open.spotify.com/playlist/... or /album/...",
                    id="url-input",
                ),
                Button("PASTE", variant="warning", id="paste-btn"),
                id="url-row",
            ),
            Horizontal(
                Vertical(
                    Label("COLLECTION ALIAS (Library):"),
                    Input(value=self.app.default_library, id="library-input"),
                    id="col-lib",
                ),
                Vertical(
                    Label("CONCURRENCY THREADS:"),
                    Input(value=str(self.app.default_threads), id="threads-input"),
                    id="col-threads",
                ),
                id="row-lib-threads",
            ),
            Horizontal(
                Vertical(
                    Label("ENGINE:"),
                    Select(
                        [("CPU (STANDARD)", "cpu"), ("GPU (NVIDIA CUDA)", "gpu")],
                        value=self.app.default_engine,
                        id="engine-select",
                    ),
                ),
                Vertical(
                    Label("VISUAL THEME:"),
                    Select(
                        [
                            ("WINDOWS 2000 (CLASSIC)", "win2k"),
                            ("MATRIX (GREEN)", "matrix"),
                            ("CYBERPUNK (NEON)", "cyberpunk"),
                            ("MOLTEN (RED)", "molten"),
                        ],
                        value=self.app.visual_theme,
                        id="theme-select",
                    ),
                ),
                id="row-engine-theme",
            ),
            Horizontal(
                Vertical(
                    Label("AUDIO FORMAT:"),
                    Select(
                        [("MP3", "mp3"), ("M4A", "m4a"), ("FLAC", "flac")],
                        value=self.app.default_format,
                        id="format-select",
                    ),
                ),
                Vertical(
                    Label("MP3 QUALITY:"),
                    Select(
                        [("320 kbps CBR", "320"), ("V0 (~245 kbps)", "0"), ("192 kbps CBR", "192")],
                        value=self.app.default_quality,
                        id="quality-select",
                    ),
                ),
                id="row-fmt-qual",
            ),
            Label("OUTPUT DIRECTORY (Optional override):"),
            Input(
                value=self.app.default_output_dir,
                placeholder="Default: Audio_Libraries/",
                id="output-dir-input",
            ),
            Checkbox(
                "Include Spotify recommended tracks",
                value=self.app.default_include_recommended,
                id="include-rec-chk",
            ),
            Horizontal(
                Button("INITIALIZE MISSION", variant="success", id="init-btn"),
                Button("WATCHDOG MODE", variant="error", id="watchdog-btn"),
                Button("LAUNCH GUI", variant="primary", id="gui-btn"),
                id="launch-btns",
            ),
            Label("[dim][H] HISTORY  |  [G] GUI  |  WATCHDOG: Auto-detect clipboard URLs[/]"),
            id="launchpad-box",
        )
        yield Footer()

    def _collect_config(self) -> dict[str, Any]:
        url = self.query_one("#url-input").value.strip()
        threads_raw = self.query_one("#threads-input").value
        engine = str(self.query_one("#engine-select").value)
        library = self.query_one("#library-input").value.strip() or "Aether_Archive"
        theme = str(self.query_one("#theme-select").value)
        audio_format = str(self.query_one("#format-select").value)
        audio_quality = str(self.query_one("#quality-select").value)
        output_dir = self.query_one("#output-dir-input").value.strip()
        include_rec = bool(self.query_one("#include-rec-chk").value)

        try:
            threads = max(1, min(64, int(threads_raw)))
        except ValueError:
            threads = 16

        self.app.visual_theme = theme
        self.app.save_preferences(
            {
                "visual_theme": theme,
                "library": library,
                "threads": threads,
                "engine": engine,
                "audio_format": audio_format,
                "audio_quality": audio_quality,
                "output_dir": output_dir,
                "include_recommended": include_rec,
            }
        )
        return {
            "url": url,
            "library": library,
            "threads": threads,
            "engine": engine,
            "audio_format": audio_format,
            "audio_quality": audio_quality,
            "output_dir": output_dir,
            "include_recommended": include_rec,
        }

    def action_mission_history(self) -> None:
        self.app.push_screen(MissionHistoryScreen())

    @on(Button.Pressed, "#gui-btn")
    def action_launch_gui(self) -> None:
        gui_exe = _find_gui_executable()
        if gui_exe is None:
            self.app.notify(
                "AetherArchivist.exe not found next to script. Run build_exe.ps1 on Windows.",
                severity="warning",
            )
            return
        cfg = self._collect_config()
        args = [
            str(gui_exe),
            "--gui",
            "--library",
            cfg["library"],
            "--threads",
            str(cfg["threads"]),
            "--engine",
            cfg["engine"],
            "--theme",
            self.app.visual_theme,
            "--format",
            cfg["audio_format"],
            "--quality",
            cfg["audio_quality"],
        ]
        if cfg["url"]:
            args.extend(["--url", cfg["url"]])
        if cfg["output_dir"]:
            args.extend(["--output-dir", cfg["output_dir"]])
        if cfg["include_recommended"]:
            args.append("--include-recommended")
        try:
            subprocess.Popen(args)
            self.app.notify("Launched native WPF GUI", severity="information")
        except Exception as exc:
            self.app.notify(f"Failed to launch GUI: {exc}", severity="error")

    @on(Select.Changed, "#theme-select")
    def update_theme_preview(self, event: Select.Changed) -> None:
        self.app.visual_theme = str(event.value)

    @on(Button.Pressed, "#paste-btn")
    @work
    async def paste_clipboard(self) -> None:
        """Asynchronously read system clipboard and populate the URL input."""
        try:
            clip = await read_clipboard_text()
            if clip:
                self.query_one("#url-input").value = clip
                self.app.notify("Clipboard pasted", severity="information")
            else:
                self.app.notify("Clipboard is empty", severity="warning")
        except Exception:
            self.app.notify("Failed to read clipboard", severity="error")

    @on(Button.Pressed, "#init-btn")
    def start_archivist(self) -> None:
        url = self.query_one("#url-input").value
        threads_raw = self.query_one("#threads-input").value
        engine = str(self.query_one("#engine-select").value)
        library = self.query_one("#library-input").value
        theme = str(self.query_one("#theme-select").value)
        self.app.visual_theme = theme

        if not url:
            self.app.notify("CRITICAL: SOURCE URL MISSING", severity="error")
            return

        canonical = normalize_spotify_url(url)
        if not canonical:
            self.app.notify("ERROR: Must be a Spotify PLAYLIST or ALBUM URL", severity="error")
            return

        try:
            thread_count = max(1, min(64, int(threads_raw)))
        except ValueError:
            thread_count = 16

        audio_format = "mp3"
        audio_quality = "320"
        output_dir = ""
        include_rec = False
        try:
            audio_format = str(self.query_one("#format-select").value)
            audio_quality = str(self.query_one("#quality-select").value)
            output_dir = self.query_one("#output-dir-input").value.strip()
            include_rec = bool(self.query_one("#include-rec-chk").value)
        except Exception:
            pass

        self.app.push_screen(
            Archivist(
                canonical,
                library,
                thread_count,
                engine,
                audio_format=audio_format,
                audio_quality=audio_quality,
                output_dir=output_dir,
                include_recommended=include_rec,
            )
        )

    @on(Button.Pressed, "#watchdog-btn")
    def start_watchdog(self) -> None:
        cfg = self._collect_config()
        self.app.push_screen(
            WatchdogScreen(
                cfg["library"],
                cfg["threads"],
                cfg["engine"],
                audio_format=cfg["audio_format"],
                audio_quality=cfg["audio_quality"],
                output_dir=cfg["output_dir"],
                include_recommended=cfg["include_recommended"],
            )
        )


class WatchdogScreen(Screen):
    """Clipboard Watchdog backed by WatchdogEngine."""

    BINDINGS = [
        Binding("escape", "stop_watchdog", "Stop Watchdog"),
        Binding("p", "preview_selected", "Preview Playlist"),
        Binding("s", "start_selected", "Start Selected"),
        Binding("d", "remove_selected", "Remove Selected"),
    ]

    def __init__(
        self,
        library: str = "Aether_Archive",
        threads: int = 16,
        engine: str = "cpu",
        audio_format: str = "mp3",
        audio_quality: str = "320",
        output_dir: str = "",
        include_recommended: bool = False,
    ):
        super().__init__()
        self.library = library
        self.threads = threads
        self.engine = engine
        self.audio_format = audio_format
        self.audio_quality = audio_quality
        self.output_dir = output_dir
        self.include_recommended = include_recommended
        self._wd_engine = WatchdogEngine(on_event=self._on_wd_event)
        self._active_idx: int = -1

    def compose(self) -> ComposeResult:
        yield Header()
        yield Container(
            Static("=" * 56, id="wd-line-1"),
            Static("    WATCHDOG MODE // CLIPBOARD URL COLLECTOR    ", id="wd-line-2"),
            Static("=" * 56, id="wd-line-3"),
            Label("[bold]STATUS:[/] [bold ansi_bright_green]INITIALIZING[/]", id="wd-status"),
            Label("PLAYLISTS: 0  |  TOTAL TRACKS: 0  |  PROCESSED: 0", id="wd-counts"),
            DataTable(id="wd-table"),
            Log(id="wd-log", highlight=True),
            Horizontal(
                Button("PROCESS ALL", variant="success", id="wd-go-btn"),
                Button("CLEAR LIST", variant="warning", id="wd-clear-btn"),
                Button("BACK", variant="error", id="wd-back-btn"),
                id="wd-btn-row",
            ),
            Label("[dim]ENTER/P=Preview  |  S=Start  |  D=Remove  |  ESC=Back[/]", id="wd-hint"),
            id="watchdog-box",
        )
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#wd-table", DataTable)
        table.add_column("#", width=4, key="idx")
        table.add_column("PLAYLIST", key="name")
        table.add_column("TRACKS", width=8, key="tracks")
        table.add_column("STATUS", width=14, key="status")
        table.cursor_type = "row"
        self._wd_log(
            f"Library: {self.library}  |  Threads: {self.threads}  |  Engine: {self.engine.upper()}"
        )
        self._start_engine()

    @work
    async def _start_engine(self) -> None:
        await self._wd_engine.start(scan_history_first=True)

    async def _on_wd_event(self, event: str, data: dict[str, Any]) -> None:
        try:
            if event == "log":
                self._wd_log(data.get("message", ""))
            elif event == "watchdog_status":
                self.query_one("#wd-status").update(
                    f"[bold]STATUS:[/] [bold ansi_bright_green]{data.get('state', '')}[/]"
                )
                self.query_one("#wd-counts").update(
                    f"PLAYLISTS: {data.get('playlist_count', 0)}  |  "
                    f"TOTAL TRACKS: {data.get('total_tracks', 0)}  |  "
                    f"PROCESSED: {data.get('processed', 0)}"
                )
            elif event == "watchdog_playlist_added":
                entry = data["entry"]
                idx = entry["index"]
                table = self.query_one("#wd-table", DataTable)
                table.add_row(str(idx + 1), entry["name"], "...", entry["status"], key=str(idx))
            elif event == "watchdog_playlist_updated":
                idx = data["index"]
                entry = data["entry"]
                table = self.query_one("#wd-table", DataTable)
                table.update_cell(str(idx), "name", entry.get("name", "")[:60])
                table.update_cell(str(idx), "tracks", str(entry.get("track_count", 0)))
                table.update_cell(str(idx), "status", entry.get("status", ""))
            elif event == "watchdog_playlist_removed":
                table = self.query_one("#wd-table", DataTable)
                table.remove_row(str(data["index"]))
            elif event == "watchdog_cleared":
                self.query_one("#wd-table", DataTable).clear()
        except Exception:
            pass

    def _wd_log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        try:
            self.query_one("#wd-log", Log).write_line(f"[{ts}] {msg}")
        except Exception:
            pass

    def _get_highlighted_idx(self) -> int:
        table = self.query_one("#wd-table", DataTable)
        try:
            row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
            return int(str(row_key.value if hasattr(row_key, "value") else row_key))
        except Exception:
            return -1

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        self.action_preview_selected()

    def action_preview_selected(self) -> None:
        idx = self._get_highlighted_idx()
        entry = self._wd_engine.get_entry(idx)
        if not entry:
            return
        if not entry.get("tracks"):
            self.app.notify("Still scanning or no tracks found", severity="warning")
            return
        self._active_idx = idx
        self.app.push_screen(
            PlaylistPreviewScreen(
                idx,
                entry,
                self.library,
                self.threads,
                self.engine,
                audio_format=self.audio_format,
                audio_quality=self.audio_quality,
                output_dir=self.output_dir,
                include_recommended=self.include_recommended,
            )
        )

    def action_start_selected(self) -> None:
        idx = self._get_highlighted_idx()
        entry = self._wd_engine.get_entry(idx)
        if not entry:
            return
        if entry["status"] not in ("QUEUED", "SCAN FAIL", "CANCELLED"):
            self.app.notify(f"Cannot start: status is {entry['status']}", severity="warning")
            return
        self._launch_playlist(idx)

    def _launch_playlist(self, idx: int) -> None:
        entry = self._wd_engine.get_entry(idx)
        if not entry:
            return
        self._active_idx = idx
        asyncio.create_task(self._wd_engine.mark_processing(idx))
        pre_tracks = entry.get("tracks") or None
        self.app.push_screen(
            Archivist(
                entry["url"],
                self.library,
                self.threads,
                self.engine,
                audio_format=self.audio_format,
                audio_quality=self.audio_quality,
                output_dir=self.output_dir,
                include_recommended=self.include_recommended,
                auto_ingest=True,
                pre_tracks=pre_tracks,
                on_finish=lambda status: self._handle_mission_done(idx, status),
            )
        )

    def _handle_mission_done(self, idx: int, status: str) -> None:
        asyncio.create_task(self._wd_engine.mark_finished(idx, status))
        self._active_idx = -1

    @on(Button.Pressed, "#wd-go-btn")
    def action_process_all(self) -> None:
        if self._wd_engine.is_processing_all:
            self.app.notify("Already processing queue", severity="warning")
            return
        next_idx = self._wd_engine.next_queued_index()
        if next_idx is None:
            self.app.notify("No playlists queued to process", severity="warning")
            return
        self._wd_engine.is_processing_all = True
        self._launch_playlist(next_idx)

    def on_screen_resume(self) -> None:
        if self._active_idx >= 0:
            entry = self._wd_engine.get_entry(self._active_idx)
            if entry and entry["status"] == "PROCESSING":
                asyncio.create_task(self._wd_engine.mark_finished(self._active_idx, "DONE"))
            self._active_idx = -1
        if self._wd_engine.is_processing_all:
            next_idx = self._wd_engine.next_queued_index()
            if next_idx is not None:
                self.call_later(lambda: self._launch_playlist(next_idx))
            else:
                self._wd_engine.is_processing_all = False
                self._wd_log("ALL PLAYLISTS PROCESSED.")

    @on(Button.Pressed, "#wd-clear-btn")
    @work
    async def clear_list(self) -> None:
        ok = await self._wd_engine.clear()
        if not ok:
            self.app.notify("Cannot clear while processing", severity="warning")

    @work
    async def action_remove_selected(self) -> None:
        idx = self._get_highlighted_idx()
        await self._wd_engine.remove(idx)

    @on(Button.Pressed, "#wd-back-btn")
    def action_stop_watchdog(self) -> None:
        asyncio.create_task(self._wd_engine.stop())
        self.app.pop_screen()


class PlaylistPreviewScreen(Screen):
    """Preview and select tracks within a playlist before starting download."""

    BINDINGS = [
        Binding("space", "toggle_track", "Toggle Track"),
        Binding("a", "select_all_tracks", "Select All"),
        Binding("n", "deselect_all_tracks", "Deselect All"),
        Binding("enter", "start_playlist", "Start Download"),
        Binding("escape", "go_back", "Back to Watchdog"),
    ]

    def __init__(
        self,
        wd_idx: int,
        entry: dict,
        library: str,
        threads: int,
        engine: str,
        audio_format: str = "mp3",
        audio_quality: str = "320",
        output_dir: str = "",
        include_recommended: bool = False,
    ):
        super().__init__()
        self.wd_idx = wd_idx
        self.entry = entry
        self.library = library
        self.threads = threads
        self.engine = engine
        self.audio_format = audio_format
        self.audio_quality = audio_quality
        self.output_dir = output_dir
        self.include_recommended = include_recommended
        self.track_selection: list[bool] = [True] * len(entry.get("tracks", []))

    def compose(self) -> ComposeResult:
        yield Header()
        yield Container(
            Static("=" * 56, id="pp-line-1"),
            Static("     PLAYLIST PREVIEW // TRACK SELECTION     ", id="pp-line-2"),
            Static("=" * 56, id="pp-line-3"),
            Label(f"[bold]{self.entry['url'][:70]}[/]", id="pp-url"),
            Label(
                f"TRACKS: {len(self.entry.get('tracks', []))}  |  SELECTED: {sum(self.track_selection)}",
                id="pp-counts",
            ),
            DataTable(id="pp-table"),
            Horizontal(
                Button("START DOWNLOAD", variant="success", id="pp-start-btn"),
                Button("SELECT ALL", variant="primary", id="pp-selall-btn"),
                Button("DESELECT ALL", variant="warning", id="pp-deselall-btn"),
                Button("BACK", variant="error", id="pp-back-btn"),
                id="pp-btn-row",
            ),
            Label(
                "[dim]SPACE=Toggle  |  A=Select All  |  N=Deselect All  |  ENTER=Start  |  ESC=Back[/]",
                id="pp-hint",
            ),
            id="preview-box",
        )
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#pp-table", DataTable)
        table.add_column("SEL", width=5, key="sel")
        table.add_column("#", width=4, key="idx")
        table.add_column("ARTIST", key="artist")
        table.add_column("TITLE", key="title")
        table.add_column("DUR", width=6, key="dur")
        table.cursor_type = "row"

        for i, track in enumerate(self.entry.get("tracks", [])):
            table.add_row(
                "[X]",
                str(i + 1),
                track.get("artist", "?")[:25],
                track.get("title", "?")[:35],
                track.get("duration", "?"),
                key=str(i),
            )

    def _update_selection_count(self) -> None:
        try:
            self.query_one("#pp-counts").update(
                f"TRACKS: {len(self.track_selection)}  |  SELECTED: {sum(self.track_selection)}"
            )
        except Exception:
            pass

    def action_toggle_track(self) -> None:
        table = self.query_one("#pp-table", DataTable)
        try:
            row_key, _ = table.coordinate_to_cell_key(table.cursor_coordinate)
            idx = int(str(row_key.value if hasattr(row_key, "value") else row_key))
            self.track_selection[idx] = not self.track_selection[idx]
            val = "[X]" if self.track_selection[idx] else "[ ]"
            table.update_cell(str(idx), "sel", val)
            self._update_selection_count()
        except Exception:
            pass

    @on(Button.Pressed, "#pp-selall-btn")
    def action_select_all_tracks(self) -> None:
        table = self.query_one("#pp-table", DataTable)
        for i in range(len(self.track_selection)):
            self.track_selection[i] = True
            try:
                table.update_cell(str(i), "sel", "[X]")
            except Exception:
                pass
        self._update_selection_count()

    @on(Button.Pressed, "#pp-deselall-btn")
    def action_deselect_all_tracks(self) -> None:
        table = self.query_one("#pp-table", DataTable)
        for i in range(len(self.track_selection)):
            self.track_selection[i] = False
            try:
                table.update_cell(str(i), "sel", "[ ]")
            except Exception:
                pass
        self._update_selection_count()

    @on(Button.Pressed, "#pp-start-btn")
    def action_start_playlist(self) -> None:
        if not any(self.track_selection):
            self.app.notify("No tracks selected", severity="warning")
            return
        pre_tracks = []
        for i, track in enumerate(self.entry.get("tracks", [])):
            t = dict(track)
            t["selected"] = self.track_selection[i]
            pre_tracks.append(t)
        self.entry["status"] = "PROCESSING"
        self.app.pop_screen()
        self.app.push_screen(
            Archivist(
                self.entry["url"],
                self.library,
                self.threads,
                self.engine,
                audio_format=self.audio_format,
                audio_quality=self.audio_quality,
                output_dir=self.output_dir,
                include_recommended=self.include_recommended,
                auto_ingest=True,
                pre_tracks=pre_tracks,
            )
        )

    @on(Button.Pressed, "#pp-back-btn")
    def action_go_back(self) -> None:
        self.app.pop_screen()


class Archivist(Screen):
    """The Operational Command Center backed by ArchivistEngine."""

    BINDINGS = [
        Binding("space", "toggle_select", "Toggle Selected"),
        Binding("a", "select_all", "Select Global All"),
        Binding("n", "select_none", "Deselect All"),
        Binding("s", "toggle_autoscroll", "Toggle Auto-Scroll"),
        Binding("enter", "start_ingest", "COMMENCE INGESTION"),
        Binding("escape", "go_back", "Back"),
    ]

    auto_scroll = reactive(True)

    def __init__(
        self,
        url: str = "",
        library: str = "Aether_Archive",
        threads: int = 16,
        engine: str = "cpu",
        audio_format: str = "mp3",
        audio_quality: str = "320",
        output_dir: str = "",
        include_recommended: bool = False,
        auto_ingest: bool = False,
        pre_tracks: list[dict] | None = None,
        on_finish=None,
    ):
        super().__init__()
        self.url = normalize_spotify_url(url) or url.strip()
        self.library = library
        self.threads = threads
        self.engine_mode = engine
        self.audio_format = audio_format
        self.audio_quality = audio_quality
        self.output_dir = output_dir
        self.include_recommended = include_recommended
        self.auto_ingest = auto_ingest
        self.pre_tracks = pre_tracks
        self._on_finish = on_finish
        self.col_keys: dict[str, Any] = {}
        self.target_dir = resolve_library_dir(library, output_root=output_dir or None)
        self.core = ArchivistEngine(
            url=self.url,
            library=library,
            threads=threads,
            engine=engine,
            audio_format=audio_format,
            audio_quality=audio_quality,
            output_root=output_dir or None,
            include_recommended=include_recommended,
            auto_open_folder=True,
            auto_ingest=auto_ingest,
            pre_tracks=pre_tracks,
            on_event=self._on_engine_event,
        )

    @staticmethod
    def parse_duration(d_str: Any) -> int:
        return parse_duration(d_str)

    def compose(self) -> ComposeResult:
        yield Header()
        with Container(id="main-container"):
            with Vertical(id="table-container"):
                yield DataTable(id="data-table")
                yield ProgressBar(id="ingest-progress", total=100, show_eta=True)
            yield Log(id="hacker-log", highlight=True)
        with Horizontal(id="action-bar"):
            yield Label("HARVEST: 0.0s", id="harvest-timer")
            yield Label("INGEST: 0.0s", id="ingest-timer")
            yield Label("SIZE: 0.00 MB", id="total-size-label")
            yield Label("RATE: 0/min", id="rate-label")
            yield MiniSparkline(id="sparkline")
            yield Label("[ ↓ LIVE ]", id="scroll-indicator")
            yield Button("GO (INGEST)", id="go-btn", variant="success")
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        self.col_keys["SEL"] = table.add_column("SEL", width=5)
        self.col_keys["STATUS"] = table.add_column("STATUS", width=16)
        self.col_keys["ARTIST"] = table.add_column("ARTIST")
        self.col_keys["TITLE"] = table.add_column("TITLE")
        self.col_keys["DUR"] = table.add_column("DUR", width=7)
        self.col_keys["SPEED"] = table.add_column("SPEED", width=9)
        table.cursor_type = "row"
        self.log_kernel("SYSTEM INITIALIZED. WELCOME, ARCHITECT BUBB.")
        self._start_harvest()

    @work
    async def _start_harvest(self) -> None:
        await self.core.start_harvest()

    async def _on_engine_event(self, event: str, data: dict[str, Any]) -> None:
        try:
            if event == "log":
                self.log_kernel(data.get("message", ""))
            elif event == "track_added":
                idx = data["index"]
                t = data["track"]
                sel_val = "[bold green][X][/]" if t.get("selected", True) else "[ ]"
                self.query_one(DataTable).add_row(
                    sel_val,
                    render_status_badge(t.get("status", "WAITING FOR PROPAGATION")),
                    t.get("artist", "")[:25],
                    t.get("title", "")[:40],
                    t.get("duration", ""),
                    "",
                    key=str(idx),
                )
            elif event == "track_updated":
                idx = str(data["index"])
                table = self.query_one(DataTable)
                if "status" in data:
                    table.update_cell(
                        idx, self.col_keys["STATUS"], render_status_badge(data["status"])
                    )
                if "selected" in data:
                    val = "[bold green][X][/]" if data["selected"] else "[ ]"
                    table.update_cell(idx, self.col_keys["SEL"], val)
                if "speed_bps" in data:
                    kb = float(data["speed_bps"]) / 1024.0
                    table.update_cell(idx, self.col_keys["SPEED"], f"{kb:.0f}KB/s")
                if "size_bytes" in data:
                    mb = float(data["size_bytes"]) / (1024 * 1024)
                    table.update_cell(idx, self.col_keys["SPEED"], f"{mb:.2f}MB")
            elif event == "telemetry":
                self.query_one("#harvest-timer").update(
                    f"HARVEST: {data.get('harvest_seconds', 0):.1f}s"
                )
                self.query_one("#ingest-timer").update(
                    f"INGEST: {data.get('ingest_seconds', 0):.1f}s"
                )
                size_mb = data.get("total_size_bytes", 0) / (1024 * 1024)
                self.query_one("#total-size-label").update(f"SIZE: {size_mb:.2f} MB")
                self.query_one("#rate-label").update(f"RATE: {data.get('rate_per_min', 0):.1f}/min")
                total = max(1, int(data.get("total", 0)))
                self.query_one(ProgressBar).update(
                    total=total, progress=int(data.get("progress", 0))
                )
                spark = self.query_one(MiniSparkline)
                spark.set_buckets(data.get("sparkline", []))
                indicator = self.query_one("#scroll-indicator")
                if self.auto_scroll:
                    indicator.update("[ ↓ LIVE ]")
                    indicator.styles.color = "ansi_bright_cyan"
                    indicator.styles.text_style = "bold"
                else:
                    indicator.update("[ PAUSED ]")
                    indicator.styles.color = "ansi_default"
                    indicator.styles.text_style = "none"
            elif event == "ambiguity_request":
                self.post_message(
                    ResolveFailed(
                        request_id=data["request_id"],
                        index=data["index"],
                        artist=data.get("artist", ""),
                        title=data.get("title", ""),
                        candidates=data.get("candidates", []),
                    )
                )
            elif event == "mission_complete":
                if self._on_finish:
                    self._on_finish("DONE")
                report = data.get("report", {})
                self.app.push_screen(
                    StatsScreen(
                        report.get("stats", self.core.stats),
                        self.core.track_times,
                        self.core.track_sizes,
                        self.core.ingest_dur,
                        self.core.harvest_dur,
                        self.core.tracks,
                    )
                )
            elif event == "mission_cancelled":
                if self._on_finish:
                    self._on_finish("CANCELLED")
        except Exception:
            pass

    def on_resolve_failed(self, message: ResolveFailed) -> None:
        self.app.push_screen(
            ResolveMatchScreen(
                request_id=message.request_id,
                artist=message.artist,
                title=message.title,
                candidates=message.candidates,
                engine=self.core,
            )
        )

    def log_kernel(self, message: str) -> None:
        try:
            log_widget = self.query_one(Log)
            timestamp = datetime.now().strftime("%H:%M:%S")
            log_widget.write_line(f"[{timestamp}] {message}")
            if self.auto_scroll:
                log_widget.scroll_end(animate=False)
        except Exception:
            pass

    def action_toggle_autoscroll(self) -> None:
        self.auto_scroll = not self.auto_scroll
        self.log_kernel(f"AUTO-SCROLL: {'ENGAGED' if self.auto_scroll else 'DISENGAGED'}")

    @on(Button.Pressed, "#go-btn")
    def start_ingest_btn(self) -> None:
        self.action_start_ingest()

    def action_toggle_select(self) -> None:
        table = self.query_one(DataTable)
        if table.row_count == 0:
            return
        try:
            row_key = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
            idx = int(row_key.value)
            new_state = not self.core.tracks[idx].get("selected", True)
            asyncio.create_task(self.core.set_track_selection([idx], new_state))
        except Exception:
            pass

    def action_select_all(self) -> None:
        asyncio.create_task(self.core.select_all())

    def action_select_none(self) -> None:
        asyncio.create_task(self.core.select_none())

    def action_start_ingest(self) -> None:
        if self.core.is_scraping:
            self.app.notify("WARNING: STILL HARVESTING VECTORS", severity="warning")
            return
        if self.core.is_ingesting:
            self.app.notify("WARNING: INGESTION ALREADY ACTIVE", severity="warning")
            return
        if not any(t.get("selected") for t in self.core.tracks):
            self.app.notify("ERROR: NO VECTORS SELECTED", severity="error")
            return
        asyncio.create_task(self.core.start_ingest())

    @work
    async def action_go_back(self) -> None:
        if self.core.is_scraping or self.core.is_ingesting:
            await self.core.cancel()
        self.app.pop_screen()


class MissionHistoryScreen(Screen):
    """Display of past ingestion operations."""

    BINDINGS = [
        Binding("escape", "app.pop_screen", "Back to Ops Interface"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        yield Container(
            Static("==================================================", id="history-line-1"),
            Static("          GLOBAL MISSION HISTORY ARCHIVE          ", id="history-line-2"),
            Static("==================================================", id="history-line-3"),
            DataTable(id="history-table"),
            id="history-container",
        )
        yield Footer()

    def on_mount(self) -> None:
        table = self.query_one(DataTable)
        table.add_column("DATE", width=20)
        table.add_column("LIBRARY (COLLECTION)")
        table.add_column("SUCCESS")
        table.add_column("MISS")
        table.add_column("FAIL")
        table.add_column("SIZE (MB)", width=10)
        table.cursor_type = "row"

        for entry in load_mission_history():
            ts = str(entry.get("timestamp", "")).replace("T", " ")[:19]
            lib = entry.get("library", "Unknown")
            stats = entry.get("stats", {})
            size_mb = entry.get("total_collection_size_bytes", 0) / (1024 * 1024)
            table.add_row(
                ts,
                lib,
                f"[bold green]{stats.get('complete', 0)}[/]",
                f"[orange1]{stats.get('no_match', 0)}[/]",
                f"[bright_red]{stats.get('failed', 0)}[/]",
                f"{size_mb:.2f}",
            )


class ResolveMatchScreen(Screen):
    """Modal screen to resolve ambiguous track matches without deadlocking."""

    def __init__(
        self,
        request_id: str,
        artist: str,
        title: str,
        candidates: list[dict],
        engine: ArchivistEngine,
    ):
        super().__init__()
        self.request_id = request_id
        self.artist = artist
        self.title = title
        self.candidates = candidates
        self.engine = engine

    def compose(self) -> ComposeResult:
        yield Header()
        with Container(id="resolve-box"):
            yield Static("==================================================", id="resolve-line-1")
            yield Static("           SEARCH RESULT AMBIGUITY DETECTED        ", id="resolve-line-2")
            yield Static("==================================================", id="resolve-line-3")
            yield Label(f"[bold cyan]{self.artist} - {self.title}[/]")
            yield Label("[white]Select which result matches this song:[/]")
            yield Static("", id="spacer-a")

            for i, result in enumerate(self.candidates, 1):
                title = str(result.get("title", "Unknown"))[:56]
                dur = int(result.get("duration", 0) or 0)
                dur_str = f"{dur // 60}:{dur % 60:02d}"
                score = float(result.get("score", 0.0))
                verified = " ✓" if result.get("channel_is_verified") else ""
                channel = str(result.get("channel", ""))[:20]
                yield Button(
                    f"[{i}] {title} ({dur_str}) [{channel}{verified}] ({score:.2f})",
                    id=f"opt-{i}",
                    variant="primary" if i == 1 else "default",
                )

            yield Input(placeholder="Or paste custom YouTube URL...", id="custom-url-input")
            yield Button("USE CUSTOM URL", id="opt-custom", variant="success")
            yield Static("", id="spacer-b")
            yield Button("[0] SKIP (Mark as No Match)", id="opt-0", variant="error")
        yield Footer()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        btn_id = event.button.id or ""
        if btn_id == "opt-custom":
            custom = self.query_one("#custom-url-input").value.strip()
            if not custom:
                self.app.notify("Enter a YouTube URL first", severity="warning")
                return
            self.engine.resolve_ambiguity(self.request_id, choice_index=0, custom_url=custom)
            self.app.pop_screen()
        elif btn_id.startswith("opt-"):
            choice = int(btn_id.split("-")[1])
            self.engine.resolve_ambiguity(self.request_id, choice_index=choice)
            self.app.pop_screen()


class StatsScreen(Screen):
    """The Mission Summary Vanguard."""

    def __init__(
        self,
        stats: dict,
        track_times: dict | None = None,
        track_sizes: dict | None = None,
        ingest_dur: float = 0,
        harvest_dur: float = 0,
        tracks: list | None = None,
    ):
        super().__init__()
        self.stats = stats
        self.track_times = track_times or {}
        self.track_sizes = track_sizes or {}
        self.ingest_dur = ingest_dur
        self.harvest_dur = harvest_dur
        self.tracks = tracks or []

    def _fmt_time(self, seconds: float) -> str:
        if seconds < 60:
            return f"{seconds:.1f}s"
        m, s = divmod(int(seconds), 60)
        if m < 60:
            return f"{m}m {s}s"
        h, m = divmod(m, 60)
        return f"{h}h {m}m {s}s"

    def compose(self) -> ComposeResult:
        m = compute_mission_metrics(
            stats=self.stats,
            track_times=self.track_times,
            track_sizes=self.track_sizes,
            harvest_dur=self.harvest_dur,
            ingest_dur=self.ingest_dur,
            tracks=self.tracks,
        )
        total_mb = m["total_size_bytes"] / (1024 * 1024)
        total_gb = total_mb / 1024.0
        size_display = f"{total_gb:.2f} GB" if total_gb >= 1.0 else f"{total_mb:.2f} MB"
        ratio_bar = _make_ratio_bar(m["complete"], m["no_match"], m["failed"], m["total"], width=44)

        labels = [
            Static("=" * 56, id="stats-line-1"),
            Static("       INGESTION MISSION REPORT: COMPLETE          ", id="stats-line-2"),
            Static("=" * 56, id="stats-line-3"),
            Label(f"TOTAL VECTORS TARGETED:   [bold]{m['total']}[/]"),
            Label(f"SUCCESSFULLY ARCHIVED:    [bold green]{m['complete']}[/]  ({m['success_rate']:.1f}%)"),
            Label(f"NO MATCH FOUND:           [bold yellow]{m['no_match']}[/]"),
            Label(f"SYSTEM FAILURES:          [bold red]{m['failed']}[/]"),
            Static("", id="spacer-1"),
            Label(Text.assemble(("MISSION RATIO:  ", "bold"), ratio_bar)),
            Static("", id="spacer-1b"),
            Static("── TEMPORAL ANALYSIS ──────────────────────────────"),
            Label(f"HARVEST (SCRAPE):          [bold yellow]{self._fmt_time(m['harvest_duration_seconds'])}[/]"),
            Label(f"INGESTION (DOWNLOAD):      [bold cyan]{self._fmt_time(m['ingest_duration_seconds'])}[/]"),
            Label(f"TOTAL MISSION WALL CLOCK:  [bold green]{self._fmt_time(m['combined_duration_seconds'])}[/]"),
            Label(f"AVG TIME PER TRACK:        [bold cyan]{self._fmt_time(m['avg_time_per_song'])}[/]"),
            Label(f"MEDIAN TIME PER TRACK:     [bold cyan]{self._fmt_time(m['median_time_per_song'])}[/]"),
            Label(f"THROUGHPUT:                [bold green]{m['throughput_tracks_per_min']:.1f} tracks/min[/]"),
        ]
        if m["fastest_track"]:
            labels.append(
                Label(
                    f"FASTEST TRACK:             [bold green]{self._fmt_time(m['fastest_time'])}[/]  {m['fastest_track'][:35]}"
                )
            )
        if m["slowest_track"]:
            labels.append(
                Label(
                    f"SLOWEST TRACK:             [bold red]{self._fmt_time(m['slowest_time'])}[/]  {m['slowest_track'][:35]}"
                )
            )
        labels.extend(
            [
                Static("", id="spacer-2"),
                Static("── STORAGE ANALYSIS ──────────────────────────────"),
                Label(f"TOTAL COLLECTION SIZE:     [bold magenta]{size_display}[/]"),
                Label(f"AVG TRACK SIZE:            [bold magenta]{m['avg_size_bytes'] / (1024*1024):.2f} MB[/]"),
                Label(f"MEDIAN TRACK SIZE:         [bold magenta]{m['median_size_bytes'] / (1024*1024):.2f} MB[/]"),
                Label(f"DATA THROUGHPUT:           [bold magenta]{m['data_rate_kbps']:.1f} KB/s[/]"),
            ]
        )
        if m["largest_track"]:
            labels.append(
                Label(
                    f"LARGEST TRACK:             [bold magenta]{m['largest_size_bytes'] / (1024*1024):.2f} MB[/]  {m['largest_track'][:35]}"
                )
            )
        if m["smallest_track"]:
            labels.append(
                Label(
                    f"SMALLEST TRACK:            [bold magenta]{m['smallest_size_bytes'] / (1024*1024):.2f} MB[/]  {m['smallest_track'][:35]}"
                )
            )
        labels.extend(
            [
                Static("", id="spacer-3"),
                Label("[dim]Full report saved to mission_history.json[/]"),
                Button("ACKNOWLEDGMENTS (BACK TO OPS)", variant="primary", id="close-stats-btn"),
            ]
        )
        yield Container(*labels, id="stats-box")

    @on(Button.Pressed, "#close-stats-btn")
    def close_stats(self) -> None:
        self.app.pop_screen()


class AetherApp(App):
    """The High-Agency Ingestion Vanguard."""

    TITLE = "AETHER AUDIO ARCHIVIST PRO // MATTHEW BUBB"
    SUB_TITLE = "SOLO ARCHITECT: MATTHEW BUBB"

    THEMES = THEMES
    visual_theme = reactive("win2k")

    DEFAULT_CSS = """
    Screen {
        background: $bg;
        color: $text;
    }

    Launchpad {
        align: center middle;
    }

    #launchpad-box {
        height: auto;
        width: 84;
        max-height: 96%;
        border: heavy $accent;
        padding: 0 2;
        background: $surface;
        overflow-y: auto;
    }

    Static {
        text-align: center;
        width: 100%;
        color: $accent;
        text-style: bold;
    }

    Label {
        margin-top: 1;
        color: $dim;
        text-style: italic;
    }

    #launchpad-box Label {
        margin-top: 0;
        height: 1;
    }

    Input {
        background: $input_bg;
        color: $text;
        border: solid $accent;
        margin-bottom: 0;
        height: 3;
    }

    #row-lib-threads, #row-engine-theme, #row-fmt-qual {
        height: auto;
        width: 100%;
        margin-top: 1;
    }

    #row-lib-threads Vertical, #row-engine-theme Vertical, #row-fmt-qual Vertical {
        width: 1fr;
        height: auto;
        margin-right: 1;
    }

    #launchpad-box Select {
        height: 3;
    }

    #include-rec-chk {
        height: auto;
        margin-top: 1;
        background: $surface;
        border: none;
    }

    #output-dir-input {
        margin-bottom: 0;
    }

    #init-btn {
        width: 1fr;
        background: $accent;
        color: $accent_text;
        border: solid $accent;
        text-style: bold;
    }

    #url-row {
        height: auto;
        width: 100%;
    }

    #url-row Input {
        width: 1fr;
    }

    #paste-btn {
        width: 12;
        height: 3;
        min-height: 3;
        margin-left: 1;
    }

    #main-container {
        height: 1fr;
    }

    #table-container {
        height: 70%;
        border: solid $accent;
    }

    #data-table {
        height: 1fr;
    }

    #action-bar {
        dock: bottom;
        height: 4;
        background: $surface;
        align: right middle;
        padding: 0 2;
        border-top: solid $dim;
    }

    #harvest-timer, #ingest-timer, #total-size-label, #rate-label {
        color: $accent;
        text-style: bold;
        margin-right: 1;
        width: auto;
    }

    #scroll-indicator {
        margin-right: 1;
        width: 11;
        text-align: center;
        color: $accent;
        text-style: bold;
    }

    #go-btn {
        width: 18;
        height: 3;
        min-height: 3;
        background: $accent;
        color: $accent_text;
        border: none;
        text-style: bold;
    }

    #ingest-progress {
        width: 100%;
        margin-top: 1;
        color: $accent;
    }

    #ingest-progress > .bar--bar {
        color: $bg;
        background: $bg;
    }

    #ingest-progress > .bar--complete {
        background: $accent;
    }

    #hacker-log {
        height: 30%;
        border-top: solid $accent;
        background: $log_bg;
        color: $log_text;
        padding-left: 1;
    }

    DataTable > .datatable--header {
        background: $surface;
        color: $accent;
        text-style: bold;
    }

    #stats-box {
        align: center middle;
        height: auto;
        width: 72;
        max-height: 90%;
        border: thick $accent;
        padding: 1 3;
        background: $bg;
        overflow-y: auto;
    }

    #stats-box Label {
        margin-top: 0;
        width: 100%;
    }

    #close-stats-btn {
        margin-top: 2;
        width: 100%;
    }

    #resolve-box {
        align: center middle;
        height: auto;
        width: 84;
        max-height: 92%;
        border: heavy $accent;
        padding: 1 3;
        background: $surface;
        overflow-y: auto;
    }

    #resolve-line-1, #resolve-line-2, #resolve-line-3 {
        color: $accent;
    }

    #spacer-a, #spacer-b {
        height: 1;
    }

    #history-container {
        padding: 1 3;
        border: solid $accent;
        height: 100%;
        background: $bg;
    }

    #history-table {
        margin-top: 1;
        height: 1fr;
        border: solid $dim;
    }

    #history-line-1, #history-line-2, #history-line-3 {
        color: $accent;
    }

    #launch-btns {
        height: auto;
        width: 100%;
        margin-top: 1;
    }

    #launch-btns Button {
        width: 1fr;
        margin-right: 1;
    }

    #watchdog-box {
        height: 100%;
        padding: 1 3;
        border: solid $accent;
        background: $bg;
    }

    #wd-line-1, #wd-line-2, #wd-line-3 {
        color: $accent;
    }

    #wd-status {
        margin-top: 1;
        color: $accent;
    }

    #wd-counts {
        color: $dim;
        text-style: bold;
    }

    #wd-log {
        height: 1fr;
        border: solid $dim;
        background: $log_bg;
        color: $log_text;
        margin-top: 1;
        padding-left: 1;
    }

    #wd-table {
        height: 40%;
        border: solid $dim;
        margin-top: 1;
    }

    #wd-btn-row {
        height: auto;
        width: 100%;
        margin-top: 1;
    }

    #wd-btn-row Button {
        width: 1fr;
        margin-right: 1;
    }

    #wd-hint, #pp-hint {
        color: $dim;
        margin-top: 1;
    }

    #preview-box {
        height: 1fr;
        padding: 1 3;
        border: solid $accent;
        background: $bg;
        layout: vertical;
    }

    #pp-line-1, #pp-line-2, #pp-line-3 {
        color: $accent;
    }

    #pp-url {
        margin-top: 1;
        color: $accent;
    }

    #pp-counts {
        color: $dim;
        text-style: bold;
    }

    #pp-table {
        max-height: 70%;
        border: solid $dim;
        margin-top: 1;
    }

    #pp-btn-row {
        height: 3;
        width: 100%;
        margin-top: 1;
    }

    #pp-btn-row Button {
        width: 1fr;
        margin-right: 1;
    }
    """

    def get_css_variables(self) -> dict[str, str]:
        variables = super().get_css_variables()
        t = self.THEMES.get(self.visual_theme, self.THEMES["win2k"])
        variables["accent"] = t["accent"]
        variables["bg"] = t["bg"]
        variables["surface"] = t["surface"]
        variables["text"] = t["text"]
        variables["dim"] = t["dim"]
        variables["input_bg"] = t.get("input_bg", t["bg"])
        variables["accent_text"] = t.get("accent_text", t["bg"])
        variables["log_bg"] = t.get("log_bg", t["bg"])
        variables["log_text"] = t.get("log_text", t["text"])
        return variables

    def watch_visual_theme(self) -> None:
        if getattr(self, "_running", False):
            self.update_theme_vars()
            self.save_session_state()

    def __init__(
        self,
        url: str = "",
        library: str | None = None,
        threads: int | None = None,
        engine: str | None = None,
        theme: str | None = None,
        audio_format: str | None = None,
        audio_quality: str | None = None,
        output_dir: str | None = None,
        include_recommended: bool | None = None,
        settings_dir: Path | None = None,
    ):
        super().__init__()
        self.settings_manager = SettingsManager(base_dir=settings_dir or get_app_data_dir())
        loaded = self.settings_manager.load()

        self.default_url = url
        self.default_library = library if library is not None else loaded.library
        self.default_threads = int(threads) if threads is not None else loaded.threads
        self.default_engine = engine if engine in ("cpu", "gpu") else loaded.engine
        self.default_format = audio_format if audio_format in ("mp3", "m4a", "flac") else loaded.audio_format
        self.default_quality = str(audio_quality) if audio_quality in ("320", "0", "192") else loaded.audio_quality
        self.default_output_dir = output_dir if output_dir is not None else loaded.output_dir
        self.default_include_recommended = (
            include_recommended if include_recommended is not None else loaded.include_recommended
        )
        self.visual_theme = theme if theme in self.THEMES else loaded.visual_theme

    def save_preferences(self, patch: dict[str, Any]) -> None:
        try:
            self.settings_manager.update(patch)
        except Exception:
            pass

    def save_session_state(self) -> None:
        """Persist theme preferences into settings.json (backward-compatible API)."""
        self.save_preferences({"visual_theme": self.visual_theme})

    def on_mount(self) -> None:
        self.update_theme_vars()
        self.push_screen(Launchpad())

    def update_theme_vars(self) -> None:
        try:
            self.refresh_css(animate=False)
        except Exception:
            pass
