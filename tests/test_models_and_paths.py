import json
import unicodedata
from pathlib import Path

import pytest

from aether.core.models import (
    AppSettings,
    extract_spotify_urls,
    normalize_spotify_url,
)
from aether.core.paths import (
    resolve_library_dir,
    sanitise_filename,
    sanitise_library_name,
)
from aether.core.settings import SettingsManager, load_checkpoint, save_checkpoint


def test_normalize_spotify_url_variants():
    assert (
        normalize_spotify_url("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M?si=abc123")
        == "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"
    )
    assert (
        normalize_spotify_url("vhttps://open.spotify.com/intl-en/playlist/AbC123?si=xyz")
        == "https://open.spotify.com/playlist/AbC123"
    )
    assert (
        normalize_spotify_url("https://open.spotify.com/intl-de/album/4aawyAB9vmqN3uQ7FjRGTy")
        == "https://open.spotify.com/album/4aawyAB9vmqN3uQ7FjRGTy"
    )
    assert normalize_spotify_url("https://open.spotify.com/track/1234") is None
    assert normalize_spotify_url("https://example.com/playlist/1234") is None
    assert normalize_spotify_url("") is None


def test_extract_spotify_urls_deduplicates_canonical():
    text = (
        "First: https://open.spotify.com/playlist/AAA111?si=one\n"
        "Dup: https://open.spotify.com/intl-fr/playlist/AAA111?si=two\n"
        "Album: https://open.spotify.com/album/BBB222\n"
    )
    assert extract_spotify_urls(text) == [
        "https://open.spotify.com/playlist/AAA111",
        "https://open.spotify.com/album/BBB222",
    ]


def test_sanitise_filename_unicode_unsafe_and_reserved():
    assert sanitise_filename("夜に駆ける.mp3") == "夜に駆ける.mp3"
    assert sanitise_filename("Track: One? <Best> / album.mp3") == "Track_ One_ _Best_ _ album.mp3"
    nfd = "e\u0301dt.mp3"
    assert sanitise_filename(nfd) == unicodedata.normalize("NFC", nfd)
    assert sanitise_filename("CON.mp3") == "_CON.mp3"
    assert sanitise_filename("nul.flac") == "_nul.flac"
    assert sanitise_filename("trailing dots...  ") == "trailing dots"
    assert sanitise_filename("line\nbreak\x01.mp3") == "line_break_.mp3"


def test_sanitise_library_name_and_path_traversal(tmp_path: Path):
    assert sanitise_library_name("../../etc/passwd") == "etcpasswd"
    assert sanitise_library_name("   ...   ") == "Aether_Archive"
    assert sanitise_library_name("My Mix - 2026_v2") == "My Mix - 2026_v2"

    resolved = resolve_library_dir("../../escape", output_root=tmp_path)
    assert resolved.parent == tmp_path.resolve()


def test_settings_manager_migrates_legacy_theme_and_separates_checkpoint(tmp_path: Path):
    legacy = tmp_path / "session_state.json"
    legacy.write_text(json.dumps({"visual_theme": "cyberpunk"}), encoding="utf-8")

    mgr = SettingsManager(base_dir=tmp_path)
    loaded = mgr.load()
    assert loaded.visual_theme == "cyberpunk"

    updated = mgr.update({"library": "Synthwave", "threads": 24, "audio_format": "flac"})
    assert updated.library == "Synthwave"
    assert updated.threads == 24
    assert updated.audio_format == "flac"

    # Saving checkpoint must NOT clobber settings.json
    save_checkpoint({"url": "https://open.spotify.com/playlist/abc", "tracks": []}, base_dir=tmp_path)
    assert load_checkpoint(base_dir=tmp_path)["url"] == "https://open.spotify.com/playlist/abc"
    reloaded = mgr.load()
    assert reloaded.library == "Synthwave"
    assert reloaded.visual_theme == "cyberpunk"


def test_app_settings_validation():
    s = AppSettings.from_dict(
        {
            "visual_theme": "invalid",
            "threads": 999,
            "engine": "quantum",
            "audio_format": "wav",
            "audio_quality": "999",
        }
    )
    assert s.visual_theme == "matrix"
    assert s.threads == 64
    assert s.engine == "cpu"
    assert s.audio_format == "mp3"
    assert s.audio_quality == "320"
