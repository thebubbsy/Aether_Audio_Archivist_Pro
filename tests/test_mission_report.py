from pathlib import Path

from aether.core.history import (
    build_mission_report,
    compute_mission_metrics,
    delete_mission_entry,
    load_mission_history,
    save_mission_report,
    write_failure_log,
)


def test_compute_mission_metrics_happy_and_zero_complete():
    tracks = [
        {"artist": "A1", "title": "T1"},
        {"artist": "A2", "title": "T2"},
        {"artist": "A3", "title": "T3"},
    ]
    m = compute_mission_metrics(
        stats={"total": 3, "complete": 2, "no_match": 1, "failed": 0},
        track_times={0: 10.0, 1: 20.0},
        track_sizes={0: 1000, 1: 5000},
        harvest_dur=5.0,
        ingest_dur=30.0,
        tracks=tracks,
    )
    assert m["success_rate"] == 66.7
    assert m["avg_time_per_song"] == 15.0
    assert m["largest_size_bytes"] == 5000
    assert m["largest_track"] == "A2 - T2"
    assert m["fastest_track"] == "A1 - T1"

    zero = compute_mission_metrics(
        stats={"total": 2, "complete": 0, "no_match": 2, "failed": 0},
        harvest_dur=2.0,
        ingest_dur=10.0,
        tracks=[],
    )
    assert zero["avg_time_per_song"] == 10.0
    assert zero["largest_size_bytes"] == 0


def test_mission_history_save_sort_and_delete(tmp_path: Path):
    r1 = build_mission_report(
        url="https://open.spotify.com/playlist/111",
        library="Lib1",
        engine="cpu",
        stats={"total": 2, "complete": 2, "no_match": 0, "failed": 0},
        track_times={0: 1.0, 1: 2.0},
        track_sizes={0: 100, 1: 400},
        harvest_dur=1.0,
        ingest_dur=3.0,
        tracks=[{"artist": "A", "title": "One"}, {"artist": "B", "title": "Two"}],
    )
    r1["timestamp"] = "2026-01-01T10:00:00"
    r2 = dict(r1)
    r2["library"] = "Lib2"
    r2["timestamp"] = "2026-01-02T10:00:00"

    save_mission_report(r1, base_dir=tmp_path)
    save_mission_report(r2, base_dir=tmp_path)

    loaded = load_mission_history(base_dir=tmp_path)
    assert [e["library"] for e in loaded] == ["Lib2", "Lib1"]

    assert delete_mission_entry("2026-01-02T10:00:00", base_dir=tmp_path) is True
    assert delete_mission_entry("missing", base_dir=tmp_path) is False
    assert len(load_mission_history(base_dir=tmp_path)) == 1


def test_write_failure_log(tmp_path: Path):
    p = write_failure_log({"phase": "download", "error": "boom"}, base_dir=tmp_path)
    assert p.exists()
