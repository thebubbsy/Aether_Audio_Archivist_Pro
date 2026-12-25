"""Mission report metrics, history archive persistence, and structured failure logging."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from aether.core.paths import get_app_data_dir

HISTORY_FILENAME = "mission_history.json"
FAILURE_LOG_FILENAME = "failure_log.json"


def _load_json_list(path: Path) -> list[dict]:
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return []


def _write_json_list(path: Path, data: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    tmp_path.replace(path)


def _track_label(tracks: list[dict], idx: int | None) -> str | None:
    if idx is None or idx < 0 or idx >= len(tracks):
        return None
    t = tracks[idx]
    artist = t.get("artist", "?")
    title = t.get("title", "?")
    return f"{artist} - {title}" if artist else str(title)


def compute_mission_metrics(
    stats: dict[str, int],
    track_times: dict[int, float] | None = None,
    track_sizes: dict[int, int] | None = None,
    harvest_dur: float = 0.0,
    ingest_dur: float = 0.0,
    tracks: list[dict] | None = None,
) -> dict[str, Any]:
    """Compute canonical timing, size, throughput, and extreme-track metrics."""
    times = track_times or {}
    sizes = track_sizes or {}
    track_list = tracks or []

    total = int(stats.get("total", 0))
    complete = int(stats.get("complete", 0))
    no_match = int(stats.get("no_match", 0))
    failed = int(stats.get("failed", 0))
    success_rate = (complete / max(total, 1)) * 100.0

    combined_time = harvest_dur + ingest_dur
    avg_time = ingest_dur / max(complete, 1)
    times_sorted = sorted(times.values())
    median_time = times_sorted[len(times_sorted) // 2] if times_sorted else 0.0
    fastest_idx = min(times, key=times.get) if times else None  # type: ignore[arg-type]
    slowest_idx = max(times, key=times.get) if times else None  # type: ignore[arg-type]

    total_size = int(sum(sizes.values()))
    avg_size = total_size / max(complete, 1)
    sizes_sorted = sorted(sizes.values())
    median_size = sizes_sorted[len(sizes_sorted) // 2] if sizes_sorted else 0
    largest_idx = max(sizes, key=sizes.get) if sizes else None  # type: ignore[arg-type]
    smallest_idx = min(sizes, key=sizes.get) if sizes else None  # type: ignore[arg-type]

    throughput_rate = (complete / max(ingest_dur, 1.0)) * 60.0
    data_rate_kbps = (total_size / max(ingest_dur, 1.0)) / 1024.0

    return {
        "total": total,
        "complete": complete,
        "no_match": no_match,
        "failed": failed,
        "success_rate": round(success_rate, 1),
        "harvest_duration_seconds": round(harvest_dur, 2),
        "ingest_duration_seconds": round(ingest_dur, 2),
        "combined_duration_seconds": round(combined_time, 2),
        "avg_time_per_song": round(avg_time, 2),
        "median_time_per_song": round(median_time, 2),
        "fastest_time": round(times[fastest_idx], 2) if fastest_idx is not None else 0.0,
        "fastest_track": _track_label(track_list, fastest_idx),
        "slowest_time": round(times[slowest_idx], 2) if slowest_idx is not None else 0.0,
        "slowest_track": _track_label(track_list, slowest_idx),
        "total_size_bytes": total_size,
        "avg_size_bytes": round(avg_size, 2),
        "median_size_bytes": int(median_size),
        "largest_size_bytes": int(sizes[largest_idx]) if largest_idx is not None else 0,
        "largest_track": _track_label(track_list, largest_idx),
        "smallest_size_bytes": int(sizes[smallest_idx]) if smallest_idx is not None else 0,
        "smallest_track": _track_label(track_list, smallest_idx),
        "throughput_tracks_per_min": round(throughput_rate, 1),
        "data_rate_kbps": round(data_rate_kbps, 1),
    }


def build_mission_report(
    url: str,
    library: str,
    engine: str,
    stats: dict[str, int],
    track_times: dict[int, float],
    track_sizes: dict[int, int],
    harvest_dur: float,
    ingest_dur: float,
    tracks: list[dict],
    target_dir: str = "",
    audio_format: str = "mp3",
    audio_quality: str = "320",
) -> dict[str, Any]:
    """Construct a structured mission report record compatible with legacy history JSON."""
    playlist_id = hashlib.md5(url.encode("utf-8")).hexdigest()[:8]
    metrics = compute_mission_metrics(
        stats=stats,
        track_times=track_times,
        track_sizes=track_sizes,
        harvest_dur=harvest_dur,
        ingest_dur=ingest_dur,
        tracks=tracks,
    )
    largest_idx = max(track_sizes, key=track_sizes.get) if track_sizes else None  # type: ignore[arg-type]
    largest_song = (
        tracks[largest_idx].get("title")
        if largest_idx is not None and largest_idx < len(tracks)
        else None
    )

    return {
        "timestamp": datetime.now().isoformat(),
        "playlist_id": playlist_id,
        "playlist_url": url,
        "library": library,
        "target_dir": target_dir,
        "engine": engine,
        "audio_format": audio_format,
        "audio_quality": audio_quality,
        "harvest_duration_seconds": metrics["harvest_duration_seconds"],
        "ingest_duration_seconds": metrics["ingest_duration_seconds"],
        "combined_logic_duration": metrics["combined_duration_seconds"],
        "avg_time_per_song": metrics["avg_time_per_song"],
        "total_collection_size_bytes": metrics["total_size_bytes"],
        "avg_track_size_bytes": metrics["avg_size_bytes"],
        "stats": dict(stats),
        "metrics": metrics,
        "largest_song": largest_song,
        "largest_size_bytes": metrics["largest_size_bytes"],
        "tracks": [
            {
                "title": t.get("title", ""),
                "artist": t.get("artist", ""),
                "status": t.get("status", ""),
                "duration": t.get("duration", "0:00"),
                "time_seconds": round(float(track_times.get(i, 0.0)), 2),
                "size_bytes": int(track_sizes.get(i, 0)),
            }
            for i, t in enumerate(tracks)
        ],
    }


def save_mission_report(report: dict[str, Any], base_dir: Path | None = None) -> Path:
    """Append a mission report to mission_history.json atomically."""
    target_dir = Path(base_dir) if base_dir is not None else get_app_data_dir()
    history_file = target_dir / HISTORY_FILENAME
    history = _load_json_list(history_file)
    history.append(report)
    _write_json_list(history_file, history)
    return history_file


def load_mission_history(base_dir: Path | None = None) -> list[dict]:
    """Load mission_history.json sorted newest-first."""
    target_dir = Path(base_dir) if base_dir is not None else get_app_data_dir()
    history_file = target_dir / HISTORY_FILENAME
    history = _load_json_list(history_file)
    history.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)
    return history


def delete_mission_entry(timestamp_or_id: str, base_dir: Path | None = None) -> bool:
    """Delete a mission history entry matching timestamp or playlist_id."""
    target_dir = Path(base_dir) if base_dir is not None else get_app_data_dir()
    history_file = target_dir / HISTORY_FILENAME
    history = _load_json_list(history_file)
    new_history = [
        entry
        for entry in history
        if str(entry.get("timestamp", "")) != timestamp_or_id
        and str(entry.get("playlist_id", "")) != timestamp_or_id
    ]
    if len(new_history) == len(history):
        return False
    _write_json_list(history_file, new_history)
    return True


def write_failure_log(entry: dict[str, Any], base_dir: Path | None = None) -> Path:
    """Append a structured failure record to failure_log.json."""
    target_dir = Path(base_dir) if base_dir is not None else get_app_data_dir()
    log_path = target_dir / FAILURE_LOG_FILENAME
    history = _load_json_list(log_path)
    history.append(entry)
    _write_json_list(log_path, history)
    return log_path
