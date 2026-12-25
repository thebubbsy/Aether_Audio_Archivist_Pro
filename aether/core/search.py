"""YouTube track search, scoring, blocklist filtering, and bounded caching."""

from __future__ import annotations

import asyncio
import math
import re
from collections import OrderedDict
from difflib import SequenceMatcher
from typing import Any, Callable

import yt_dlp

from aether.core.models import BLOCKLIST_TERMS

_ARTIST_SPLIT_RE = re.compile(r"\s*(?:,|&|\bfeat\.?\b|\bft\.?\b|\bx\b)\s*", re.IGNORECASE)
_ALNUM_SPACE_RE = re.compile(r"[^a-z0-9]+")


def is_blocked(title: str) -> bool:
    """Filter podcast/mix/compilation/karaoke results."""
    t = (title or "").lower()
    return any(term in t for term in BLOCKLIST_TERMS)


def parse_duration(d_str: Any) -> int:
    """Parse MM:SS or H:MM:SS duration string into seconds."""
    if not d_str or not isinstance(d_str, str):
        return 0
    try:
        parts = d_str.strip().split(":")
        if len(parts) == 2:
            return int(parts[0]) * 60 + int(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + int(parts[2])
    except (ValueError, TypeError):
        return 0
    return 0


def _compact(text: str) -> str:
    return _ALNUM_SPACE_RE.sub("", (text or "").lower())


def _split_artists(artist_str: str) -> list[str]:
    parts = [p.strip() for p in _ARTIST_SPLIT_RE.split(artist_str or "") if p.strip()]
    return parts


def score_result(result: dict, track: dict, spotify_dur: int) -> float:
    """Multi-signal scorer: duration 45%, title 20%, views 20%, channel_auth 15%."""
    dur = result.get("duration", 0) or 0
    title = (result.get("title") or "").lower()

    if spotify_dur > 0:
        dur_diff = abs(dur - spotify_dur)
        if dur_diff > 90:
            dur_score = 0.0
        elif dur_diff > 30:
            dur_score = 0.45 * (1.0 - (dur_diff - 30) / 60.0)
        else:
            dur_score = 1.0 - (dur_diff / 30.0) * 0.45
    else:
        dur_score = 0.5

    artist_raw = track.get("artist", "") or ""
    title_raw = track.get("title", "") or ""
    search_str = f"{artist_raw} {title_raw}".lower().strip()
    title_score = SequenceMatcher(None, search_str, title).ratio()

    views = result.get("view_count", 0) or 0
    view_score = min(math.log10(max(views, 1)) / 9.0, 1.0)

    channel = (result.get("channel") or "").lower()
    uploader = (result.get("uploader") or "").lower()
    is_verified = bool(result.get("channel_is_verified", False))

    auth_score = 0.0
    if is_verified:
        auth_score += 0.5

    channel_clean = _compact(channel)
    uploader_clean = _compact(uploader)

    # Check each individual artist when tracks have multiple artists
    artist_candidates = [_compact(a) for a in _split_artists(artist_raw)]
    artist_candidates = [a for a in artist_candidates if a]
    full_artist_clean = _compact(artist_raw)
    if full_artist_clean and full_artist_clean not in artist_candidates:
        artist_candidates.append(full_artist_clean)

    matched_artist_channel = any(
        ac in channel_clean or ac in uploader_clean for ac in artist_candidates
    )

    if matched_artist_channel:
        auth_score += 0.5
    elif (
        "vevo" in channel_clean
        or "official" in channel_clean
        or "topic" in channel_clean
        or "-topic" in channel
    ):
        auth_score += 0.3

    auth_score = min(auth_score, 1.0)

    penalty = 0.0
    if "cover" not in search_str and "cover" in title:
        penalty += 0.2
    if "live" not in search_str and "live" in title:
        penalty += 0.1

    score = (
        (dur_score * 0.45)
        + (title_score * 0.20)
        + (view_score * 0.20)
        + (auth_score * 0.15)
        - penalty
    )
    return max(0.0, score)


def format_candidate(result: dict, score: float) -> dict[str, Any]:
    """Build UI-friendly candidate metadata dict for ambiguity dialogs."""
    vid = result.get("id") or ""
    url = result.get("url") or result.get("webpage_url") or (
        f"https://www.youtube.com/watch?v={vid}" if vid else ""
    )
    return {
        "id": vid,
        "url": url,
        "title": result.get("title") or "Unknown",
        "channel": result.get("channel") or result.get("uploader") or "Unknown",
        "duration": int(result.get("duration") or 0),
        "view_count": int(result.get("view_count") or 0),
        "channel_is_verified": bool(result.get("channel_is_verified", False)),
        "thumbnail": result.get("thumbnail"),
        "upload_date": result.get("upload_date"),
        "score": round(score, 3),
    }


class SearchCache:
    """Bounded FIFO/LRU cache for YouTube search results."""

    def __init__(self, max_size: int = 2000) -> None:
        self.max_size = max(1, max_size)
        self._store: OrderedDict[str, list[dict]] = OrderedDict()

    def get(self, query: str) -> list[dict] | None:
        if query in self._store:
            self._store.move_to_end(query)
            return self._store[query]
        return None

    def set(self, query: str, results: list[dict]) -> None:
        if query in self._store:
            self._store.move_to_end(query)
        self._store[query] = results
        while len(self._store) > self.max_size:
            self._store.popitem(last=False)

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)


class YouTubeSearcher:
    """Concurrent YouTube search with fallback queries, caching, and scoring."""

    def __init__(
        self,
        search_concurrency: int = 8,
        cache: SearchCache | None = None,
        timeout_seconds: float = 120.0,
    ) -> None:
        self.search_concurrency = max(1, search_concurrency)
        self.cache = cache if cache is not None else SearchCache()
        self.timeout_seconds = timeout_seconds
        self._semaphore: asyncio.Semaphore | None = None

    def _get_semaphore(self) -> asyncio.Semaphore:
        if self._semaphore is None:
            self._semaphore = asyncio.Semaphore(self.search_concurrency)
        return self._semaphore

    async def perform_youtube_search(self, query: str) -> list[dict]:
        """Run a yt-dlp ytsearch5 lookup guarded by a concurrency semaphore."""
        def _run_search() -> list[dict]:
            ydl_opts = {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "noplaylist": True,
            }
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                result = ydl.extract_info(f"ytsearch5:{query}", download=False)
                entries = result.get("entries", []) if isinstance(result, dict) else []
                return [e for e in entries if isinstance(e, dict)]

        async with self._get_semaphore():
            return await asyncio.to_thread(_run_search)

    async def search_and_score(
        self,
        track: dict,
        on_log: Callable[[str], None] | None = None,
        score_threshold: float = 0.15,
    ) -> list[tuple[float, dict]]:
        """Query YouTube with up to 5 fallbacks until scored non-blocked candidates are found."""
        artist = (track.get("artist") or "").strip()
        title = (track.get("title") or "").strip()
        spotify_dur = parse_duration(track.get("duration", "0:00"))

        queries = [
            f"{artist} {title} official audio".strip(),
            f"{artist} {title} official video".strip(),
            f"{title} {artist} audio".strip(),
            f"{artist} {title} lyrics".strip(),
            f"{artist} {title}".strip(),
        ]
        # Deduplicate empty/identical queries while keeping order
        unique_queries = list(dict.fromkeys(q for q in queries if q))

        best_scored: list[tuple[float, dict]] = []
        seen_ids: set[str] = set()

        for q in unique_queries:
            results = self.cache.get(q)
            if results is None:
                try:
                    async with asyncio.timeout(self.timeout_seconds):
                        results = await self.perform_youtube_search(q)
                        if results:
                            self.cache.set(q, results)
                except asyncio.TimeoutError:
                    if on_log:
                        on_log(f"SEARCH TIMEOUT for: {q}")
                    continue
                except Exception:
                    continue

            if not results:
                continue

            filtered = [r for r in results if not is_blocked(r.get("title", ""))]
            scored_batch: list[tuple[float, dict]] = []
            for entry in filtered:
                eid = entry.get("id") or entry.get("url") or entry.get("title")
                if eid in seen_ids:
                    continue
                s = score_result(entry, track, spotify_dur)
                if s > score_threshold:
                    seen_ids.add(str(eid))
                    scored_batch.append((s, entry))

            if scored_batch:
                best_scored.extend(scored_batch)
                best_scored.sort(key=lambda pair: pair[0], reverse=True)
                # Stop early once we have a strong hit
                if best_scored[0][0] >= 0.4:
                    break

        best_scored.sort(key=lambda pair: pair[0], reverse=True)
        return best_scored
