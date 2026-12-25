"""Audio metadata tagging (ID3v2.3 / MP4 / FLAC) and cover art embedding."""

from __future__ import annotations

import shutil
import urllib.request
from io import BytesIO
from pathlib import Path

from aether.core.models import DEFAULT_USER_AGENT

try:
    from mutagen.id3 import APIC, ID3, ID3NoHeaderError, TALB, TDRC, TIT2, TPE1, TRCK

    MUTAGEN_OK = True
except ImportError:
    MUTAGEN_OK = False

try:
    from mutagen.flac import FLAC, Picture
    from mutagen.mp4 import MP4, MP4Cover
except ImportError:
    FLAC = None  # type: ignore[assignment,misc]
    Picture = None  # type: ignore[assignment,misc]
    MP4 = None  # type: ignore[assignment,misc]
    MP4Cover = None  # type: ignore[assignment,misc]

try:
    from PIL import Image

    PILLOW_OK = True
except ImportError:
    PILLOW_OK = False


def fetch_art(thumbnail_url: str | None) -> bytes | None:
    """Fetch and resize album artwork thumbnail to a 500x500 JPEG."""
    if not PILLOW_OK or not thumbnail_url:
        return None
    try:
        req = urllib.request.Request(
            thumbnail_url, headers={"User-Agent": DEFAULT_USER_AGENT}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = resp.read()
        img = Image.open(BytesIO(data)).convert("RGB").resize((500, 500), Image.LANCZOS)
        out = BytesIO()
        img.save(out, format="JPEG", quality=85)
        return out.getvalue()
    except Exception:
        return None


def tag_and_move(
    temp_path: Path,
    dest_path: Path,
    track: dict,
    best: dict,
    library: str,
    index: int,
    audio_format: str = "mp3",
) -> tuple[bool, str | None]:
    """Move temp audio file into destination and embed metadata + artwork.

    Returns ``(success, warning_or_error_message)``.
    """
    try:
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        if dest_path.exists():
            dest_path.unlink()
        shutil.move(str(temp_path), str(dest_path))
    except OSError as exc:
        return False, f"Move failed: {exc}"

    if not dest_path.exists():
        return False, "Destination file missing after move"

    if not MUTAGEN_OK:
        return True, None

    title = str(track.get("title") or "")
    artist = str(track.get("artist") or "")
    track_num = str(track.get("track_num", index + 1))
    year = str(best.get("upload_date") or "")[:4]
    art = fetch_art(best.get("thumbnail"))
    fmt = (audio_format or "mp3").lower()

    try:
        if fmt == "mp3":
            try:
                tags = ID3(str(dest_path))
            except ID3NoHeaderError:
                tags = ID3()

            tags.clear()
            tags.add(TIT2(encoding=3, text=title))
            tags.add(TPE1(encoding=3, text=artist))
            tags.add(TALB(encoding=3, text=library))
            tags.add(TRCK(encoding=3, text=track_num))
            if year:
                tags.add(TDRC(encoding=3, text=year))
            if art:
                tags.add(
                    APIC(
                        encoding=3,
                        mime="image/jpeg",
                        type=3,
                        desc="Cover",
                        data=art,
                    )
                )
            tags.save(str(dest_path), v2_version=3)
        elif fmt == "m4a" and MP4 is not None and MP4Cover is not None:
            audio = MP4(str(dest_path))
            audio["\xa9nam"] = [title]
            audio["\xa9ART"] = [artist]
            audio["\xa9alb"] = [library]
            try:
                audio["trkn"] = [(int(track_num), 0)]
            except ValueError:
                pass
            if year:
                audio["\xa9day"] = [year]
            if art:
                audio["covr"] = [MP4Cover(art, imageformat=MP4Cover.FORMAT_JPEG)]
            audio.save()
        elif fmt == "flac" and FLAC is not None and Picture is not None:
            audio = FLAC(str(dest_path))
            audio["title"] = title
            audio["artist"] = artist
            audio["album"] = library
            audio["tracknumber"] = track_num
            if year:
                audio["date"] = year
            if art:
                pic = Picture()
                pic.type = 3
                pic.mime = "image/jpeg"
                pic.desc = "Cover"
                pic.data = art
                audio.clear_pictures()
                audio.add_picture(pic)
            audio.save()
        return True, None
    except Exception as exc:
        return True, f"MUTAGEN OVERRIDE ERR: {exc}"
