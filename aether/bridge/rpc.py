"""Newline-delimited JSON (NDJSON) RPC server over stdin/stdout for WPF GUI."""

from __future__ import annotations

import asyncio
import json
import sys
import threading
from pathlib import Path
from typing import Any, TextIO

from aether import __version__
from aether.core.bootstrap import bootstrap_dependencies, get_system_info
from aether.core.engine import ArchivistEngine, WatchdogEngine
from aether.core.history import delete_mission_entry, load_mission_history
from aether.core.paths import get_app_data_dir, open_directory, resolve_library_dir
from aether.core.settings import SettingsManager


class RpcServer:
    """Handles bidirectional NDJSON commands/events between WPF GUI and Python core."""

    def __init__(
        self,
        in_stream: TextIO | None = None,
        out_stream: TextIO | None = None,
        base_dir: Path | None = None,
        auto_check_playwright_launch: bool = False,
    ) -> None:
        self._in = in_stream if in_stream is not None else sys.stdin
        self._out = out_stream if out_stream is not None else sys.stdout
        self._write_lock = threading.Lock()
        self.base_dir = Path(base_dir) if base_dir is not None else get_app_data_dir()
        self.settings_manager = SettingsManager(base_dir=self.base_dir)
        self._auto_check_playwright_launch = auto_check_playwright_launch

        self.mission: ArchivistEngine | None = None
        self._mission_task: asyncio.Task | None = None
        self._active_watchdog_idx: int = -1
        self._watchdog_mission_cfg: dict[str, Any] = {}
        self.watchdog = WatchdogEngine(on_event=self._on_engine_event)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._shutdown_event = asyncio.Event()

    def _emit_raw(self, payload: dict[str, Any]) -> None:
        line = json.dumps(payload, ensure_ascii=False)
        with self._write_lock:
            self._out.write(line + "\n")
            self._out.flush()

    def emit_event(self, event: str, data: dict[str, Any] | None = None) -> None:
        self._emit_raw({"type": "event", "event": event, "data": data or {}})

    def emit_response(
        self,
        req_id: str | int | None,
        ok: bool,
        data: Any = None,
        error: str | None = None,
    ) -> None:
        self._emit_raw(
            {
                "type": "response",
                "id": req_id,
                "ok": ok,
                "data": data,
                "error": error,
            }
        )

    async def _on_engine_event(self, event: str, data: dict[str, Any]) -> None:
        self.emit_event(event, data)
        if event == "mission_complete" and self._active_watchdog_idx >= 0:
            idx = self._active_watchdog_idx
            self._active_watchdog_idx = -1
            await self.watchdog.mark_finished(idx, "DONE")
            if self.watchdog.is_processing_all:
                await self._advance_watchdog_queue()
        elif event == "mission_cancelled" and self._active_watchdog_idx >= 0:
            idx = self._active_watchdog_idx
            self._active_watchdog_idx = -1
            self.watchdog.is_processing_all = False
            await self.watchdog.mark_finished(idx, "CANCELLED")

    async def _advance_watchdog_queue(self) -> None:
        next_idx = self.watchdog.next_queued_index()
        if next_idx is None:
            self.watchdog.is_processing_all = False
            self.emit_event(
                "log",
                {"scope": "watchdog", "message": "ALL QUEUED PLAYLISTS PROCESSED."},
            )
            await self.watchdog._emit_status("COMPLETE")
            return
        await self._launch_watchdog_playlist(
            next_idx,
            selected_indices=None,
            cfg=self._watchdog_mission_cfg,
        )

    async def _launch_watchdog_playlist(
        self,
        index: int,
        selected_indices: list[int] | None,
        cfg: dict[str, Any],
    ) -> dict[str, Any]:
        entry = self.watchdog.get_entry(index)
        if not entry:
            raise ValueError(f"Watchdog playlist #{index} not found")

        await self.watchdog.mark_processing(index)
        self._active_watchdog_idx = index

        tracks = entry.get("tracks") or []
        pre_tracks: list[dict[str, Any]] | None = None
        if tracks:
            sel_set = set(selected_indices) if selected_indices is not None else None
            pre_tracks = []
            for i, track in enumerate(tracks):
                t = dict(track)
                t["selected"] = True if sel_set is None else (i in sel_set)
                pre_tracks.append(t)

        saved = self.settings_manager.load()
        params = {
            "url": entry["url"],
            "library": cfg.get("library") or saved.library,
            "threads": cfg.get("threads") or saved.threads,
            "engine": cfg.get("engine") or saved.engine,
            "audio_format": cfg.get("audio_format") or saved.audio_format,
            "audio_quality": cfg.get("audio_quality") or saved.audio_quality,
            "output_dir": cfg.get("output_dir") if cfg.get("output_dir") is not None else saved.output_dir,
            "include_recommended": bool(cfg.get("include_recommended", saved.include_recommended)),
            "auto_open_folder": bool(cfg.get("auto_open_folder", saved.auto_open_folder)),
            "auto_ingest": True,
            "pre_tracks": pre_tracks,
        }
        return await self._start_mission_harvest(params)

    async def _start_mission_harvest(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.mission is not None and (self.mission.is_scraping or self.mission.is_ingesting):
            await self.mission.cancel()

        saved = self.settings_manager.load()
        url = str(params.get("url") or "").strip()
        if not url:
            raise ValueError("Missing Spotify URL")

        library = str(params.get("library") or saved.library)
        threads = int(params.get("threads") or saved.threads)
        engine = str(params.get("engine") or saved.engine)
        audio_format = str(params.get("audio_format") or saved.audio_format)
        audio_quality = str(params.get("audio_quality") or saved.audio_quality)
        output_dir = str(
            params.get("output_dir") if params.get("output_dir") is not None else saved.output_dir
        )
        include_recommended = bool(params.get("include_recommended", saved.include_recommended))
        auto_open_folder = bool(params.get("auto_open_folder", saved.auto_open_folder))
        auto_ingest = bool(params.get("auto_ingest", False))
        pre_tracks = params.get("pre_tracks")

        self.mission = ArchivistEngine(
            url=url,
            library=library,
            threads=threads,
            engine=engine,
            audio_format=audio_format,
            audio_quality=audio_quality,
            output_root=output_dir or None,
            include_recommended=include_recommended,
            auto_open_folder=auto_open_folder,
            auto_ingest=auto_ingest,
            pre_tracks=pre_tracks,
            on_event=self._on_engine_event,
            base_dir=self.base_dir,
        )
        self._mission_task = asyncio.create_task(self.mission.start_harvest())
        return {
            "url": self.mission.url,
            "library": self.mission.library,
            "target_dir": str(self.mission.target_dir),
        }

    async def handle_command(self, cmd: dict[str, Any]) -> None:
        req_id = cmd.get("id")
        method = str(cmd.get("cmd") or "").strip()
        params = cmd.get("params") or {}

        try:
            if method == "bootstrap":
                install_missing = bool(params.get("install_missing", True))

                def _progress(stage: str, message: str, percent: int | None) -> None:
                    self.emit_event(
                        "bootstrap_progress",
                        {"stage": stage, "message": message, "percent": percent},
                    )

                info = await asyncio.to_thread(
                    bootstrap_dependencies, _progress, install_missing
                )
                self.emit_response(req_id, True, info)

            elif method == "get_system_info":
                info = await asyncio.to_thread(
                    get_system_info, bool(params.get("check_playwright_launch", False))
                )
                self.emit_response(req_id, True, info)

            elif method == "get_settings":
                self.emit_response(req_id, True, self.settings_manager.load().to_dict())

            elif method == "save_settings":
                updated = self.settings_manager.update(params if isinstance(params, dict) else {})
                self.emit_response(req_id, True, updated.to_dict())

            elif method == "get_history":
                entries = await asyncio.to_thread(load_mission_history, self.base_dir)
                self.emit_response(req_id, True, {"entries": entries})

            elif method == "delete_history_entry":
                key = str(params.get("key") or params.get("timestamp") or "")
                deleted = await asyncio.to_thread(delete_mission_entry, key, self.base_dir)
                self.emit_response(req_id, True, {"deleted": deleted})

            elif method == "open_folder":
                raw_path = params.get("path")
                if raw_path:
                    target = Path(str(raw_path))
                else:
                    saved = self.settings_manager.load()
                    lib = str(params.get("library") or saved.library)
                    out_dir = params.get("output_dir")
                    root = out_dir if out_dir is not None else (saved.output_dir or None)
                    target = resolve_library_dir(lib, output_root=root or None)
                opened = await asyncio.to_thread(open_directory, target)
                self.emit_response(req_id, True, {"opened": opened, "path": str(target)})

            elif method == "start_harvest":
                data = await self._start_mission_harvest(params)
                self.emit_response(req_id, True, data)

            elif method == "set_track_selection":
                if self.mission is None:
                    raise ValueError("No active mission")
                indices = [int(i) for i in (params.get("indices") or [])]
                selected = bool(params.get("selected", True))
                await self.mission.set_track_selection(indices, selected)
                self.emit_response(req_id, True, {"updated": len(indices)})

            elif method == "select_all":
                if self.mission is None:
                    raise ValueError("No active mission")
                await self.mission.select_all()
                self.emit_response(req_id, True, {"selected_all": True})

            elif method == "select_none":
                if self.mission is None:
                    raise ValueError("No active mission")
                await self.mission.select_none()
                self.emit_response(req_id, True, {"selected_none": True})

            elif method == "start_ingest":
                if self.mission is None:
                    raise ValueError("No active mission")
                started = await self.mission.start_ingest()
                self.emit_response(req_id, started, {"started": started}, None if started else "Cannot start ingestion")

            elif method == "resolve_ambiguity":
                if self.mission is None:
                    raise ValueError("No active mission")
                request_id = str(params.get("request_id") or "")
                choice_index = int(params.get("choice_index", 0))
                custom_url = params.get("custom_url")
                ok = self.mission.resolve_ambiguity(request_id, choice_index, custom_url)
                self.emit_response(req_id, ok, {"resolved": ok}, None if ok else "Ambiguity request not found")

            elif method == "cancel_mission":
                if self.mission is not None:
                    await self.mission.cancel()
                self.emit_response(req_id, True, {"cancelled": True})

            elif method == "watchdog_start":
                scan_history_first = bool(params.get("scan_history", True))
                asyncio.create_task(self.watchdog.start(scan_history_first=scan_history_first))
                self.emit_response(req_id, True, {"running": True})

            elif method == "watchdog_stop":
                await self.watchdog.stop()
                self.emit_response(req_id, True, {"running": False})

            elif method == "watchdog_scan_history":
                added = await self.watchdog.scan_history()
                self.emit_response(req_id, True, {"added": added})

            elif method == "watchdog_add_url":
                url = str(params.get("url") or "")
                idx = await self.watchdog.add_url(url, source="MANUAL")
                self.emit_response(
                    req_id,
                    idx is not None,
                    {"index": idx},
                    None if idx is not None else "Invalid or duplicate Spotify playlist/album URL",
                )

            elif method == "watchdog_remove":
                idx = int(params.get("index", -1))
                ok = await self.watchdog.remove(idx)
                self.emit_response(req_id, ok, {"removed": ok}, None if ok else "Cannot remove entry")

            elif method == "watchdog_clear":
                ok = await self.watchdog.clear()
                self.emit_response(req_id, ok, {"cleared": ok}, None if ok else "Cannot clear while processing")

            elif method == "watchdog_start_playlist":
                idx = int(params.get("index", -1))
                sel_indices = params.get("selected_indices")
                cfg = params.get("config") if isinstance(params.get("config"), dict) else params
                self._watchdog_mission_cfg = dict(cfg)
                data = await self._launch_watchdog_playlist(idx, sel_indices, cfg)
                self.emit_response(req_id, True, data)

            elif method == "watchdog_process_all":
                cfg = params.get("config") if isinstance(params.get("config"), dict) else params
                self._watchdog_mission_cfg = dict(cfg)
                next_idx = self.watchdog.next_queued_index()
                if next_idx is None:
                    self.emit_response(req_id, False, None, "No playlists queued")
                else:
                    self.watchdog.is_processing_all = True
                    data = await self._launch_watchdog_playlist(next_idx, None, cfg)
                    self.emit_response(req_id, True, data)

            elif method == "shutdown":
                if self.mission is not None:
                    await self.mission.cancel()
                await self.watchdog.stop()
                self.emit_response(req_id, True, {"bye": True})
                self._shutdown_event.set()

            else:
                self.emit_response(req_id, False, None, f"Unknown command: {method}")
        except Exception as exc:
            self.emit_response(req_id, False, None, str(exc))

    async def run(self) -> int:
        self._loop = asyncio.get_running_loop()

        sys_info = await asyncio.to_thread(
            get_system_info, self._auto_check_playwright_launch
        )
        self.emit_event(
            "ready",
            {
                "version": __version__,
                "settings": self.settings_manager.load().to_dict(),
                "system_info": sys_info,
            },
        )

        # Read lines in a daemon thread so Windows pipes work reliably with asyncio
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        loop = self._loop

        def _reader() -> None:
            try:
                for line in self._in:
                    loop.call_soon_threadsafe(queue.put_nowait, line)
            except Exception:
                pass
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        reader_thread = threading.Thread(target=_reader, name="aether-rpc-stdin", daemon=True)
        reader_thread.start()

        while not self._shutdown_event.is_set():
            get_task = asyncio.create_task(queue.get())
            stop_task = asyncio.create_task(self._shutdown_event.wait())
            done, pending = await asyncio.wait(
                {get_task, stop_task}, return_when=asyncio.FIRST_COMPLETED
            )
            for p in pending:
                p.cancel()

            if stop_task in done:
                break

            line = get_task.result()
            if line is None:
                # EOF on stdin -> shut down cleanly
                if self.mission is not None:
                    await self.mission.cancel()
                await self.watchdog.stop()
                break

            raw = line.strip()
            if not raw:
                continue
            try:
                cmd = json.loads(raw)
                if not isinstance(cmd, dict):
                    self.emit_response(None, False, None, "Command must be a JSON object")
                    continue
            except json.JSONDecodeError as exc:
                self.emit_response(None, False, None, f"Invalid JSON: {exc}")
                continue

            await self.handle_command(cmd)

        return 0


def run_rpc_server() -> int:
    """Entry point for --rpc mode: reserves stdout strictly for UTF-8 NDJSON."""
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stderr, "reconfigure"):
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")

    protocol_out = sys.stdout
    # Redirect any stray library prints (yt-dlp, playwright, etc.) away from NDJSON stdout
    sys.stdout = sys.stderr

    server = RpcServer(in_stream=sys.stdin, out_stream=protocol_out)
    try:
        return asyncio.run(server.run())
    except KeyboardInterrupt:
        return 0
