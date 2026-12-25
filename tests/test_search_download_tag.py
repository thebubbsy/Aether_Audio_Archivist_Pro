from pathlib import Path
from unittest.mock import patch

import pytest

from aether.core.downloader import (
    AudioDownloader,
    build_ydl_opts,
    cleanup_temp_files,
    make_temp_stem,
)
from aether.core.search import (
    SearchCache,
    YouTubeSearcher,
    is_blocked,
    parse_duration,
    score_result,
)
from aether.core.tagger import tag_and_move


def test_parse_duration():
    assert parse_duration("3:45") == 225
    assert parse_duration("1:00:00") == 3600
    assert parse_duration("invalid") == 0
    assert parse_duration("") == 0
    assert parse_duration(None) == 0


def test_is_blocked():
    assert is_blocked("1 Hour Study Mix") is True
    assert is_blocked("Artist - Song (Karaoke Version)") is True
    assert is_blocked("Artist - Song (Official Audio)") is False


def test_score_result_multi_artist_and_penalties():
    track = {"artist": "Daft Punk, Pharrell Williams", "title": "Get Lucky", "duration": "4:08"}
    official = {
        "title": "Daft Punk - Get Lucky (Official Audio)",
        "duration": 248,
        "view_count": 50_000_000,
        "channel": "Daft Punk",
        "channel_is_verified": True,
    }
    cover = {
        "title": "Get Lucky (Acoustic Cover)",
        "duration": 248,
        "view_count": 500_000,
        "channel": "Random Singer",
        "channel_is_verified": False,
    }
    assert score_result(official, track, 248) > score_result(cover, track, 248)
    assert score_result(official, track, 248) > 0.7


def test_search_cache_is_bounded():
    cache = SearchCache(max_size=2)
    cache.set("q1", [{"id": "1"}])
    cache.set("q2", [{"id": "2"}])
    cache.set("q3", [{"id": "3"}])
    assert len(cache) == 2
    assert cache.get("q1") is None
    assert cache.get("q2") == [{"id": "2"}]
    assert cache.get("q3") == [{"id": "3"}]


@pytest.mark.asyncio
async def test_searcher_continues_fallback_when_first_query_blocked():
    searcher = YouTubeSearcher(search_concurrency=2)
    calls = []

    async def fake_search(q: str):
        calls.append(q)
        if len(calls) == 1:
            return [{"id": "bad", "title": "Full Album Mix 1 Hour", "duration": 3600}]
        return [
            {
                "id": "good1",
                "title": "Daft Punk - Instant Crush (Official Audio)",
                "duration": 337,
                "view_count": 100_000_000,
                "channel": "Daft Punk",
                "channel_is_verified": True,
            }
        ]

    searcher.perform_youtube_search = fake_search  # type: ignore[method-assign]
    scored = await searcher.search_and_score(
        {"artist": "Daft Punk", "title": "Instant Crush", "duration": "5:37"}
    )
    assert len(calls) >= 2
    assert scored and scored[0][1]["id"] == "good1"


def test_temp_stem_uniqueness_and_cleanup(tmp_path: Path):
    s0 = make_temp_stem(tmp_path, 0, "abc123")
    s1 = make_temp_stem(tmp_path, 1, "abc123")
    assert s0 != s1

    (tmp_path / f"{s0.name}.webm").write_bytes(b"1")
    (tmp_path / f"{s0.name}.mp3").write_bytes(b"2")
    (tmp_path / "keep.mp3").write_bytes(b"3")

    removed = cleanup_temp_files(tmp_path, s0.name)
    assert removed == 2
    assert (tmp_path / "keep.mp3").exists()


def test_build_ydl_opts_formats(tmp_path: Path):
    opts_mp3 = build_ydl_opts(tmp_path / "x", audio_format="mp3", audio_quality="320")
    assert opts_mp3["postprocessors"][0]["preferredcodec"] == "mp3"
    assert opts_mp3["postprocessors"][0]["preferredquality"] == "320"

    opts_flac = build_ydl_opts(tmp_path / "x", audio_format="flac", audio_quality="320")
    assert opts_flac["postprocessors"][0]["preferredcodec"] == "flac"
    assert opts_flac["postprocessors"][0]["preferredquality"] == "0"


@pytest.mark.asyncio
async def test_downloader_retries_and_cleans_up_on_failure(tmp_path: Path):
    dl = AudioDownloader(audio_format="mp3", max_retries=2)
    attempts = 0

    async def fail_once(url, out_stem, hook, on_log=None):
        nonlocal attempts
        attempts += 1
        out_stem.with_suffix(".part").write_bytes(b"partial")
        return False

    dl._download_once = fail_once  # type: ignore[method-assign]
    with patch("asyncio.sleep", return_value=None):
        res = await dl.download_with_retry(
            0, {"artist": "A", "title": "B"}, {"id": "vid1", "url": "https://youtu.be/vid1"}, tmp_path
        )
    assert res is None
    assert attempts == 2
    assert list(tmp_path.glob("tmp_*")) == []


def test_tag_and_move_without_mutagen_failure(tmp_path: Path):
    src = tmp_path / "tmp_0_id.mp3"
    dst = tmp_path / "Artist - Track.mp3"
    src.write_bytes(b"not-a-real-mp3")

    with patch("aether.core.tagger.MUTAGEN_OK", False):
        ok, err = tag_and_move(src, dst, {"artist": "Artist", "title": "Track"}, {}, "Lib", 0)
    assert ok is True
    assert err is None
    assert dst.exists()
    assert not src.exists()
