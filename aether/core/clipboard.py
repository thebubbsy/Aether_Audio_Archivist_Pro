"""Non-blocking cross-platform clipboard text and Windows clipboard history reader."""

from __future__ import annotations

import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from aether.core.bootstrap import subprocess_no_window_kwargs
from aether.core.models import extract_spotify_urls

_CF_UNICODETEXT = 13


def _read_win32_clipboard_text() -> str | None:
    """Fast native Win32 clipboard read without spawning PowerShell."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]

        user32.OpenClipboard.argtypes = [ctypes.c_void_p]
        user32.OpenClipboard.restype = ctypes.c_bool
        user32.CloseClipboard.restype = ctypes.c_bool
        user32.GetClipboardData.argtypes = [ctypes.c_uint]
        user32.GetClipboardData.restype = ctypes.c_void_p
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]

        if not user32.OpenClipboard(None):
            return None
        try:
            handle = user32.GetClipboardData(_CF_UNICODETEXT)
            if not handle:
                return ""
            ptr = kernel32.GlobalLock(handle)
            if not ptr:
                return ""
            try:
                return ctypes.wstring_at(ptr)
            finally:
                kernel32.GlobalUnlock(handle)
        finally:
            user32.CloseClipboard()
    except Exception:
        return None


def _read_clipboard_sync() -> str:
    if sys.platform == "win32":
        native = _read_win32_clipboard_text()
        if native is not None:
            return native.strip()
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
                capture_output=True,
                text=True,
                timeout=3,
                **subprocess_no_window_kwargs(),
            )
            return res.stdout.strip() if res.returncode == 0 else ""
        except Exception:
            return ""

    if sys.platform == "darwin":
        if shutil.which("pbpaste"):
            try:
                res = subprocess.run(["pbpaste"], capture_output=True, text=True, timeout=3)
                return res.stdout.strip() if res.returncode == 0 else ""
            except Exception:
                return ""
        return ""

    for cmd in (
        ["wl-paste", "-n"],
        ["xclip", "-selection", "clipboard", "-o"],
        ["xsel", "--clipboard", "--output"],
    ):
        if shutil.which(cmd[0]):
            try:
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=3)
                if res.returncode == 0:
                    return res.stdout.strip()
            except Exception:
                continue
    return ""


async def read_clipboard_text() -> str:
    """Asynchronously read plain text from the system clipboard."""
    return await asyncio.to_thread(_read_clipboard_sync)


_CLIPBOARD_HISTORY_PS = r"""
param([Parameter(Mandatory=$true)][string]$OutputPath)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$asTaskMethods = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
}
$asTask = $asTaskMethods[0]
function Await($WinRtTask, $ResultType) {
    $netTask = $asTask.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}
$urls = @()
try {
    $result = Await ([Windows.ApplicationModel.DataTransfer.Clipboard,Windows.ApplicationModel.DataTransfer,ContentType=WindowsRuntime]::GetHistoryItemsAsync()) ([Windows.ApplicationModel.DataTransfer.ClipboardHistoryItemsResult])
    foreach ($item in $result.Items) {
        try {
            if ($item.Content.Contains([Windows.ApplicationModel.DataTransfer.StandardDataFormats]::Text)) {
                $text = Await ($item.Content.GetTextAsync()) ([string])
                $matches = [regex]::Matches($text, 'https?://open\.spotify\.com/(?:intl-[a-zA-Z-]+/)?(?:playlist|album)/[A-Za-z0-9]+[^\s]*')
                foreach ($m in $matches) {
                    $urls += $m.Value
                }
            }
        } catch { }
    }
} catch { }
$urls | Out-File -FilePath $OutputPath -Encoding utf8
"""


def _scan_clipboard_history_sync() -> list[str]:
    if sys.platform != "win32":
        current = _read_clipboard_sync()
        return extract_spotify_urls(current)

    with tempfile.TemporaryDirectory(prefix="aether_clip_") as tmp:
        script_path = Path(tmp) / "clip_hist.ps1"
        output_path = Path(tmp) / "clip_urls.txt"
        script_path.write_text(_CLIPBOARD_HISTORY_PS, encoding="utf-8")
        try:
            subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(script_path),
                    "-OutputPath",
                    str(output_path),
                ],
                capture_output=True,
                text=True,
                timeout=15,
                **subprocess_no_window_kwargs(),
            )
            if not output_path.exists():
                return []
            raw = output_path.read_text(encoding="utf-8-sig")
            return extract_spotify_urls(raw)
        except Exception:
            return []


async def scan_clipboard_history() -> list[str]:
    """Scan OS clipboard history (WinRT on Windows) and return canonical Spotify URLs."""
    return await asyncio.to_thread(_scan_clipboard_history_sync)
