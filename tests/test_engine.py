import asyncio
from pathlib import Path

import pytest

from aether.core.engine import ArchivistEngine, WatchdogEngine


class _FakeSearcher:
    def __init__(self, responses):
        self._responses = responses

    async def search_and_score(self, track, on_log=None, score_threshold=0.15):
        return self._responses.get(track["title"], [])


class _FakeDownloader:
    def output_filename(self, track):
        return f"{track['artist']} - {track['title']}.mp3"

    async def download_with_retry(self, index, track, best, target_dir, on_speed=None, on_log=None, cancel_event=None):
        p = target_dir / f"tmp_{index}_{best.get('id', 'x')}.mp3"
        p.write_bytes(b"audio-bytes-12345")
        return p


def _fake_tagger(temp_path: Path, dest_path: Path, track, best, library, index, audio_format="mp3"):
    temp_path.replace(dest_path)
    return True, None


@pytest.mark.asyncio
async def test_archivist_engine_preserves_pre_tracks_selection_and_closes_once(tmp_path: Path):
    events = []

    async def on_event(name, data):
        events.append((name, data))

    searcher = _FakeSearcher(
        {
            "Keep": [(0.9, {"id": "k1", "url": "https://youtu.be/k1", "title": "Keep"})],
            "SkipMe": [(0.9, {"id": "s1", "url": "https://youtu.be/s1", "title": "SkipMe"})],
        }
    )

    eng = ArchivistEngine(
        url="https://open.spotify.com/playlist/test123",
        library="TestLib",
        threads=4,
        output_root=tmp_path / "out",
        auto_open_folder=False,
        auto_ingest=True,
        pre_tracks=[
            {"artist": "Art1", "title": "Keep", "duration": "3:00", "selected": True},
            {"artist": "Art2", "title": "SkipMe", "duration": "3:00", "selected": False},
        ],
        on_event=on_event,
        base_dir=tmp_path / "data",
        searcher=searcher,
        downloader=_FakeDownloader(),
        tagger_fn=_fake_tagger,
    )

    await eng.start_harvest()
    # Wait for mission_complete event
    for _ in range(100):
        if any(name == "mission_complete" for name, _ in events):
            break
        await asyncio.sleep(0.05)

    completions = [e for e in events if e[0] == "mission_complete"]
    assert len(completions) == 1
    assert eng.stats["total"] == 1
    assert eng.stats["complete"] == 1
    assert (tmp_path / "out" / "TestLib" / "Art1 - Keep.mp3").exists()
    assert not (tmp_path / "out" / "TestLib" / "Art2 - SkipMe.mp3").exists()


@pytest.mark.asyncio
async def test_archivist_ambiguity_skip_does_not_deadlock(tmp_path: Path):
    req_holder = {}
    done_event = asyncio.Event()

    async def on_event(name, data):
        if name == "ambiguity_request":
            req_holder["id"] = data["request_id"]
            # Simulate user clicking [0] SKIP immediately
            assert eng.resolve_ambiguity(data["request_id"], choice_index=0) is True
        elif name == "mission_complete":
            done_event.set()

    searcher = _FakeSearcher(
        {
            "Ambiguous": [
                (0.32, {"id": "a1", "title": "Cand 1", "duration": 200, "url": "https://youtu.be/a1"}),
                (0.30, {"id": "a2", "title": "Cand 2", "duration": 205, "url": "https://youtu.be/a2"}),
            ]
        }
    )

    eng = ArchivistEngine(
        url="https://open.spotify.com/playlist/ambig",
        library="AmbigLib",
        threads=2,
        output_root=tmp_path / "out",
        auto_open_folder=False,
        auto_ingest=True,
        pre_tracks=[{"artist": "X", "title": "Ambiguous", "duration": "3:20", "selected": True}],
        on_event=on_event,
        base_dir=tmp_path / "data",
        searcher=searcher,
        downloader=_FakeDownloader(),
        tagger_fn=_fake_tagger,
    )

    await eng.start_harvest()
    await asyncio.wait_for(done_event.wait(), timeout=5.0)
    assert "id" in req_holder
    assert eng.stats["no_match"] == 1
    assert eng.tracks[0]["status"] == "NO MATCH"


@pytest.mark.asyncio
async def test_watchdog_engine_deduplicates_scans_and_removes():
    events = []

    async def fake_scraper(url):
        await asyncio.sleep(0.02)
        return "Sample Playlist", [{"artist": "A", "title": "B", "duration": "2:00"}]

    async def fake_history():
        return [
            "https://open.spotify.com/playlist/AAA111?si=1",
            "https://open.spotify.com/intl-en/playlist/AAA111?si=2",
        ]

    async def fake_clip():
        return ""

    async def on_event(name, data):
        events.append((name, data))

    wd = WatchdogEngine(
        on_event=on_event,
        scraper_fn=fake_scraper,
        clipboard_reader=fake_clip,
        history_scanner=fake_history,
        poll_interval=10.0,
    )
    await wd.start(scan_history_first=True)
    await asyncio.sleep(0.15)
    assert len(wd.entries) == 1
    assert wd.entries[0]["status"] == "QUEUED"
    assert wd.entries[0]["name"] == "Sample Playlist"

    await wd.mark_processing(0)
    assert wd.entries[0]["status"] == "PROCESSING"
    await wd.mark_finished(0, "CANCELLED")
    assert wd.entries[0]["status"] == "CANCELLED"
    assert await wd.remove(0) is True
    await wd.stop()
