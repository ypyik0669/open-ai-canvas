"""Inspect local uploads, detect visual cuts, and render an editable picture cut."""

import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import unquote, urlparse
from store import EXPORTS, MEDIA, PUBLIC, Problem, now, put_record, record, uid


FORMATS = {
    "jpg": "image",
    "jpeg": "image",
    "png": "image",
    "webp": "image",
    "mp4": "video",
    "mov": "video",
    "m4v": "video",
    "webm": "video",
    "mp3": "audio",
    "wav": "audio",
    "m4a": "audio",
    "aac": "audio",
    "ogg": "audio",
    "flac": "audio",
}
DEMUX = "mov,matroska,webm,mp3,wav,aac,ogg,flac,image2,jpeg_pipe,png_pipe,webp_pipe"
SAFE = ["-protocol_whitelist", "file,pipe", "-format_whitelist", DEMUX]
pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="frame-export")


def run(args, timeout=120):
    if not shutil.which(args[0]):
        raise Problem("媒体处理需要安装 FFmpeg 和 ffprobe。", 503)
    try:
        proc = subprocess.run(
            args,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise Problem("媒体处理超时，请缩短素材或减少导出时长。", 422)
    if proc.returncode:
        raise Problem("媒体解码或编码失败，请检查格式、可用空间和入点。", 422)
    return proc


def asset_path(asset):
    url = unquote(urlparse(asset["url"]).path)
    if url.startswith("/art/"):
        return PUBLIC / "art" / Path(url).name
    return MEDIA / Path(url).name


def ingest(name, blob, source="本地导入", persist=True):
    name = Path(name.replace("\\", "/")).name[:160]
    ext = Path(name).suffix.lower().lstrip(".")
    if ext not in FORMATS or not blob:
        raise Problem("支持 JPG、PNG、WebP、MP4、MOV、WebM 及常见音频格式。")
    ident = uid()
    path = MEDIA / (ident + "." + ext)
    thumb = MEDIA / (ident + "-poster.jpg")
    try:
        path.write_bytes(blob)
        info = json.loads(
            run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    *SAFE,
                    "-show_streams",
                    "-show_format",
                    "-of",
                    "json",
                    str(path),
                ],
                25,
            ).stdout
        )
        streams = info.get("streams", [])
        video = next(
            (
                s
                for s in streams
                if s["codec_type"] == "video"
                and not s.get("disposition", {}).get("attached_pic")
            ),
            None,
        )
        audio = next((s for s in streams if s["codec_type"] == "audio"), None)
        kind = FORMATS[ext]
        fmt = info.get("format", {}).get("format_name", "")
        if kind == "image" and (not video or not ("pipe" in fmt or fmt == "image2")):
            raise Problem("图片扩展名与文件内容不符。")
        video_container = bool(set(fmt.split(",")) & {"mov", "matroska", "webm"})
        if (kind == "video" and (not video or not video_container)) or (
            kind == "audio" and (not audio or video)
        ):
            raise Problem("媒体类型与文件内容不符。")
        seconds = float(info.get("format", {}).get("duration") or 0)
        width, height = (video or {}).get("width", 0), (video or {}).get("height", 0)
        if width * height > 80000000 or not math.isfinite(seconds) or seconds > 172800:
            raise Problem("素材尺寸或时长超出范围。")
        result = dict(
            id=ident,
            name=name,
            type=kind,
            width=width,
            height=height,
            duration=round(seconds, 3),
            hasAudio=bool(audio),
            url="/media/" + path.name,
            thumbnail="",
            source=source,
            created=now(),
        )
        if kind == "image":
            result["thumbnail"] = result["url"]
        if kind == "video":
            run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-y",
                    "-ss",
                    str(min(0.15, seconds / 2)),
                    *SAFE,
                    "-i",
                    str(path),
                    "-frames:v",
                    "1",
                    "-vf",
                    "scale=480:-2",
                    str(thumb),
                ],
                45,
            )
            result["thumbnail"] = "/media/" + thumb.name
        return put_record("assets", result) if persist else result
    except Exception:
        path.unlink(missing_ok=True)
        thumb.unlink(missing_ok=True)
        raise


def cuts(asset):
    if asset["type"] != "video":
        raise Problem("选择视频素材才能检测镜头切点。")
    if "cuts" in asset:
        return asset
    limit = min(asset["duration"], 600)
    proc = run(
        [
            "ffmpeg",
            "-hide_banner",
            "-nostats",
            "-loglevel",
            "info",
            "-threads",
            "2",
            *SAFE,
            "-i",
            str(asset_path(asset)),
            "-t",
            str(limit),
            "-an",
            "-vf",
            "fps=8,scale=240:-2,select='gt(scene,0.28)',showinfo",
            "-f",
            "null",
            "-",
        ],
        180,
    )
    times = [
        round(float(n), 3)
        for n in re.findall(
            r"pts_time:\s*([\d.]+)", proc.stderr.decode("utf8", "replace")
        )
    ]
    asset.update(cuts=times, sceneTimes=times, analyzedSeconds=round(limit, 3))
    return put_record("assets", asset)


def stamp(seconds, sep=","):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def timeline_frames(project):
    """Snap cumulative edit points so fractional shots cannot accumulate drift."""
    start = 0
    seconds = 0.0
    for shot in project["shots"]:
        seconds += shot["duration"]
        end = math.floor(seconds * 24 + 0.500000001)
        yield shot, start, end
        start = end


def captions(project):
    rows = []
    for shot, start, end in timeline_frames(project):
        line = shot["voiceover"].strip()
        if line:
            rows.append(
                f"{len(rows) + 1}\n{stamp(start / 24)} --> {stamp(end / 24)}\n{line}\n"
            )
    return "\n".join(rows)


def edl(project):
    def tc(frames):
        h, f = divmod(frames, 24 * 3600)
        m, f = divmod(f, 24 * 60)
        s, f = divmod(f, 24)
        return f"{h:02d}:{m:02d}:{s:02d}:{f:02d}"

    lines = ["TITLE: " + project["title"].replace("\n", " "), "FCM: NON-DROP FRAME", ""]
    for i, (s, cursor, end) in enumerate(timeline_frames(project), 1):
        source = round(s.get("trimStart", 0) * 24)
        asset = record("assets", s["assetId"]) if s["assetId"] else None
        reel = "AX" if not asset else asset["id"][:8].upper()
        lines.extend(
            [
                f"{i:03d}  {reel:8} V     C        {tc(source)} {tc(source + end - cursor)} {tc(cursor)} {tc(end)}",
                "* FROM CLIP NAME: " + (asset["name"] if asset else s["title"]),
                "",
            ]
        )
    return "\n".join(lines)


def launch(project):
    if not shutil.which("ffmpeg"):
        raise Problem("未安装 FFmpeg，暂时无法导出 MP4。", 503)
    if not project["shots"]:
        raise Problem("时间线为空，请先添加镜头。")
    assets = {}
    for i, s in enumerate(project["shots"], 1):
        if not s.get("assetId"):
            raise Problem(f"第 {i} 镜缺少画面，请先绑定图片或视频。")
        a = assets.setdefault(s["assetId"], record("assets", s["assetId"]))
        if a["type"] == "video" and s.get("trimStart", 0) >= a["duration"]:
            raise Problem(f"第 {i} 镜的入点超过素材时长。")
    music = (
        record("assets", project["audioAssetId"])
        if project.get("audioAssetId")
        else None
    )
    job = dict(
        id=uid(),
        projectId=project["id"],
        title=project["title"],
        revision=project["revision"],
        status="queued",
        progress=0,
        created=now(),
        url="",
        error="",
    )
    put_record("jobs", job)
    pool.submit(render, dict(job), project, assets, music)
    return job


def render(job, project, assets, music):
    def update(**fields):
        job.update(**fields)
        put_record("jobs", job)

    path = EXPORTS / (job["id"] + ".mp4")
    try:
        update(status="running", progress=2)
        w, h = {
            "9:16": (720, 1280),
            "1:1": (960, 960),
            "2.39:1": (1280, 536),
            "2.35:1": (1280, 544),
            "4:3": (960, 720),
        }.get(project["ratio"], (1280, 720))
        with tempfile.TemporaryDirectory(dir=EXPORTS, prefix="cut-") as scratch:
            tmp = Path(scratch)
            parts = []
            for i, (s, start, end) in enumerate(timeline_frames(project)):
                asset = assets[s["assetId"]]
                image = asset["type"] == "image"
                duration = (end - start) / 24
                args = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-threads", "2"]
                args += (
                    ["-loop", "1", "-framerate", "24"]
                    if image
                    else ["-ss", str(s.get("trimStart", 0))]
                )
                args += [*SAFE, "-i", str(asset_path(asset))]
                has_sound = asset.get("hasAudio", False) and not image
                if not has_sound:
                    args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
                vf = f"fps=24,scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,tpad=stop_mode=clone:stop_duration={duration}"
                part = tmp / (f"part-{i:04d}.mov")
                # Encode AAC once, after joining, to avoid a priming delay per cut.
                args += [
                    "-map",
                    "0:v:0",
                    "-map",
                    ("0:a:0" if has_sound else "1:a:0"),
                    "-vf",
                    vf,
                    "-af",
                    "aresample=48000,apad",
                    "-t",
                    str(duration),
                    "-c:v",
                    "libx264",
                    "-threads",
                    "2",
                    "-preset",
                    "veryfast",
                    "-crf",
                    "20",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "pcm_s16le",
                    "-ar",
                    "48000",
                    "-ac",
                    "2",
                    str(part),
                ]
                run(args, max(80, duration * 7))
                parts.append("file '" + part.name + "'\nduration " + str(duration))
                update(progress=round(5 + 82 * (i + 1) / len(project["shots"])))
            playlist = tmp / "cut.txt"
            playlist.write_text("\n".join(parts) + "\n")
            args = [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "concat",
                "-safe",
                "1",
                "-i",
                str(playlist),
            ]
            if music:
                args += ["-stream_loop", "-1", *SAFE, "-i", str(asset_path(music))]
            srt = captions(project)
            if srt:
                subs = tmp / "dialogue.srt"
                subs.write_text(srt, encoding="utf8")
                args += ["-i", str(subs)]
            args += ["-map", "0:v", "-c:v", "copy"]
            if music:
                args += [
                    "-filter_complex",
                    "[1:a]volume=0.28[bg];[0:a][bg]amix=inputs=2:duration=first:normalize=0[mix]",
                    "-map",
                    "[mix]",
                    "-c:a",
                    "aac",
                ]
            else:
                args += ["-map", "0:a", "-c:a", "aac"]
            if srt:
                args += [
                    "-map",
                    str(2 if music else 1) + ":s",
                    "-c:s",
                    "mov_text",
                    "-metadata:s:s:0",
                    "language=zho",
                ]
            args += ["-movflags", "+faststart", str(path)]
            run(args, 1200)
        update(status="done", progress=100, url="/exports/" + path.name)
    except Exception as e:
        path.unlink(missing_ok=True)
        update(
            status="error",
            error=str(e)
            if isinstance(e, Problem)
            else "导出失败，请检查磁盘空间及素材可读性。",
        )
