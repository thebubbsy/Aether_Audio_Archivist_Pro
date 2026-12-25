"""Command-line entrypoint supporting --gui, --tui, and --rpc launch modes."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from aether import __version__


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="AetherArchivist",
        description="Aether Audio Archivist Pro — Spotify-to-Library ingestion engine (WPF GUI + Textual TUI).",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gui", action="store_true", help="Launch the native WPF GUI (if available)")
    mode.add_argument("--tui", action="store_true", help="Launch the Textual terminal UI")
    mode.add_argument("--rpc", action="store_true", help="Run NDJSON RPC engine mode for GUI host")

    parser.add_argument("--url", default="", help="Spotify playlist or album URL")
    parser.add_argument("--library", default=None, help="Library/collection name")
    parser.add_argument("--threads", type=int, default=None, help="Download worker threads (1-64)")
    parser.add_argument("--engine", choices=["cpu", "gpu"], default=None, help="Processing engine")
    parser.add_argument("--theme", choices=["win2k", "matrix", "cyberpunk", "molten"], default=None, help="Visual theme")
    parser.add_argument("--format", dest="audio_format", choices=["mp3", "m4a", "flac"], default=None, help="Output audio format")
    parser.add_argument("--quality", dest="audio_quality", choices=["320", "0", "192"], default=None, help="MP3 quality (320, 0=V0, 192)")
    parser.add_argument("--output-dir", default=None, help="Custom root directory for audio libraries")
    parser.add_argument("--include-recommended", action="store_true", help="Include Spotify recommended tracks")
    parser.add_argument("--no-bootstrap", action="store_true", help="Skip runtime FFmpeg/Playwright check")
    parser.add_argument("--version", action="version", version=f"Aether Audio Archivist Pro {__version__}")
    return parser


def _find_gui_exe() -> Path | None:
    candidates = []
    if getattr(sys, "frozen", False):
        parent = Path(sys.executable).resolve().parent
        candidates.extend([parent / "AetherArchivist.exe", parent.parent / "AetherArchivist.exe"])
    else:
        repo_root = Path(__file__).resolve().parents[1]
        candidates.extend([repo_root / "AetherArchivist.exe", repo_root / "dist" / "release" / "AetherArchivist.exe"])
    for p in candidates:
        if p.exists():
            return p
    return None


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    if args.rpc:
        from aether.bridge.rpc import run_rpc_server

        return run_rpc_server()

    if args.gui:
        gui_exe = _find_gui_exe()
        if gui_exe is not None:
            forward: list[str] = [str(gui_exe), "--gui"]
            if args.url:
                forward.extend(["--url", args.url])
            if args.library:
                forward.extend(["--library", args.library])
            if args.threads is not None:
                forward.extend(["--threads", str(args.threads)])
            if args.engine:
                forward.extend(["--engine", args.engine])
            if args.theme:
                forward.extend(["--theme", args.theme])
            if args.audio_format:
                forward.extend(["--format", args.audio_format])
            if args.audio_quality:
                forward.extend(["--quality", args.audio_quality])
            if args.output_dir:
                forward.extend(["--output-dir", args.output_dir])
            if args.include_recommended:
                forward.append("--include-recommended")
            subprocess.Popen(forward)
            return 0
        print(
            "[!] Native WPF GUI executable (AetherArchivist.exe) was not found. "
            "Falling back to Textual TUI...",
            file=sys.stderr,
        )

    if not args.no_bootstrap:
        from aether.core.bootstrap import bootstrap_dependencies

        def _print_progress(stage: str, msg: str, pct: int | None) -> None:
            print(f"[*] {msg}")

        bootstrap_dependencies(progress_cb=_print_progress, install_missing=True)

    from aether.tui.app import AetherApp

    app = AetherApp(
        url=args.url,
        library=args.library,
        threads=args.threads,
        engine=args.engine,
        theme=args.theme,
        audio_format=args.audio_format,
        audio_quality=args.audio_quality,
        output_dir=args.output_dir,
        include_recommended=True if args.include_recommended else None,
    )
    app.run()
    return 0
