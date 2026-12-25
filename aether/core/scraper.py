"""Playwright-based Spotify playlist and album track metadata scraper."""

from __future__ import annotations

import asyncio
from typing import Awaitable, Callable

from aether.core.models import DEFAULT_USER_AGENT, normalize_spotify_url

TrackCallback = Callable[[dict, int], Awaitable[None] | None]
LogCallback = Callable[[str], None]


async def _maybe_await(result) -> None:
    if asyncio.iscoroutine(result):
        await result


async def scrape_playlist_data(
    url: str,
    include_recommended: bool = False,
    on_track: TrackCallback | None = None,
    on_log: LogCallback | None = None,
    cancel_event: asyncio.Event | None = None,
) -> tuple[str, list[dict]]:
    """Harvest track metadata from a public Spotify playlist or album page.

    Returns ``(collection_name, [{"artist": ..., "title": ..., "duration": ...}, ...])``.
    """
    from playwright.async_api import async_playwright

    canonical_url = normalize_spotify_url(url) or url.strip()
    is_album = "/album/" in canonical_url

    if include_recommended and not is_album:
        row_scope_css = '[data-testid="tracklist-row"]'
        scope_expr = "document"
    else:
        row_scope_css = '[data-testid="playlist-tracklist"] [data-testid="tracklist-row"]'
        scope_expr = '(document.querySelector(\'[data-testid="playlist-tracklist"]\') || document)'

    playlist_name = "Unknown Album" if is_album else "Unknown Playlist"
    tracks: list[dict] = []
    processed_ids: set[str] = set()

    def _log(msg: str) -> None:
        if on_log:
            on_log(msg)

    _log(f"Launching browser for: {canonical_url}")

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            page = await browser.new_page(user_agent=DEFAULT_USER_AGENT)
            await page.goto(canonical_url, timeout=60000)
            await page.wait_for_load_state("load")

            try:
                await page.click("button#onetrust-accept-btn-handler", timeout=3000)
            except Exception:
                pass

            try:
                await page.wait_for_selector(row_scope_css, timeout=15000)
            except Exception:
                # Fallback for albums or updated Spotify DOM wrappers
                await page.wait_for_selector('[data-testid="tracklist-row"]', timeout=20000)

            try:
                raw_title = await page.title()
                if raw_title:
                    playlist_name = raw_title.split(" - ")[0].split(" | ")[0].strip() or playlist_name
            except Exception:
                pass

            _log(f"Harvesting track descriptors for: {playlist_name}")

            last_count = -1
            stable_count = 0
            while stable_count < 10:
                if cancel_event is not None and cancel_event.is_set():
                    _log("Harvest cancelled by user.")
                    break

                await page.evaluate(
                    f"""() => {{
                        const scope = {scope_expr};
                        const rows = scope.querySelectorAll('[data-testid="tracklist-row"]');
                        if (rows.length > 0) {{
                            rows[rows.length - 1].scrollIntoView();
                        }}
                        return rows.length;
                    }}"""
                )

                await page.mouse.wheel(0, 5000)
                for _ in range(2):
                    await page.keyboard.press("PageDown")
                    await asyncio.sleep(0.1)

                extracted = await page.evaluate(
                    f"""() => {{
                        const scope = {scope_expr};
                        const durRegex = /^\\d{{1,2}}:\\d{{2}}(:\\d{{2}})?$/;
                        return Array.from(scope.querySelectorAll('[data-testid="tracklist-row"]')).map(row => {{
                            const titleElem = row.querySelector('a[data-testid="internal-track-link"] div[dir="auto"]')
                                || row.querySelector('div[dir="auto"]');
                            const artistElems = row.querySelectorAll('a[href*="/artist/"]');
                            const durElem = row.querySelector('div[data-testid="tracklist-row-duration"]');
                            let duration = durElem ? durElem.innerText.trim() : "0:00";
                            if (!duration || duration === "0:00") {{
                                const potentialDurs = Array.from(row.querySelectorAll('div')).filter(d => d.innerText && d.innerText.includes(':'));
                                for (const pd of potentialDurs) {{
                                    const txt = pd.innerText.trim();
                                    if (durRegex.test(txt)) {{
                                        duration = txt;
                                        break;
                                    }}
                                }}
                            }}
                            return {{
                                title: titleElem ? titleElem.innerText.trim() : "Unknown",
                                artists: Array.from(artistElems).map(a => a.innerText.trim()).filter(Boolean).join(", "),
                                duration: duration || "0:00"
                            }};
                        }});
                    }}"""
                )

                for td in extracted:
                    artist = (td.get("artists") or "").strip()
                    title = (td.get("title") or "Unknown").strip()
                    duration = (td.get("duration") or "0:00").strip()
                    tid = f"{artist}_{title}".strip().lower()
                    if not tid or tid in processed_ids:
                        continue
                    processed_ids.add(tid)
                    track = {
                        "artist": artist,
                        "title": title,
                        "duration": duration,
                        "track_num": len(tracks) + 1,
                    }
                    idx = len(tracks)
                    tracks.append(track)
                    if on_track is not None:
                        await _maybe_await(on_track(track, idx))

                current = len(tracks)
                if current == last_count:
                    stable_count += 1
                else:
                    stable_count = 0
                    last_count = current
                    if current > 0:
                        _log(f"PROPAGATED {current} VECTORS...")
        finally:
            await browser.close()

    return playlist_name, tracks
