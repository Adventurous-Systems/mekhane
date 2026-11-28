"""WebM to MP4 or GIF with ffmpeg, for videos recorded in the browser (docs/PLAN.md, "Recording")."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

MAX_BYTES = 50 * 1024 * 1024
TIMEOUT_S = 120

# The input demuxer is forced to Matroska/WebM and only local files may be opened, so a crafted upload
# cannot make ffmpeg read playlists, other files or URLs.
_INPUT = ["-hide_banner", "-loglevel", "error", "-protocol_whitelist", "file", "-f", "matroska"]
_OUTPUT = {
    "mp4": [
        "-movflags",
        "+faststart",
        "-pix_fmt",
        "yuv420p",
        "-vf",
        "scale=trunc(iw/2)*2:trunc(ih/2)*2",
        "-an",
    ],
    "gif": [
        "-vf",
        "fps=8,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse",
        "-an",
    ],
}
MEDIA_TYPES = {"mp4": "video/mp4", "gif": "image/gif"}


class ConversionError(Exception):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(message)


def available() -> bool:
    return shutil.which("ffmpeg") is not None


def convert(webm: bytes, to: str) -> bytes:
    if to not in _OUTPUT:
        raise ConversionError(422, "to must be mp4 or gif")
    if not webm:
        raise ConversionError(422, "the request body is empty")
    if len(webm) > MAX_BYTES:
        raise ConversionError(413, f"videos are limited to {MAX_BYTES // (1024 * 1024)} MB")
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        raise ConversionError(503, "video conversion needs ffmpeg, which this server does not have")
    with tempfile.TemporaryDirectory(prefix="mekhane-video-") as tmp:
        source = Path(tmp) / "in.webm"
        target = Path(tmp) / f"out.{to}"
        source.write_bytes(webm)
        command = [ffmpeg, *_INPUT, "-i", str(source), *_OUTPUT[to], "-y", str(target)]
        try:
            done = subprocess.run(command, capture_output=True, timeout=TIMEOUT_S, check=False)
        except subprocess.TimeoutExpired:
            raise ConversionError(504, f"conversion took longer than {TIMEOUT_S} s") from None
        if done.returncode != 0 or not target.exists():
            detail = done.stderr.decode("utf-8", "replace").strip().splitlines()[-1:] or ["unknown"]
            raise ConversionError(422, f"ffmpeg could not convert this video: {detail[0]}")
        return target.read_bytes()
