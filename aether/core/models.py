"""Shared constants, data models, themes, and Spotify URL utilities."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)

DUR_REGEX = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")

SPOTIFY_URL_PATTERN = re.compile(
    r"https?://open\.spotify\.com/(?:intl-[a-zA-Z-]+/)?(playlist|album)/([A-Za-z0-9]+)"
)

BLOCKLIST_TERMS = frozenset(
    [
        "podcast",
        "mix",
        "compilation",
        "full album",
        "hour",
        "hrs",
        "mashup",
        "megamix",
        "medley",
        "karaoke",
        "instrumental only",
    ]
)

STATUS_MAP: dict[str, tuple[str, str]] = {
    "WAITING FOR PROPAGATION": ("[ WAIT ]", "yellow"),
    "MATCHING": ("[ SRCH ]", "cyan"),
    "QUEUED": ("[ REDY ]", "bright_white"),
    "ARCHIVING": ("[ ARCH ]", "bright_cyan"),
    "COMPLETE": ("[ DONE ]", "bright_green"),
    "FAILED": ("[ FAIL ]", "bright_red"),
    "NO MATCH": ("[ MISS ]", "orange1"),
    "AWAITING USER DECISION": ("[ USER ]", "bright_yellow"),
    "ALREADY ARCHIVED": ("[ SKIP ]", "green"),
    "CANCELLED": ("[ CANC ]", "magenta"),
}

THEMES: dict[str, dict[str, str]] = {
    "matrix": {
        "bg": "#050505",
        "surface": "#0a0a0a",
        "accent": "#00ff00",
        "text": "#00ff00",
        "dim": "#004400",
    },
    "cyberpunk": {
        "bg": "#0d0221",
        "surface": "#0f084b",
        "accent": "#00f5d4",
        "text": "#fee440",
        "dim": "#9b5de5",
    },
    "molten": {
        "bg": "#1a0f0f",
        "surface": "#2d1616",
        "accent": "#ff4d4d",
        "text": "#ffcc00",
        "dim": "#800000",
    },
}

AUDIO_FORMATS: tuple[str, ...] = ("mp3", "m4a", "flac")
AUDIO_QUALITIES: tuple[str, ...] = ("320", "0", "192")
ENGINES: tuple[str, ...] = ("cpu", "gpu")


@dataclass
class AppSettings:
    """Persistent user preferences stored in settings.json."""

    visual_theme: str = "matrix"
    library: str = "Aether_Archive"
    threads: int = 16
    engine: str = "cpu"
    audio_format: str = "mp3"
    audio_quality: str = "320"
    output_dir: str = ""
    include_recommended: bool = False
    auto_open_folder: bool = True

    def validate(self) -> "AppSettings":
        """Clamp and normalize setting values to valid options."""
        if self.visual_theme not in THEMES:
            self.visual_theme = "matrix"
        self.library = str(self.library or "Aether_Archive").strip() or "Aether_Archive"
        try:
            self.threads = max(1, min(64, int(self.threads)))
        except (TypeError, ValueError):
            self.threads = 16
        if self.engine not in ENGINES:
            self.engine = "cpu"
        if self.audio_format not in AUDIO_FORMATS:
            self.audio_format = "mp3"
        if str(self.audio_quality) not in AUDIO_QUALITIES:
            self.audio_quality = "320"
        else:
            self.audio_quality = str(self.audio_quality)
        self.output_dir = str(self.output_dir or "").strip()
        self.include_recommended = bool(self.include_recommended)
        self.auto_open_folder = bool(self.auto_open_folder)
        return self

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "AppSettings":
        if not isinstance(data, dict):
            return cls()
        kwargs: dict[str, Any] = {}
        for field_name in cls.__dataclass_fields__:
            if field_name in data and data[field_name] is not None:
                kwargs[field_name] = data[field_name]
        return cls(**kwargs).validate()


def normalize_spotify_url(raw: str | None) -> str | None:
    """Extract and canonicalize a Spotify playlist or album URL.

    Strips accidental leading characters (e.g. 'vhttps://...'), locale segments
    such as '/intl-en/', and tracking query parameters such as '?si=...'.
    """
    if not raw or not isinstance(raw, str):
        return None
    match = SPOTIFY_URL_PATTERN.search(raw.strip())
    if not match:
        return None
    kind, item_id = match.group(1).lower(), match.group(2)
    return f"https://open.spotify.com/{kind}/{item_id}"


def extract_spotify_urls(text: str | None) -> list[str]:
    """Return deduplicated canonical Spotify playlist/album URLs in order."""
    if not text or not isinstance(text, str):
        return []
    seen: set[str] = set()
    urls: list[str] = []
    for match in SPOTIFY_URL_PATTERN.finditer(text):
        canonical = f"https://open.spotify.com/{match.group(1).lower()}/{match.group(2)}"
        if canonical not in seen:
            seen.add(canonical)
            urls.append(canonical)
    return urls
