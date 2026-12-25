"""Persistent settings and mission recovery checkpoint storage."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from aether.core.models import AppSettings
from aether.core.paths import get_app_data_dir

SETTINGS_FILENAME = "settings.json"
LEGACY_STATE_FILENAME = "session_state.json"
CHECKPOINT_FILENAME = "session_checkpoint.json"


def _atomic_write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    tmp_path.replace(path)


class SettingsManager:
    """Manages user preferences separately from transient mission checkpoints."""

    def __init__(self, base_dir: Path | None = None) -> None:
        self.base_dir = Path(base_dir) if base_dir is not None else get_app_data_dir()
        self.settings_path = self.base_dir / SETTINGS_FILENAME
        self.legacy_state_path = self.base_dir / LEGACY_STATE_FILENAME

    def load(self) -> AppSettings:
        """Load settings from settings.json, migrating legacy session_state.json theme."""
        if self.settings_path.exists():
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                return AppSettings.from_dict(raw)
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                return AppSettings()

        if self.legacy_state_path.exists():
            try:
                with open(self.legacy_state_path, "r", encoding="utf-8") as f:
                    legacy = json.load(f)
                if isinstance(legacy, dict) and "visual_theme" in legacy:
                    return AppSettings.from_dict({"visual_theme": legacy["visual_theme"]})
            except (OSError, json.JSONDecodeError, UnicodeDecodeError):
                pass

        return AppSettings()

    def save(self, settings: AppSettings) -> Path:
        """Validate and persist AppSettings atomically."""
        settings.validate()
        _atomic_write_json(self.settings_path, settings.to_dict())
        return self.settings_path

    def update(self, patch: dict[str, Any]) -> AppSettings:
        """Merge partial updates into stored settings and persist."""
        current = self.load().to_dict()
        for key, value in patch.items():
            if key in current and value is not None:
                current[key] = value
        updated = AppSettings.from_dict(current)
        self.save(updated)
        return updated


def save_checkpoint(state: dict[str, Any], base_dir: Path | None = None) -> Path:
    """Persist transient mission progress to session_checkpoint.json."""
    target_dir = Path(base_dir) if base_dir is not None else get_app_data_dir()
    path = target_dir / CHECKPOINT_FILENAME
    _atomic_write_json(path, state)
    return path


def load_checkpoint(base_dir: Path | None = None) -> dict[str, Any] | None:
    """Load last saved mission checkpoint, or None if absent/unreadable."""
    target_dir = Path(base_dir) if base_dir is not None else get_app_data_dir()
    path = target_dir / CHECKPOINT_FILENAME
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None
