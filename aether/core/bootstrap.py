"""Explicit runtime dependency detection and bootstrapping (never run at import)."""

from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from io import BytesIO
from pathlib import Path
from typing import Any, Callable

from aether.core.paths import get_app_data_dir, get_platform_appdata_dir

ProgressCallback = Callable[[str, str, int | None], None]

FFMPEG_WIN_URL = (
    "https://github.com/ffbinaries/ffbinaries-prebuilt/releases/download/"
    "v4.4.1/ffmpeg-4.4.1-win-64.zip"
)
FFPROBE_WIN_URL = (
    "https://github.com/ffbinaries/ffbinaries-prebuilt/releases/download/"
    "v4.4.1/ffprobe-4.4.1-win-64.zip"
)


def subprocess_no_window_kwargs() -> dict[str, Any]:
    """Suppress console window flashing when spawning helpers from a GUI on Windows."""
    if sys.platform == "win32":
        flag = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        if flag:
            return {"creationflags": flag}
    return {}


def _emit(
    progress_cb: ProgressCallback | None,
    stage: str,
    message: str,
    percent: int | None = None,
) -> None:
    if progress_cb is not None:
        progress_cb(stage, message, percent)


def _prepend_path(directory: Path) -> None:
    dir_str = str(directory)
    current = os.environ.get("PATH", "")
    parts = current.split(os.pathsep) if current else []
    if dir_str not in parts:
        os.environ["PATH"] = dir_str + (os.pathsep + current if current else "")


def detect_ffmpeg() -> tuple[str | None, str | None]:
    """Locate ffmpeg and ffprobe across frozen bundle, PATH, and AppData cache."""
    ffmpeg_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    ffprobe_name = "ffprobe.exe" if sys.platform == "win32" else "ffprobe"

    candidates: list[Path] = []
    if getattr(sys, "frozen", False):
        bundle_dir = (
            Path(sys._MEIPASS)  # type: ignore[attr-defined]
            if hasattr(sys, "_MEIPASS")
            else Path(sys.executable).resolve().parent
        )
        candidates.append(bundle_dir / "ffmpeg_bundle")
        candidates.append(Path(sys.executable).resolve().parent / "ffmpeg_bundle")

    candidates.append(get_platform_appdata_dir() / "ffmpeg")

    ffmpeg_path = None
    ffprobe_path = None

    for folder in candidates:
        f_exe = folder / ffmpeg_name
        p_exe = folder / ffprobe_name
        if f_exe.exists() and p_exe.exists():
            _prepend_path(folder)
            return str(f_exe), str(p_exe)
        if f_exe.exists() and ffmpeg_path is None:
            _prepend_path(folder)
            ffmpeg_path = str(f_exe)
        if p_exe.exists() and ffprobe_path is None:
            _prepend_path(folder)
            ffprobe_path = str(p_exe)

    ffmpeg_path = ffmpeg_path or shutil.which("ffmpeg")
    ffprobe_path = ffprobe_path or shutil.which("ffprobe")
    return ffmpeg_path, ffprobe_path


def detect_cuda(ffmpeg_path: str | None = None) -> bool:
    """Check whether NVIDIA CUDA acceleration appears available."""
    try:
        smi = shutil.which("nvidia-smi")
        if smi:
            res = subprocess.run(
                [smi, "--query-gpu=name", "--format=csv,noheader"],
                capture_output=True,
                text=True,
                timeout=5,
                **subprocess_no_window_kwargs(),
            )
            if res.returncode == 0 and res.stdout.strip():
                if not ffmpeg_path:
                    return True
                hw = subprocess.run(
                    [ffmpeg_path, "-hide_banner", "-hwaccels"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    **subprocess_no_window_kwargs(),
                )
                return hw.returncode == 0 and "cuda" in hw.stdout.lower()
    except Exception:
        pass
    return False


def _download_zip_member(
    url: str,
    member_name: str,
    dest_dir: Path,
    progress_cb: ProgressCallback | None = None,
    stage: str = "ffmpeg",
    label: str = "",
) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    buf = BytesIO()
    with urllib.request.urlopen(req, timeout=120) as resp:
        total_hdr = resp.headers.get("Content-Length")
        total = int(total_hdr) if total_hdr and total_hdr.isdigit() else 0
        downloaded = 0
        last_pct = -1
        while True:
            chunk = resp.read(256 * 1024)
            if not chunk:
                break
            buf.write(chunk)
            downloaded += len(chunk)
            if total > 0:
                pct = min(99, int((downloaded / total) * 100))
                if pct != last_pct and pct % 5 == 0:
                    last_pct = pct
                    _emit(progress_cb, stage, f"Downloading {label}... {pct}%", pct)

    buf.seek(0)
    target = dest_dir / member_name
    tmp_target = dest_dir / f"{member_name}.tmp"
    with zipfile.ZipFile(buf) as zf:
        with zf.open(member_name) as src, open(tmp_target, "wb") as dst:
            shutil.copyfileobj(src, dst)
    tmp_target.replace(target)
    return target


def ensure_ffmpeg(
    progress_cb: ProgressCallback | None = None,
    install_missing: bool = True,
) -> tuple[bool, str | None, str | None]:
    """Ensure ffmpeg and ffprobe are available; auto-download only on Windows."""
    ffmpeg_path, ffprobe_path = detect_ffmpeg()
    if ffmpeg_path and ffprobe_path:
        _emit(progress_cb, "ffmpeg", "FFmpeg ready", 100)
        return True, ffmpeg_path, ffprobe_path

    if not install_missing or sys.platform != "win32":
        _emit(progress_cb, "ffmpeg", "FFmpeg not found on PATH", 0)
        return False, ffmpeg_path, ffprobe_path

    cache_dir = get_platform_appdata_dir() / "ffmpeg"
    try:
        if not ffmpeg_path:
            _emit(progress_cb, "ffmpeg", "Downloading FFmpeg...", 0)
            extracted = _download_zip_member(
                FFMPEG_WIN_URL, "ffmpeg.exe", cache_dir, progress_cb, "ffmpeg", "FFmpeg"
            )
            ffmpeg_path = str(extracted)
        if not ffprobe_path:
            _emit(progress_cb, "ffmpeg", "Downloading FFprobe...", 50)
            extracted = _download_zip_member(
                FFPROBE_WIN_URL, "ffprobe.exe", cache_dir, progress_cb, "ffmpeg", "FFprobe"
            )
            ffprobe_path = str(extracted)
        _prepend_path(cache_dir)
        _emit(progress_cb, "ffmpeg", "FFmpeg ready", 100)
        return True, ffmpeg_path, ffprobe_path
    except Exception as exc:
        _emit(progress_cb, "ffmpeg", f"FFmpeg bootstrap failed: {exc}", 0)
        return False, ffmpeg_path, ffprobe_path


def _resolve_playwright_browsers_path() -> Path | None:
    """Keep existing PLAYWRIGHT_BROWSERS_PATH or bundled dir; default on Windows."""
    env_path = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env_path and env_path != "0":
        p = Path(env_path)
        if p.exists():
            return p

    if getattr(sys, "frozen", False):
        bundle_dir = (
            Path(sys._MEIPASS)  # type: ignore[attr-defined]
            if hasattr(sys, "_MEIPASS")
            else Path(sys.executable).resolve().parent
        )
        bundled_browser = bundle_dir / "playwright_browser"
        if bundled_browser.exists():
            os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(bundled_browser)
            return bundled_browser

    if sys.platform == "win32":
        local_pw = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "ms-playwright"
        local_pw.mkdir(parents=True, exist_ok=True)
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(local_pw)
        return local_pw

    return None


def _run_playwright_install(env: dict[str, str] | None = None) -> None:
    """Install Playwright Chromium using bundled driver when frozen or python -m otherwise."""
    kwargs = subprocess_no_window_kwargs()
    if getattr(sys, "frozen", False):
        from playwright._impl._driver import compute_driver_executable, get_driver_env

        driver = compute_driver_executable()
        if isinstance(driver, (tuple, list)):
            cmd = [str(x) for x in driver] + ["install", "chromium"]
        else:
            cmd = [str(driver), "install", "chromium"]
        driver_env = get_driver_env()
        if env:
            driver_env.update(env)
        subprocess.run(cmd, env=driver_env, check=True, **kwargs)
    else:
        proc_env = os.environ.copy()
        if env:
            proc_env.update(env)
        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            env=proc_env,
            check=True,
            **kwargs,
        )


def _check_chromium_launchable() -> bool:
    async def _probe() -> bool:
        from playwright.async_api import async_playwright

        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            try:
                return True
            finally:
                await browser.close()

    try:
        asyncio.get_running_loop()
        # Running inside an active event loop; perform probe in a clean worker thread
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(lambda: asyncio.run(_probe())).result(timeout=30)
    except RuntimeError:
        return asyncio.run(_probe())


def ensure_playwright_chromium(
    progress_cb: ProgressCallback | None = None,
    install_missing: bool = True,
) -> bool:
    """Verify Playwright Chromium is launchable, installing it on demand if requested."""
    browsers_path = _resolve_playwright_browsers_path()
    try:
        if _check_chromium_launchable():
            _emit(progress_cb, "playwright", "Chromium ready", 100)
            return True
    except Exception:
        pass

    if not install_missing:
        _emit(progress_cb, "playwright", "Chromium missing", 0)
        return False

    try:
        _emit(progress_cb, "playwright", "Installing Chromium browser...", 20)
        env = {}
        if browsers_path is not None:
            env["PLAYWRIGHT_BROWSERS_PATH"] = str(browsers_path)
        _run_playwright_install(env)
        ok = _check_chromium_launchable()
        _emit(
            progress_cb,
            "playwright",
            "Chromium ready" if ok else "Chromium verification failed",
            100 if ok else 0,
        )
        return ok
    except Exception as exc:
        _emit(progress_cb, "playwright", f"Chromium install failed: {exc}", 0)
        return False


def get_system_info(check_playwright_launch: bool = False) -> dict[str, Any]:
    """Return environment diagnostics without downloading anything."""
    ffmpeg_path, ffprobe_path = detect_ffmpeg()
    cuda_available = detect_cuda(ffmpeg_path)
    browsers_path = _resolve_playwright_browsers_path()

    if check_playwright_launch:
        try:
            pw_ok = _check_chromium_launchable()
        except Exception:
            pw_ok = False
    else:
        pw_ok = _has_cached_chromium(browsers_path)

    return {
        "platform": sys.platform,
        "frozen": bool(getattr(sys, "frozen", False)),
        "data_dir": str(get_app_data_dir()),
        "ffmpeg_ok": bool(ffmpeg_path and ffprobe_path),
        "ffmpeg_path": ffmpeg_path,
        "ffprobe_path": ffprobe_path,
        "playwright_ok": pw_ok,
        "playwright_browsers_path": str(browsers_path) if browsers_path else "",
        "cuda_available": cuda_available,
    }


def _has_cached_chromium(browsers_path: Path | None) -> bool:
    candidates: list[Path] = []
    if browsers_path is not None:
        candidates.append(browsers_path)
    if sys.platform != "win32":
        candidates.append(Path.home() / ".cache" / "ms-playwright")
    for folder in candidates:
        if folder.exists():
            try:
                for entry in folder.iterdir():
                    if entry.is_dir() and "chromium" in entry.name.lower():
                        return True
            except OSError:
                continue
    return False


def bootstrap_dependencies(
    progress_cb: ProgressCallback | None = None,
    install_missing: bool = True,
) -> dict[str, Any]:
    """Explicitly check (and optionally install) FFmpeg and Playwright Chromium."""
    _emit(progress_cb, "bootstrap", "Checking system dependencies...", 0)
    ffmpeg_ok, ffmpeg_path, ffprobe_path = ensure_ffmpeg(
        progress_cb=progress_cb, install_missing=install_missing
    )
    pw_ok = ensure_playwright_chromium(
        progress_cb=progress_cb, install_missing=install_missing
    )
    cuda_ok = detect_cuda(ffmpeg_path)
    _emit(progress_cb, "bootstrap", "System check complete", 100)
    return {
        "platform": sys.platform,
        "frozen": bool(getattr(sys, "frozen", False)),
        "data_dir": str(get_app_data_dir()),
        "ffmpeg_ok": ffmpeg_ok,
        "ffmpeg_path": ffmpeg_path,
        "ffprobe_path": ffprobe_path,
        "playwright_ok": pw_ok,
        "playwright_browsers_path": os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""),
        "cuda_available": cuda_ok,
    }
