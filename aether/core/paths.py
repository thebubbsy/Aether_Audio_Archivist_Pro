"""Cross-platform path resolution, filename sanitization, and folder helpers."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import unicodedata
from pathlib import Path

_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_UNSAFE_FILENAME_CHARS = set('<>:"/\\|?*')
_LIBRARY_ALLOWED_RE = re.compile(r"[^A-Za-z0-9 _-]+")


def _is_dir_writable(path: Path) -> bool:
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".aether_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def get_platform_appdata_dir() -> Path:
    """Return OS-standard per-user data directory for Aether Archivist."""
    if sys.platform == "win32":
        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            return Path(local_app_data) / "AetherArchivist"
        return Path.home() / "AppData" / "Local" / "AetherArchivist"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "AetherArchivist"
    xdg_data = os.environ.get("XDG_DATA_HOME")
    if xdg_data:
        return Path(xdg_data) / "AetherArchivist"
    return Path.home() / ".local" / "share" / "AetherArchivist"


def get_app_data_dir() -> Path:
    """Resolve writable data directory.

    Priority:
    1. AETHER_DATA_DIR environment variable
    2. Portable directory (executable parent when frozen, repo root otherwise) if writable
       (skipped when frozen inside a system/temp directory like Temp or Program Files)
    3. OS-standard per-user AppData directory
    """
    override = os.environ.get("AETHER_DATA_DIR")
    if override:
        target = Path(override).expanduser().resolve()
        target.mkdir(parents=True, exist_ok=True)
        return target

    if getattr(sys, "frozen", False):
        candidate = Path(sys.executable).resolve().parent
        # Avoid scattering data files inside extracted engine cache dirs or Program Files
        lower_str = str(candidate).lower()
        in_engine_cache = "aetherarchivist" in lower_str and "engine" in lower_str
        in_program_files = "program files" in lower_str
        if not in_engine_cache and not in_program_files and _is_dir_writable(candidate):
            return candidate
    else:
        repo_root = Path(__file__).resolve().parents[2]
        if _is_dir_writable(repo_root):
            return repo_root

    fallback = get_platform_appdata_dir()
    fallback.mkdir(parents=True, exist_ok=True)
    return fallback


def sanitise_filename(name: str) -> str:
    """NFC-normalized, filesystem-safe filename preservation for Windows/POSIX."""
    normalized = unicodedata.normalize("NFC", str(name or ""))
    cleaned = "".join(
        "_" if (c in _UNSAFE_FILENAME_CHARS or ord(c) < 32) else c
        for c in normalized
    )
    cleaned = cleaned.strip().rstrip(" .")
    if not cleaned:
        return "untitled"

    p = Path(cleaned)
    stem = p.stem
    suffix = p.suffix
    if stem.upper() in _WINDOWS_RESERVED_NAMES:
        cleaned = f"_{stem}{suffix}"

    # Handle case where filename has no extension and matches a reserved name
    if cleaned.upper() in _WINDOWS_RESERVED_NAMES:
        cleaned = f"_{cleaned}"

    return cleaned


def sanitise_library_name(library: str | None) -> str:
    """Keep library directory name safe and free of traversal sequences."""
    raw = str(library or "").replace("..", " ")
    cleaned = _LIBRARY_ALLOWED_RE.sub("", raw).strip(" ._-")
    return cleaned or "Aether_Archive"


def resolve_library_dir(
    library: str | None,
    output_root: str | Path | None = None,
) -> Path:
    """Resolve library folder safely inside output_root (or <data_dir>/Audio_Libraries)."""
    safe_lib = sanitise_library_name(library)
    if output_root and str(output_root).strip():
        root = Path(output_root).expanduser().resolve()
    else:
        root = (get_app_data_dir() / "Audio_Libraries").resolve()

    target = (root / safe_lib).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Library path escapes output root: {library!r}") from exc

    target.mkdir(parents=True, exist_ok=True)
    return target


def open_directory(path: Path | str) -> bool:
    """Open a directory in the OS file explorer without crashing on headless systems."""
    target = Path(path).resolve()
    if not target.exists():
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError:
            return False

    try:
        if sys.platform == "win32":
            os.startfile(str(target))  # type: ignore[attr-defined]
            return True
        if sys.platform == "darwin":
            subprocess.Popen(
                ["open", str(target)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        subprocess.Popen(
            ["xdg-open", str(target)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        return False
