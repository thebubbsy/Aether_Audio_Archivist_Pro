from pathlib import Path
from unittest.mock import MagicMock

from Aether_Audio_Archivist_Pro import (
    AetherApp,
    Launchpad,
    MiniSparkline,
    _make_ratio_bar,
    render_status_badge,
)


def test_css_variables_and_theme_switching(tmp_path: Path):
    app = AetherApp(settings_dir=tmp_path)
    v = app.get_css_variables()
    assert app.visual_theme == "win2k"
    assert v["accent"] == "#0a246a"
    assert v["input_bg"] == "#ffffff"
    assert "$accent" in AetherApp.DEFAULT_CSS
    assert "$bg" in AetherApp.DEFAULT_CSS
    assert "$surface" in AetherApp.DEFAULT_CSS
    assert "$text" in AetherApp.DEFAULT_CSS
    assert "$dim" in AetherApp.DEFAULT_CSS

    app.visual_theme = "cyberpunk"
    app.save_session_state()
    v2 = app.get_css_variables()
    assert v2["accent"] == "#00f5d4"

    app2 = AetherApp(settings_dir=tmp_path)
    assert app2.visual_theme == "cyberpunk"

    app2.visual_theme = "matrix"
    assert app2.get_css_variables()["accent"] == "#00e676"


def test_badge_ratio_and_sparkline():
    badge = render_status_badge("COMPLETE")
    assert "DONE" in badge.plain
    bar = _make_ratio_bar(3, 1, 1, 5, width=20)
    assert len(bar.plain) == 20
    spark = MiniSparkline()
    spark.set_buckets([0, 1, 3, 2])
    assert len(spark._buckets) == 4


def _make_mock_launchpad(url: str, threads: str = "16", engine: str = "cpu", library: str = "MyLib"):
    lp = Launchpad()
    mock_app = MagicMock()
    mock_app.visual_theme = "matrix"

    widgets = {
        "#url-input": MagicMock(value=url),
        "#threads-input": MagicMock(value=threads),
        "#engine-select": MagicMock(value=engine),
        "#library-input": MagicMock(value=library),
        "#theme-select": MagicMock(value="matrix"),
        "#format-select": MagicMock(value="mp3"),
        "#quality-select": MagicMock(value="320"),
        "#output-dir-input": MagicMock(value=""),
        "#include-rec-chk": MagicMock(value=False),
    }
    lp.query_one = lambda selector, *_args, **_kw: widgets[selector]  # type: ignore[method-assign]
    return lp, mock_app


def test_launchpad_validation_empty_and_invalid_url(monkeypatch):
    lp, mock_app = _make_mock_launchpad("")
    monkeypatch.setattr(Launchpad, "app", property(lambda self: mock_app))
    lp.start_archivist()
    mock_app.notify.assert_called_with("CRITICAL: SOURCE URL MISSING", severity="error")
    mock_app.push_screen.assert_not_called()

    lp2, mock_app2 = _make_mock_launchpad("https://example.com/not-spotify")
    monkeypatch.setattr(Launchpad, "app", property(lambda self: mock_app2))
    lp2.start_archivist()
    mock_app2.notify.assert_called_with("ERROR: Must be a Spotify PLAYLIST or ALBUM URL", severity="error")
    mock_app2.push_screen.assert_not_called()


def test_launchpad_validation_valid_playlist_and_invalid_threads(monkeypatch):
    lp, mock_app = _make_mock_launchpad(
        "https://open.spotify.com/intl-en/playlist/AbC123?si=xyz",
        threads="oops",
        engine="gpu",
    )
    monkeypatch.setattr(Launchpad, "app", property(lambda self: mock_app))
    captured = {}

    class FakeArchivist:
        def __init__(self, *args, **kwargs):
            captured["args"] = args
            captured["kwargs"] = kwargs

    monkeypatch.setattr("aether.tui.app.Archivist", FakeArchivist)
    lp.start_archivist()
    mock_app.push_screen.assert_called_once()
    assert captured["args"][0] == "https://open.spotify.com/playlist/AbC123"
    assert captured["args"][2] == 16
    assert captured["args"][3] == "gpu"
