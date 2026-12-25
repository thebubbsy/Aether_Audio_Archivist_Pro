"""UI-agnostic ArchivistEngine and WatchdogEngine orchestrators."""

from __future__ import annotations

import asyncio
import os
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Awaitable, Callable

from aether.core.clipboard import read_clipboard_text, scan_clipboard_history
from aether.core.downloader import AudioDownloader, cleanup_temp_files
from aether.core.history import (
    build_mission_report,
    compute_mission_metrics,
    save_mission_report,
    write_failure_log,
)
from aether.core.models import extract_spotify_urls, normalize_spotify_url
from aether.core.paths import get_app_data_dir, open_directory, resolve_library_dir
from aether.core.scraper import scrape_playlist_data
from aether.core.search import YouTubeSearcher, format_candidate
from aether.core.settings import save_checkpoint
from aether.core.tagger import tag_and_move

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None] | None]


async def _dispatch(cb: EventCallback | None, event: str, payload: dict[str, Any]) -> None:
    if cb is None:
        return
    res = cb(event, payload)
    if asyncio.iscoroutine(res):
        await res


class ArchivistEngine:
    """Full lifecycle Spotify-to-Library ingestion engine independent of any UI."""

    def __init__(
        self,
        url: str,
        library: str = "Aether_Archive",
        threads: int = 16,
        engine: str = "cpu",
        audio_format: str = "mp3",
        audio_quality: str = "320",
        output_root: str | Path | None = None,
        include_recommended: bool = False,
        auto_open_folder: bool = True,
        auto_ingest: bool = False,
        pre_tracks: list[dict] | None = None,
        on_event: EventCallback | None = None,
        base_dir: Path | None = None,
        scraper_fn=None,
        searcher: YouTubeSearcher | None = None,
        downloader: AudioDownloader | None = None,
        tagger_fn=None,
    ) -> None:
        canonical = normalize_spotify_url(url)
        self.url = canonical or (url.strip() if url else "")
        if "http" in self.url and not canonical:
            self.url = self.url[self.url.find("http") :].strip()

        self.library = library
        self.threads = max(1, min(64, int(threads or 16)))
        self.engine = engine if engine in ("cpu", "gpu") else "cpu"
        self.audio_format = audio_format if audio_format in ("mp3", "m4a", "flac") else "mp3"
        self.audio_quality = str(audio_quality or "320")
        self.include_recommended = bool(include_recommended)
        self.auto_open_folder = bool(auto_open_folder)
        self.auto_ingest = bool(auto_ingest)
        self.pre_tracks = pre_tracks
        self.on_event = on_event
        self.base_dir = Path(base_dir) if base_dir is not None else get_app_data_dir()
        self.target_dir = resolve_library_dir(library, output_root=output_root)

        self._scraper_fn = scraper_fn or scrape_playlist_data
        self.searcher = searcher or YouTubeSearcher(search_concurrency=min(8, self.threads))
        self.downloader = downloader or AudioDownloader(
            audio_format=self.audio_format, audio_quality=self.audio_quality
        )
        self._tagger_fn = tagger_fn or tag_and_move

        self.playlist_name: str = ""
        self.tracks: list[dict[str, Any]] = []
        self.stats: dict[str, int] = {"total": 0, "complete": 0, "no_match": 0, "failed": 0}
        self.track_times: dict[int, float] = {}
        self.track_sizes: dict[int, int] = {}
        self._running_size: int = 0
        self._completion_events: list[float] = []

        self.is_scraping: bool = False
        self.is_ingesting: bool = False
        self.harvest_dur: float = 0.0
        self.ingest_dur: float = 0.0
        self._harvest_start: float | None = None
        self._ingest_start: float | None = None
        self._harvest_fixed: bool = False

        self._dispatched: set[int] = set()
        self._pending_tasks: int = 0
        self._ingest_queue: asyncio.Queue[int] = asyncio.Queue()
        self._worker_tasks: list[asyncio.Task] = []
        self._match_tasks: set[asyncio.Task] = set()
        self._harvest_task: asyncio.Task | None = None
        self._telemetry_task: asyncio.Task | None = None
        self._cancel_event: asyncio.Event = asyncio.Event()
        self._mission_closed: bool = False
        self._close_lock: asyncio.Lock = asyncio.Lock()
        self._ambiguity_lock: asyncio.Lock = asyncio.Lock()
        self._pending_ambiguities: dict[str, asyncio.Future] = {}
        self._progress_done: int = 0
        self._checkpoint_counter: int = 0

    async def _log(self, msg: str) -> None:
        await _dispatch(self.on_event, "log", {"message": msg, "scope": "archivist"})

    def _log_sync(self, msg: str) -> None:
        if self.on_event is None:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(_dispatch(self.on_event, "log", {"message": msg, "scope": "archivist"}))
        except RuntimeError:
            pass

    def _emit_speed_sync(self, index: int, speed_bps: float) -> None:
        if self.on_event is None:
            return
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(
                _dispatch(
                    self.on_event,
                    "track_updated",
                    {"index": index, "speed_bps": speed_bps},
                )
            )
        except RuntimeError:
            pass

    def _sparkline_buckets(self, width: int = 24) -> list[int]:
        now = time.time()
        self._completion_events = [t for t in self._completion_events if now - t < 60.0]
        if not self._completion_events:
            return [0] * width
        buckets = [0] * width
        for ts in self._completion_events:
            idx = min(width - 1, int((now - ts) / (60.0 / width)))
            buckets[width - 1 - idx] += 1
        return buckets

    def _telemetry_payload(self) -> dict[str, Any]:
        h_time = (
            self.harvest_dur
            if self._harvest_fixed
            else (time.monotonic() - self._harvest_start if self._harvest_start else 0.0)
        )
        i_time = (
            (time.monotonic() - self._ingest_start)
            if (self.is_ingesting and self._ingest_start)
            else self.ingest_dur
        )
        complete = self.stats.get("complete", 0)
        rate = (complete / max(i_time, 1.0)) * 60.0 if (self.is_ingesting or self.ingest_dur > 0) else 0.0
        return {
            "harvest_seconds": round(h_time, 1),
            "ingest_seconds": round(i_time, 1),
            "total_size_bytes": self._running_size,
            "rate_per_min": round(rate, 1),
            "complete": complete,
            "no_match": self.stats.get("no_match", 0),
            "failed": self.stats.get("failed", 0),
            "total": self.stats.get("total", 0),
            "progress": self._progress_done,
            "sparkline": self._sparkline_buckets(),
            "is_scraping": self.is_scraping,
            "is_ingesting": self.is_ingesting,
        }

    async def _telemetry_loop(self) -> None:
        try:
            while not self._cancel_event.is_set():
                await _dispatch(self.on_event, "telemetry", self._telemetry_payload())
                if not self.is_scraping and not self.is_ingesting:
                    break
                await asyncio.sleep(0.25)
        except asyncio.CancelledError:
            pass

    def _ensure_telemetry(self) -> None:
        if self._telemetry_task is None or self._telemetry_task.done():
            self._telemetry_task = asyncio.create_task(self._telemetry_loop())

    def save_checkpoint(self, force: bool = False) -> None:
        self._checkpoint_counter += 1
        if not force and self._checkpoint_counter % 5 != 0:
            return
        try:
            state = {
                "timestamp": datetime.now().isoformat(),
                "url": self.url,
                "library": self.library,
                "target_dir": str(self.target_dir),
                "stats": dict(self.stats),
                "tracks": [
                    {
                        "artist": t.get("artist", ""),
                        "title": t.get("title", ""),
                        "status": t.get("status", ""),
                        "selected": bool(t.get("selected", True)),
                    }
                    for t in list(self.tracks)
                ],
            }
            save_checkpoint(state, base_dir=self.base_dir)
        except Exception as exc:
            self._log_sync(f"CHECKPOINT ERROR: {exc}")

    async def start_harvest(self) -> None:
        """Start harvesting tracks from Spotify URL or loading pre-scraped tracks."""
        self._cancel_event.clear()
        self._mission_closed = False
        self.is_scraping = True
        self._harvest_start = time.monotonic()
        self._harvest_fixed = False

        await _dispatch(
            self.on_event,
            "mission_started",
            {
                "url": self.url,
                "library": self.library,
                "target_dir": str(self.target_dir),
                "threads": self.threads,
                "engine": self.engine,
                "audio_format": self.audio_format,
                "audio_quality": self.audio_quality,
            },
        )
        self._ensure_telemetry()

        if self.pre_tracks is not None:
            await self._load_pre_tracks()
            return

        await self._log(f"DEPLOYING HARVESTER TO: {self.url}")

        async def _on_track(track: dict, idx: int) -> None:
            entry = {
                "artist": track.get("artist", ""),
                "title": track.get("title", ""),
                "duration": track.get("duration", "0:00"),
                "track_num": track.get("track_num", idx + 1),
                "selected": bool(track.get("selected", True)),
                "status": "WAITING FOR PROPAGATION",
            }
            self.tracks.append(entry)
            await _dispatch(self.on_event, "track_added", {"index": idx, "track": entry})
            self._schedule_match(idx)

        try:
            name, _ = await self._scraper_fn(
                self.url,
                include_recommended=self.include_recommended,
                on_track=_on_track,
                on_log=self._log_sync,
                cancel_event=self._cancel_event,
            )
            self.playlist_name = name
        except asyncio.CancelledError:
            self.is_scraping = False
            await self._log("HARVEST CANCELLED.")
            return
        except Exception as exc:
            self.is_scraping = False
            self.harvest_dur = time.monotonic() - (self._harvest_start or time.monotonic())
            self._harvest_fixed = True
            await self._log(f"CRITICAL SCRAPE FAILURE: {exc}")
            await _dispatch(
                self.on_event,
                "harvest_complete",
                {
                    "playlist_name": self.playlist_name,
                    "track_count": len(self.tracks),
                    "harvest_seconds": round(self.harvest_dur, 2),
                    "error": str(exc),
                },
            )
            return

        self.is_scraping = False
        self.harvest_dur = time.monotonic() - (self._harvest_start or time.monotonic())
        self._harvest_fixed = True
        await self._log(
            f"COMPLETE HARVEST: {len(self.tracks)} TRACK DESCRIPTORS IN {self.harvest_dur:.1f}s."
        )
        await _dispatch(
            self.on_event,
            "harvest_complete",
            {
                "playlist_name": self.playlist_name,
                "track_count": len(self.tracks),
                "harvest_seconds": round(self.harvest_dur, 2),
                "error": None,
            },
        )
        if self.auto_ingest and not self._cancel_event.is_set() and self.tracks:
            # Respect explicit selection flags if already set; otherwise ensure all selected
            if not any(t.get("selected") for t in self.tracks):
                await self.select_all()
            await self.start_ingest()

    async def _load_pre_tracks(self) -> None:
        assert self.pre_tracks is not None
        await self._log(f"LOADING {len(self.pre_tracks)} PRE-SCANNED TRACKS...")
        has_explicit_selection = any("selected" in t for t in self.pre_tracks)

        for i, t in enumerate(self.pre_tracks):
            selected = bool(t["selected"]) if "selected" in t else True
            entry: dict[str, Any] = {
                "artist": t.get("artist", ""),
                "title": t.get("title", ""),
                "duration": t.get("duration", "0:00"),
                "track_num": t.get("track_num", i + 1),
                "selected": selected,
                "status": "WAITING FOR PROPAGATION",
            }
            self.tracks.append(entry)
            await _dispatch(self.on_event, "track_added", {"index": i, "track": entry})
            self._schedule_match(i)

        self.is_scraping = False
        self.harvest_dur = time.monotonic() - (self._harvest_start or time.monotonic())
        self._harvest_fixed = True
        await self._log(
            f"COMPLETE HARVEST: {len(self.tracks)} TRACK DESCRIPTORS IN {self.harvest_dur:.1f}s."
        )
        await _dispatch(
            self.on_event,
            "harvest_complete",
            {
                "playlist_name": self.playlist_name,
                "track_count": len(self.tracks),
                "harvest_seconds": round(self.harvest_dur, 2),
                "error": None,
            },
        )
        if self.auto_ingest and not self._cancel_event.is_set():
            if not has_explicit_selection:
                await self.select_all()
            if any(t.get("selected") for t in self.tracks):
                await self.start_ingest()

    def _schedule_match(self, index: int) -> None:
        if index in self._dispatched or self._cancel_event.is_set():
            return
        self._dispatched.add(index)
        task = asyncio.create_task(self._match_track(index))
        self._match_tasks.add(task)
        task.add_done_callback(self._match_tasks.discard)

    async def _match_track(self, index: int) -> None:
        if self._cancel_event.is_set():
            return
        track = self.tracks[index]
        track["status"] = "MATCHING"
        await _dispatch(self.on_event, "track_updated", {"index": index, "status": "MATCHING"})
        try:
            best = await self._resolve_best_match(index, track, allow_ambiguity=False)
            if self._cancel_event.is_set():
                return
            if best:
                track["youtube_best"] = best
                track["status"] = "QUEUED"
                await _dispatch(self.on_event, "track_updated", {"index": index, "status": "QUEUED"})
            else:
                # Defer ambiguity prompt / no-match decision until ingest if not yet resolved
                track["status"] = "WAITING FOR PROPAGATION"
                await _dispatch(
                    self.on_event,
                    "track_updated",
                    {"index": index, "status": "WAITING FOR PROPAGATION"},
                )
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            await self._log(f"MATCH ERROR [{index}]: {exc}")

    async def _resolve_best_match(
        self,
        index: int,
        track: dict,
        allow_ambiguity: bool = True,
    ) -> dict | None:
        scored = await self.searcher.search_and_score(track, on_log=self._log_sync)
        if not scored:
            return None

        top_score, top_entry = scored[0]
        if top_score >= 0.4 or len(scored) == 1:
            return top_entry

        if not allow_ambiguity:
            return None

        candidates = [format_candidate(entry, score) for score, entry in scored[:5]]
        return await self._ask_ambiguity(index, track, candidates)

    async def _ask_ambiguity(
        self,
        index: int,
        track: dict,
        candidates: list[dict[str, Any]],
    ) -> dict | None:
        async with self._ambiguity_lock:
            if self._cancel_event.is_set():
                return None

            request_id = str(uuid.uuid4())
            loop = asyncio.get_running_loop()
            future: asyncio.Future = loop.create_future()
            self._pending_ambiguities[request_id] = future

            track["status"] = "AWAITING USER DECISION"
            await _dispatch(
                self.on_event,
                "track_updated",
                {"index": index, "status": "AWAITING USER DECISION"},
            )
            await _dispatch(
                self.on_event,
                "ambiguity_request",
                {
                    "request_id": request_id,
                    "index": index,
                    "artist": track.get("artist", ""),
                    "title": track.get("title", ""),
                    "duration": track.get("duration", "0:00"),
                    "candidates": candidates,
                },
            )

            try:
                resolution = await future
            finally:
                self._pending_ambiguities.pop(request_id, None)

            if not resolution:
                track["_skipped_ambiguity"] = True
                return None

            choice = resolution.get("choice_index", 0)
            custom_url = (resolution.get("custom_url") or "").strip()

            if custom_url:
                return {
                    "url": custom_url,
                    "id": f"custom_{index}",
                    "title": track.get("title", "Custom URL"),
                    "thumbnail": None,
                }

            if 1 <= choice <= len(candidates):
                chosen = candidates[choice - 1]
                return dict(chosen)

            track["_skipped_ambiguity"] = True
            return None

    def resolve_ambiguity(
        self,
        request_id: str,
        choice_index: int = 0,
        custom_url: str | None = None,
    ) -> bool:
        """Resolve an active ambiguity prompt cleanly (choice 0 skips without deadlock)."""
        future = self._pending_ambiguities.get(request_id)
        if future is None or future.done():
            return False
        if choice_index == 0 and not (custom_url and custom_url.strip()):
            future.set_result(None)
        else:
            future.set_result({"choice_index": choice_index, "custom_url": custom_url or ""})
        return True

    async def set_track_selection(self, indices: list[int], selected: bool) -> None:
        for idx in indices:
            if 0 <= idx < len(self.tracks):
                self.tracks[idx]["selected"] = bool(selected)
                await _dispatch(
                    self.on_event,
                    "track_updated",
                    {"index": idx, "selected": bool(selected)},
                )

    async def select_all(self) -> None:
        await self.set_track_selection(list(range(len(self.tracks))), True)
        await self._log("GLOBAL SELECTION: ALL VECTORS ENGAGED.")

    async def select_none(self) -> None:
        await self.set_track_selection(list(range(len(self.tracks))), False)
        await self._log("GLOBAL SELECTION: ALL VECTORS DISENGAGED.")

    async def start_ingest(self) -> bool:
        """Launch worker pool to download and tag selected tracks."""
        if self.is_scraping:
            await self._log("WARNING: STILL HARVESTING VECTORS")
            return False
        if self.is_ingesting:
            await self._log("WARNING: INGESTION ALREADY ACTIVE")
            return False

        selected = [i for i, t in enumerate(self.tracks) if t.get("selected")]
        if not selected:
            await self._log("ERROR: NO VECTORS SELECTED")
            return False

        self._cancel_event.clear()
        self._mission_closed = False
        self.is_ingesting = True
        self._ingest_start = time.monotonic()
        self.ingest_dur = 0.0
        self.track_times.clear()
        self.track_sizes.clear()
        self._running_size = 0
        self._completion_events.clear()
        self._progress_done = 0
        self.stats = {"total": len(selected), "complete": 0, "no_match": 0, "failed": 0}
        self._pending_tasks = len(selected)

        # Drain any stale queue items
        while not self._ingest_queue.empty():
            try:
                self._ingest_queue.get_nowait()
                self._ingest_queue.task_done()
            except asyncio.QueueEmpty:
                break

        for idx in selected:
            self._ingest_queue.put_nowait(idx)

        await self._log(
            f"COMMENCING QUEUE-POOL INGESTION (POOL: {self.threads}, "
            f"ENGINE: {self.engine.upper()}, FORMAT: {self.audio_format.upper()})."
        )
        self._ensure_telemetry()

        worker_count = min(self.threads, len(selected))
        self._worker_tasks = [
            asyncio.create_task(self._drain_worker()) for _ in range(worker_count)
        ]
        return True

    async def _drain_worker(self) -> None:
        while not self._cancel_event.is_set():
            try:
                index = self._ingest_queue.get_nowait()
            except asyncio.QueueEmpty:
                break

            try:
                await self._process_track(index)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                await self._log(f"DRAIN WORKER ERROR: {exc}")
            finally:
                self._ingest_queue.task_done()
                self._pending_tasks = max(0, self._pending_tasks - 1)
                if self._pending_tasks == 0 and not self._cancel_event.is_set():
                    await self._close_mission_once()
            await asyncio.sleep(0.01)

    async def _already_archived(self, index: int, track: dict) -> bool:
        safe = self.downloader.output_filename(track)
        dest = self.target_dir / safe
        if dest.exists():
            track["status"] = "ALREADY ARCHIVED"
            self.stats["complete"] += 1
            self._progress_done += 1
            await _dispatch(
                self.on_event,
                "track_updated",
                {"index": index, "status": "ALREADY ARCHIVED"},
            )
            await self._log(f"SKIP (exists): {track.get('title', '?')}")
            return True
        return False

    async def _mark_no_match(self, index: int, track: dict) -> None:
        track["status"] = "NO MATCH"
        self.stats["no_match"] += 1
        self._progress_done += 1
        await _dispatch(
            self.on_event,
            "track_updated",
            {"index": index, "status": "NO MATCH"},
        )
        self.save_checkpoint()

    async def _mark_failed(self, index: int, track: dict, log_msg: str, fail_entry: dict) -> None:
        track["status"] = "FAILED"
        self.stats["failed"] += 1
        self._progress_done += 1
        await _dispatch(
            self.on_event,
            "track_updated",
            {"index": index, "status": "FAILED"},
        )
        await self._log(log_msg)
        await asyncio.to_thread(write_failure_log, fail_entry, self.base_dir)
        self.save_checkpoint()

    async def _process_track(self, index: int) -> None:
        track = self.tracks[index]
        track_start = time.monotonic()

        try:
            if await self._already_archived(index, track):
                return

            if track.get("_skipped_ambiguity"):
                await self._mark_no_match(index, track)
                return

            best = track.get("youtube_best")
            if not best:
                track["status"] = "MATCHING"
                await _dispatch(
                    self.on_event, "track_updated", {"index": index, "status": "MATCHING"}
                )
                best = await self._resolve_best_match(index, track, allow_ambiguity=True)
                if self._cancel_event.is_set():
                    return
                if not best:
                    await self._mark_no_match(index, track)
                    return
                track["youtube_best"] = best

            track["status"] = "ARCHIVING"
            await _dispatch(
                self.on_event, "track_updated", {"index": index, "status": "ARCHIVING"}
            )

            temp_path = await self.downloader.download_with_retry(
                index=index,
                track=track,
                best=best,
                target_dir=self.target_dir,
                on_speed=self._emit_speed_sync,
                on_log=self._log_sync,
                cancel_event=self._cancel_event,
            )
            if self._cancel_event.is_set():
                return

            if not temp_path:
                await self._mark_failed(
                    index,
                    track,
                    f"SIGNAL LOSS: {track.get('title', '?')}",
                    {
                        "timestamp": datetime.now().isoformat(),
                        "phase": "download",
                        "track_index": index,
                        "artist": track.get("artist", "?"),
                        "title": track.get("title", "?"),
                        "youtube_url": best.get("url", "?"),
                        "error": "Download returned no file (SIGNAL LOSS)",
                    },
                )
                return

            dest_path = self.target_dir / self.downloader.output_filename(track)
            ok, warn = await asyncio.to_thread(
                self._tagger_fn,
                temp_path,
                dest_path,
                track,
                best,
                self.library,
                index,
                self.audio_format,
            )
            if warn:
                await self._log(warn)

            if not ok:
                await self._mark_failed(
                    index,
                    track,
                    f"TAG FAIL: {track.get('title', '?')}",
                    {
                        "timestamp": datetime.now().isoformat(),
                        "phase": "tag",
                        "track_index": index,
                        "artist": track.get("artist", "?"),
                        "title": track.get("title", "?"),
                        "error": warn or "Tag/move failed",
                    },
                )
                return

            elapsed = time.monotonic() - track_start
            stat = await asyncio.to_thread(os.stat, dest_path)
            self.track_sizes[index] = stat.st_size
            self._running_size += stat.st_size
            self.track_times[index] = elapsed
            self._completion_events.append(time.time())
            track["status"] = "COMPLETE"
            self.stats["complete"] += 1
            self._progress_done += 1

            size_mb = stat.st_size / (1024 * 1024)
            await _dispatch(
                self.on_event,
                "track_updated",
                {
                    "index": index,
                    "status": "COMPLETE",
                    "size_bytes": stat.st_size,
                    "elapsed_seconds": round(elapsed, 2),
                },
            )
            await self._log(
                f"COMPLETE: {track.get('title', '?')} ({elapsed:.1f}s, {size_mb:.2f}MB)"
            )
            self.save_checkpoint()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            await self._mark_failed(
                index,
                track,
                f"FAIL [{index}]: {track.get('title', '?')} — {exc}",
                {
                    "timestamp": datetime.now().isoformat(),
                    "phase": "process_track",
                    "track_index": index,
                    "artist": track.get("artist", "?"),
                    "title": track.get("title", "?"),
                    "error": str(exc),
                    "traceback": traceback.format_exc(),
                },
            )

    async def _close_mission_once(self) -> None:
        async with self._close_lock:
            if self._mission_closed:
                return
            self._mission_closed = True
            self.is_ingesting = False
            self.ingest_dur = round(
                time.monotonic() - (self._ingest_start or time.monotonic()), 2
            )

            # Ensure all workers exit cleanly
            current = asyncio.current_task()
            for task in self._worker_tasks:
                if task is not current and not task.done():
                    task.cancel()
            self._worker_tasks.clear()

            report = build_mission_report(
                url=self.url,
                library=self.library,
                engine=self.engine,
                stats=self.stats,
                track_times=self.track_times,
                track_sizes=self.track_sizes,
                harvest_dur=self.harvest_dur,
                ingest_dur=self.ingest_dur,
                tracks=self.tracks,
                target_dir=str(self.target_dir),
                audio_format=self.audio_format,
                audio_quality=self.audio_quality,
            )
            saved_path = await asyncio.to_thread(save_mission_report, report, self.base_dir)
            self.save_checkpoint(force=True)
            await self._log(f"MISSION REPORT SAVED: {saved_path}")

            if self.auto_open_folder:
                await asyncio.to_thread(open_directory, self.target_dir)

            metrics = compute_mission_metrics(
                stats=self.stats,
                track_times=self.track_times,
                track_sizes=self.track_sizes,
                harvest_dur=self.harvest_dur,
                ingest_dur=self.ingest_dur,
                tracks=self.tracks,
            )
            await _dispatch(self.on_event, "telemetry", self._telemetry_payload())
            await _dispatch(
                self.on_event,
                "mission_complete",
                {
                    "report": report,
                    "metrics": metrics,
                    "target_dir": str(self.target_dir),
                    "history_path": str(saved_path),
                },
            )

    async def cancel(self) -> None:
        """Cancel active harvest/matching/ingestion, unblock ambiguity waits, and clean temps."""
        self._cancel_event.set()
        self.is_scraping = False
        self.is_ingesting = False

        for req_id, fut in list(self._pending_ambiguities.items()):
            if not fut.done():
                fut.set_result(None)
            self._pending_ambiguities.pop(req_id, None)

        tasks_to_cancel: list[asyncio.Task] = []
        if self._harvest_task and not self._harvest_task.done():
            tasks_to_cancel.append(self._harvest_task)
        tasks_to_cancel.extend(t for t in self._match_tasks if not t.done())
        tasks_to_cancel.extend(t for t in self._worker_tasks if not t.done())
        if self._telemetry_task and not self._telemetry_task.done():
            tasks_to_cancel.append(self._telemetry_task)

        for task in tasks_to_cancel:
            task.cancel()
        if tasks_to_cancel:
            await asyncio.gather(*tasks_to_cancel, return_exceptions=True)

        self._worker_tasks.clear()
        self._match_tasks.clear()

        for i, track in enumerate(self.tracks):
            if track.get("status") in (
                "WAITING FOR PROPAGATION",
                "MATCHING",
                "ARCHIVING",
                "AWAITING USER DECISION",
            ):
                track["status"] = "CANCELLED"
                await _dispatch(
                    self.on_event, "track_updated", {"index": i, "status": "CANCELLED"}
                )

        removed = await asyncio.to_thread(cleanup_temp_files, self.target_dir)
        self.save_checkpoint(force=True)
        await self._log(f"MISSION CANCELLED. Cleaned {removed} temp file(s).")
        await _dispatch(
            self.on_event,
            "mission_cancelled",
            {"cleaned_temp_files": removed, "stats": dict(self.stats)},
        )


class WatchdogEngine:
    """Async clipboard URL collector with retroactive history scan and queue management."""

    def __init__(
        self,
        on_event: EventCallback | None = None,
        scraper_fn=None,
        clipboard_reader=None,
        history_scanner=None,
        poll_interval: float = 1.5,
        scan_concurrency: int = 2,
    ) -> None:
        self.on_event = on_event
        self._scraper_fn = scraper_fn or scrape_playlist_data
        self._clipboard_reader = clipboard_reader or read_clipboard_text
        self._history_scanner = history_scanner or scan_clipboard_history
        self.poll_interval = poll_interval
        self._scan_sem = asyncio.Semaphore(max(1, scan_concurrency))

        self.entries: list[dict[str, Any]] = []
        self._seen_urls: set[str] = set()
        self._last_clip: str = ""
        self._processed_count: int = 0
        self._scanning_count: int = 0
        self.is_running: bool = False
        self.is_processing_all: bool = False
        self.active_index: int = -1
        self._poll_task: asyncio.Task | None = None
        self._scan_tasks: set[asyncio.Task] = set()

    async def _log(self, msg: str) -> None:
        await _dispatch(self.on_event, "log", {"message": msg, "scope": "watchdog"})

    async def _emit_status(self, state: str) -> None:
        total_tracks = sum(
            e.get("track_count", 0) for e in self.entries if e.get("status") != "REMOVED"
        )
        active_count = sum(1 for e in self.entries if e.get("status") != "REMOVED")
        await _dispatch(
            self.on_event,
            "watchdog_status",
            {
                "state": state,
                "is_running": self.is_running,
                "playlist_count": active_count,
                "total_tracks": total_tracks,
                "processed": self._processed_count,
                "scanning": self._scanning_count,
                "is_processing_all": self.is_processing_all,
            },
        )

    async def start(self, scan_history_first: bool = True) -> None:
        if self.is_running:
            return
        self.is_running = True
        await self._log("WATCHDOG ONLINE. Monitoring clipboard for Spotify URLs...")
        await self._emit_status("SCANNING CLIPBOARD")
        if scan_history_first:
            await self.scan_history()
        self._poll_task = asyncio.create_task(self._poll_loop())

    async def stop(self) -> None:
        self.is_running = False
        if self._poll_task and not self._poll_task.done():
            self._poll_task.cancel()
            await asyncio.gather(self._poll_task, return_exceptions=True)
        self._poll_task = None
        for task in list(self._scan_tasks):
            if not task.done():
                task.cancel()
        if self._scan_tasks:
            await asyncio.gather(*self._scan_tasks, return_exceptions=True)
        self._scan_tasks.clear()
        await self._log("WATCHDOG TERMINATED.")
        await self._emit_status("STOPPED")

    async def scan_history(self) -> int:
        await self._log("Scanning clipboard history...")
        try:
            urls = await self._history_scanner()
        except Exception as exc:
            await self._log(f"Clipboard history scan error: {exc}")
            return 0

        added = 0
        for raw_url in urls:
            if await self.add_url(raw_url, source="HISTORY"):
                added += 1
        if added == 0:
            await self._log("No new Spotify URLs found in clipboard history.")
        else:
            await self._log(f"CLIPBOARD HISTORY: Found {added} new playlist/album URL(s)!")
        return added

    async def add_url(self, raw_url: str, source: str = "DETECTED") -> int | None:
        canonical = normalize_spotify_url(raw_url)
        if not canonical or canonical in self._seen_urls:
            return None
        self._seen_urls.add(canonical)
        idx = len(self.entries)
        entry: dict[str, Any] = {
            "index": idx,
            "url": canonical,
            "name": "Scanning...",
            "tracks": [],
            "track_count": 0,
            "status": "SCANNING",
        }
        self.entries.append(entry)
        await _dispatch(self.on_event, "watchdog_playlist_added", {"entry": dict(entry)})
        await self._log(f"{source}: {canonical}")
        task = asyncio.create_task(self._scan_entry(idx))
        self._scan_tasks.add(task)
        task.add_done_callback(self._scan_tasks.discard)
        await self._emit_status("SCANNING")
        return idx

    async def _scan_entry(self, idx: int) -> None:
        entry = self.entries[idx]
        self._scanning_count += 1
        await self._emit_status(f"SCANNING {self._scanning_count} playlist(s)...")
        try:
            async with self._scan_sem:
                if entry["status"] == "REMOVED":
                    return
                name, tracks = await self._scraper_fn(entry["url"])
            if entry["status"] == "REMOVED":
                return
            entry["name"] = name
            entry["tracks"] = tracks
            entry["track_count"] = len(tracks)
            entry["status"] = "QUEUED"
            await _dispatch(
                self.on_event,
                "watchdog_playlist_updated",
                {"index": idx, "entry": dict(entry)},
            )
            await self._log(f'SCANNED [{idx + 1}]: "{name}" — {len(tracks)} tracks')
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if entry["status"] != "REMOVED":
                entry["status"] = "SCAN FAIL"
                await _dispatch(
                    self.on_event,
                    "watchdog_playlist_updated",
                    {"index": idx, "entry": dict(entry)},
                )
                await self._log(f"SCAN FAILED [{idx + 1}]: {exc}")
        finally:
            self._scanning_count = max(0, self._scanning_count - 1)
            await self._emit_status(
                "READY" if self._scanning_count == 0 else f"SCANNING {self._scanning_count} playlist(s)..."
            )

    async def _poll_loop(self) -> None:
        try:
            while self.is_running:
                try:
                    clip = await self._clipboard_reader()
                except Exception:
                    clip = ""
                if clip and clip != self._last_clip:
                    self._last_clip = clip
                    for url in extract_spotify_urls(clip):
                        await self.add_url(url, source="DETECTED")
                await asyncio.sleep(self.poll_interval)
        except asyncio.CancelledError:
            pass

    async def remove(self, index: int) -> bool:
        if index < 0 or index >= len(self.entries):
            return False
        entry = self.entries[index]
        if entry["status"] == "PROCESSING":
            return False
        if entry["status"] == "REMOVED":
            return False
        entry["status"] = "REMOVED"
        self._seen_urls.discard(entry["url"])
        await _dispatch(self.on_event, "watchdog_playlist_removed", {"index": index})
        await self._log(f"REMOVED: {entry['url']}")
        await self._emit_status("READY")
        return True

    async def clear(self) -> bool:
        if self.active_index >= 0:
            return False
        self.entries.clear()
        self._seen_urls.clear()
        self._processed_count = 0
        await _dispatch(self.on_event, "watchdog_cleared", {})
        await self._log("LIST CLEARED.")
        await self._emit_status("READY" if self.is_running else "STOPPED")
        return True

    def get_entry(self, index: int) -> dict[str, Any] | None:
        if 0 <= index < len(self.entries) and self.entries[index]["status"] != "REMOVED":
            return self.entries[index]
        return None

    async def mark_processing(self, index: int) -> dict[str, Any] | None:
        entry = self.get_entry(index)
        if not entry:
            return None
        entry["status"] = "PROCESSING"
        self.active_index = index
        await _dispatch(
            self.on_event,
            "watchdog_playlist_updated",
            {"index": index, "entry": dict(entry)},
        )
        await self._emit_status("PROCESSING")
        return entry

    async def mark_finished(self, index: int, status: str = "DONE") -> None:
        if 0 <= index < len(self.entries):
            entry = self.entries[index]
            if entry["status"] != "REMOVED":
                entry["status"] = status
                if status == "DONE":
                    self._processed_count += 1
                await _dispatch(
                    self.on_event,
                    "watchdog_playlist_updated",
                    {"index": index, "entry": dict(entry)},
                )
        if self.active_index == index:
            self.active_index = -1
        await self._emit_status("READY" if self.is_running else "STOPPED")

    def next_queued_index(self) -> int | None:
        for i, entry in enumerate(self.entries):
            if entry["status"] == "QUEUED":
                return i
        return None
