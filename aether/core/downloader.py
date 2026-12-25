"""yt-dlp audio download pipeline with retry, unique temp stems, and cleanup."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Callable

import yt_dlp

from aether.core.paths import sanitise_filename

SpeedCallback = Callable[[int, float], None]
LogCallback = Callable[[str], None]

_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_-]+")


def make_temp_stem(target_dir: Path, index: int, track_id: str | None) -> Path:
    """Create collision-free temp file stem incorporating track index and sanitized ID."""
    clean_id = _SAFE_ID_RE.sub("_", str(track_id or "tmp")).strip("_") or "tmp"
    return target_dir / f"tmp_{index}_{clean_id[:40]}"


def cleanup_temp_files(target_dir: Path, stem_name: str | None = None) -> int:
    """Delete leftover temp artifacts matching a specific stem or all tmp_* files."""
    removed = 0
    pattern = f"{stem_name}.*" if stem_name else "tmp_*"
    try:
        for f in target_dir.glob(pattern):
            if f.is_file():
                try:
                    f.unlink(missing_ok=True)
                    removed += 1
                except OSError:
                    pass
    except OSError:
        pass
    return removed


def build_ydl_opts(
    out_stem: Path,
    audio_format: str = "mp3",
    audio_quality: str = "320",
    progress_hook: Callable[[dict], None] | None = None,
) -> dict:
    """Construct yt-dlp options for mp3 (320/V0/192), m4a, or flac output."""
    fmt = audio_format.lower() if audio_format else "mp3"
    if fmt not in ("mp3", "m4a", "flac"):
        fmt = "mp3"

    quality = str(audio_quality or "320")
    if fmt == "mp3":
        pp_quality = quality if quality in ("320", "0", "192") else "320"
    else:
        pp_quality = "0"

    hooks = [progress_hook] if progress_hook is not None else []
    opts: dict = {
        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio/best",
        "outtmpl": str(out_stem) + ".%(ext)s",
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": fmt,
                "preferredquality": pp_quality,
            }
        ],
        "postprocessor_args": {
            "ExtractAudio": ["-threads", "0"],
        },
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "progress_hooks": hooks,
    }
    return opts


class AudioDownloader:
    """Downloads and transcodes matched YouTube audio with retries and timeout."""

    def __init__(
        self,
        audio_format: str = "mp3",
        audio_quality: str = "320",
        max_retries: int = 3,
        timeout_seconds: float = 120.0,
    ) -> None:
        self.audio_format = audio_format if audio_format in ("mp3", "m4a", "flac") else "mp3"
        self.audio_quality = str(audio_quality or "320")
        self.max_retries = max(1, max_retries)
        self.timeout_seconds = timeout_seconds

    def expected_extension(self) -> str:
        return f".{self.audio_format}"

    def output_filename(self, track: dict) -> str:
        return sanitise_filename(f"{track.get('artist', '')} - {track.get('title', '')}{self.expected_extension()}")

    async def download_with_retry(
        self,
        index: int,
        track: dict,
        best: dict,
        target_dir: Path,
        on_speed: SpeedCallback | None = None,
        on_log: LogCallback | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> Path | None:
        """Download track to a collision-free temp file with exponential backoff."""
        track_id = best.get("id", "tmp")
        out_stem = make_temp_stem(target_dir, index, track_id)
        out_path = out_stem.with_suffix(self.expected_extension())
        url = (
            best.get("url")
            or best.get("webpage_url")
            or f"https://youtube.com/watch?v={track_id}"
        )

        def _hook(d: dict) -> None:
            if d.get("status") == "downloading" and on_speed is not None:
                speed = float(d.get("speed") or 0.0)
                on_speed(index, speed)

        for attempt in range(self.max_retries):
            if cancel_event is not None and cancel_event.is_set():
                cleanup_temp_files(target_dir, out_stem.name)
                return None

            if attempt:
                wait = 2 ** attempt
                if on_log:
                    on_log(f"RETRY [{attempt}] {track.get('title', '?')} — backoff {wait}s")
                await asyncio.sleep(wait)

            try:
                async with asyncio.timeout(self.timeout_seconds):
                    ok = await self._download_once(url, out_stem, _hook, on_log)
                    if ok and out_path.exists():
                        return out_path
            except asyncio.TimeoutError:
                if on_log:
                    on_log(f"TIMEOUT [{index}]: {track.get('title', '?')}")
                cleanup_temp_files(target_dir, out_stem.name)
            except asyncio.CancelledError:
                cleanup_temp_files(target_dir, out_stem.name)
                raise
            except Exception as exc:
                if on_log:
                    on_log(f"DL ERR [{index}]: {exc}")
                cleanup_temp_files(target_dir, out_stem.name)

        cleanup_temp_files(target_dir, out_stem.name)
        return None

    async def _download_once(
        self,
        url: str,
        out_stem: Path,
        progress_hook: Callable[[dict], None],
        on_log: LogCallback | None = None,
    ) -> bool:
        def _run() -> bool:
            opts = build_ydl_opts(
                out_stem=out_stem,
                audio_format=self.audio_format,
                audio_quality=self.audio_quality,
                progress_hook=progress_hook,
            )
            with yt_dlp.YoutubeDL(opts) as ydl:
                ydl.download([url])
            return True

        try:
            return await asyncio.to_thread(_run)
        except Exception as exc:
            if on_log:
                on_log(f"API DL: {exc}")
            return False
