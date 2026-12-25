"""Aether Audio Archivist Pro — thin entrypoint with backward-compatible re-exports.

Architected by Matthew Bubb.
No dependency bootstrapping or network activity happens on import.
"""

from __future__ import annotations

from aether import __version__
from aether.cli import main
from aether.core.bootstrap import bootstrap_dependencies
from aether.core.history import write_failure_log as _write_failure_log
from aether.core.models import (
    BLOCKLIST_TERMS,
    DEFAULT_USER_AGENT,
    DUR_REGEX,
    STATUS_MAP,
    THEMES,
)
from aether.core.paths import sanitise_filename as _sanitise_filename
from aether.core.scraper import scrape_playlist_data
from aether.core.search import (
    is_blocked as _is_blocked,
    parse_duration,
    score_result as _score_result,
)
from aether.core.tagger import fetch_art as _fetch_art
from aether.tui.app import (
    AetherApp,
    Archivist,
    Launchpad,
    MiniSparkline,
    MissionHistoryScreen,
    PlaylistPreviewScreen,
    ResolveFailed,
    ResolveMatchScreen,
    StatsScreen,
    TrackUpdate,
    WatchdogScreen,
    _make_ratio_bar,
    render_status_badge,
)

__all__ = [
    "__version__",
    "main",
    "bootstrap_dependencies",
    "DEFAULT_USER_AGENT",
    "DUR_REGEX",
    "BLOCKLIST_TERMS",
    "STATUS_MAP",
    "THEMES",
    "scrape_playlist_data",
    "parse_duration",
    "_is_blocked",
    "_score_result",
    "_sanitise_filename",
    "_fetch_art",
    "_make_ratio_bar",
    "_write_failure_log",
    "MiniSparkline",
    "render_status_badge",
    "TrackUpdate",
    "ResolveFailed",
    "Launchpad",
    "WatchdogScreen",
    "PlaylistPreviewScreen",
    "Archivist",
    "MissionHistoryScreen",
    "ResolveMatchScreen",
    "StatsScreen",
    "AetherApp",
]

if __name__ == "__main__":
    raise SystemExit(main())
