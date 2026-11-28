"""Optional upstream media runners for trusted local files.

    python3 -m engine.media_tools status
    python3 -m engine.media_tools analyze reference.mp4 breakdown-folder
    python3 -m engine.media_tools cut interview.mp4 --platform youtube_shorts
    python3 -m engine.media_tools outputs PROJECT_ID
"""
import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

from .providers import ProviderError, model_settings


PLATFORMS = ("douyin", "xiaohongshu", "bilibili", "tiktok", "instagram_reels", "youtube_shorts", "youtube_long")


def _program(name):
    root = Path(__file__).resolve().parents[1]
    data = Path(os.environ.get("FRAMEHOUSE_DATA") or root / "studio-data").expanduser()
    installed = data / "tools" / name
    if installed.is_file() and os.access(installed, os.X_OK):
        return str(installed.resolve())
    setting = "FRAMEHOUSE_REA_VIDEO" if name == "rea-video" else "FRAMEHOUSE_AUTOCLIP"
    return shutil.which(os.environ.get(setting, "") or name)


def runtimes():
    return {name: bool(_program(name)) for name in ("rea-video", "autoclip")}


def _run(name, arguments, want_json=False):
    program = _program(name)
    if not program:
        raise ValueError("本机尚未找到 %s；请安装该工具，或在服务端指定它的可执行文件路径。" % name)
    env = os.environ.copy()
    if name == "autoclip":
        root = Path(__file__).resolve().parents[1]
        data = Path(env.get("FRAMEHOUSE_DATA") or root / "studio-data").expanduser().resolve()
        explicit = env.get("AUTOCLIP_DATA_DIR") or env.get("AUTOCLIP_APP_DIR")
        ac_data = Path(explicit).expanduser() if explicit else data / "autoclip"
        env["AUTOCLIP_DATA_DIR"] = str(ac_data)
        # Existing AutoClip settings retain their own provider. Only a clean, managed
        # directory receives Framehouse credentials, paired with the same endpoint.
        if not explicit and not any((ac_data / n).exists() for n in ("settings.json", "ai-model-settings.json")):
            try:
                base, model, token = model_settings()
                env.update(LLM_PROVIDER="openai", API_MODEL_NAME=model, OPENAI_BASE_URL=base,
                           API_OPENAI_API_KEY=token or "local", OPENAI_API_KEY=token or "local")
            except ProviderError:
                pass
    for key in ("LIBTV_ACCESS_KEY", "FRAMEHOUSE_MODEL_API_KEY", "FRAMEHOUSE_IMAGE_API_KEY"):
        env.pop(key, None)
    for path in ("/opt/homebrew/opt/ffmpeg/bin", "/usr/local/opt/ffmpeg/bin"):
        if os.path.isdir(path):
            env["PATH"] = env.get("PATH", "") + os.pathsep + path
    try:
        proc = subprocess.run([program] + arguments, check=False, timeout=7200,
                              stdout=subprocess.PIPE if want_json else subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, env=env)
    except subprocess.TimeoutExpired:
        raise ValueError("%s 超过两小时仍未完成。请检查工具的本地作业目录。" % name) from None
    if want_json:
        try:
            obj = json.loads(proc.stdout)
        except (ValueError, UnicodeError):
            raise ValueError("%s 未返回 JSON，退出码 %d。请检查本机上游配置。" % (name, proc.returncode)) from None
        if isinstance(obj, dict) and (proc.returncode == 0 or obj.get("project_id")):
            return obj
    if proc.returncode:
        raise ValueError("%s 执行失败，退出码 %d。请检查上游配置和素材格式。" % (name, proc.returncode))
    return {}


def _input(path):
    source = Path(path).expanduser().resolve()
    if not source.is_file():
        raise ValueError("找不到本地视频素材。")
    return str(source)


def analyze(source, output_dir):
    source = _input(source)
    out = Path(output_dir).expanduser().resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError("请为拆片指定一个新目录或空目录。")
    if not _program("rea-video"):
        raise ValueError("未找到 rea-video，可用 FRAMEHOUSE_REA_VIDEO 指向已安装的程序。")
    out.mkdir(parents=True, exist_ok=True)
    _run("rea-video", ["decompose", source, "-o", str(out), "--lang", "zh",
                       "--no-vlm", "--no-ocr", "--no-asr", "--no-speakers", "--no-stems", "--no-moments"])
    files = {name: str(out / name) for name in ("VIDEO.md", "report.html", "breakdown.json", "storyboard.jpg")
             if (out / name).is_file()}
    if "breakdown.json" not in files:
        raise ValueError("上游拆片结束，但输出目录缺少 breakdown.json。")
    return {"tool": "rea-video", "output": str(out), "files": files}


def autoclip(source, platform="douyin", subtitle=None):
    if platform not in PLATFORMS:
        raise ValueError("请选择 AutoClip 支持的发布平台。")
    args = ["produce", _input(source), "--platform", platform, "--json"]
    if subtitle:
        args.extend(["--srt", _input(subtitle)])
    result = _run("autoclip", args, want_json=True)
    if result.get("ok") is False or result.get("status") in ("failed", "interrupted", "cancelled"):
        raise ValueError("AutoClip 作业 %s 未完成（%s），请检查其模型与转写设置。" %
                         (str(result.get("project_id") or "未建立")[:100], str(result.get("error_code") or result.get("status") or "failed")[:100]))
    return result


def autoclip_outputs(project_id):
    if not isinstance(project_id, str) or not project_id or project_id.startswith("-") or len(project_id) > 180:
        raise ValueError("请提供有效的 AutoClip 项目编号。")
    return _run("autoclip", ["outputs", project_id, "--export-kits"], want_json=True)


def _main():
    parser = argparse.ArgumentParser(description="Framehouse 上游媒体工具")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("status")
    analysis = commands.add_parser("analyze")
    analysis.add_argument("source")
    analysis.add_argument("output_dir")
    clip = commands.add_parser("cut")
    clip.add_argument("source")
    clip.add_argument("--platform", choices=PLATFORMS, default="douyin")
    clip.add_argument("--srt", help="已对齐时间的字幕文件，可跳过语音识别")
    exported = commands.add_parser("outputs")
    exported.add_argument("project_id")
    args = parser.parse_args()
    try:
        if args.command == "status":
            result = runtimes()
        elif args.command == "analyze":
            result = analyze(args.source, args.output_dir)
        elif args.command == "cut":
            result = autoclip(args.source, args.platform, args.srt)
        else:
            result = autoclip_outputs(args.project_id)
    except (OSError, ValueError) as exc:
        parser.exit(1, str(exc) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    _main()
