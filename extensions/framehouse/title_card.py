"""Composite browser-typeset title card layers into a real local MP4."""

import base64
import binascii
from pathlib import Path
import struct
import tempfile
from media import ingest, run
from store import EXPORTS, Problem


def decode_png(value, size):
    if not isinstance(value, str) or not value.startswith("data:image/png;base64,"):
        raise Problem("动态字卡图层无效。")
    try:
        blob = base64.b64decode(value.split(",", 1)[1], validate=True)
    except (ValueError, binascii.Error):
        raise Problem("无法读取图层。")
    if (
        len(blob) < 32
        or len(blob) > 1800000
        or blob[:16] != b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        or struct.unpack(">II", blob[16:24]) != size
    ):
        raise Problem("字卡图层尺寸或格式错误。")
    return blob


SIZES = {
    "9:16": (720, 1280),
    "1:1": (960, 960),
    "2.39:1": (1280, 536),
    "2.35:1": (1280, 544),
    "4:3": (960, 720),
    "16:9": (1280, 720),
}


def make_clip(body, shot, ratio):
    size = SIZES[ratio]
    duration = min(30, max(0.1, shot["duration"]))
    frames = max(1, round(duration * 24))
    w, h = size
    with tempfile.TemporaryDirectory(dir=EXPORTS, prefix="motion-") as folder:
        tmp = Path(folder)
        for name in ("background", "typeLayer"):
            (tmp / (name + ".png")).write_bytes(decode_png(body.get(name), size))
        target = tmp / "motion.mp4"
        effects = (
            f"[0:v]scale={w * 2}:{h * 2},zoompan=z='1+0.085*on/{frames}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={w}x{h}:fps=24[bg];"
            f"[1:v]format=rgba,fade=t=in:st=0:d={min(0.5, duration / 4)}:alpha=1[fg];"
            f"[bg][fg]overlay=x=0:y='18*exp(-3*t)':format=auto,format=yuv420p[v]"
        )
        run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-loop",
                "1",
                "-framerate",
                "24",
                "-i",
                str(tmp / "background.png"),
                "-loop",
                "1",
                "-framerate",
                "24",
                "-i",
                str(tmp / "typeLayer.png"),
                "-filter_complex_threads",
                "2",
                "-filter_complex",
                effects,
                "-map",
                "[v]",
                "-frames:v",
                str(frames),
                "-c:v",
                "libx264",
                "-threads",
                "2",
                "-preset",
                "veryfast",
                "-crf",
                "19",
                "-movflags",
                "+faststart",
                str(target),
            ],
            180,
        )
        return ingest(
            shot["title"] + " · 动态字卡.mp4", target.read_bytes(), "本地动效"
        )
