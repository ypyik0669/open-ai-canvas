"""Install pinned upstream tools into separate project-managed environments."""
import argparse
import fcntl
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPECS = {
    "rea-video": ("JuneYaooo/rea-video", "78160e053d378018e970d802d7bb7fa976c649f3", "rea_video.cli", "--help"),
    "autoclip": ("zhouxiaoka/autoclip", "d840e67d2ce43b18c7a31e238bf18e105fe4e69a", "backend.cli", "--version"),
}


def python_runtime():
    explicit = os.environ.get("FRAMEHOUSE_TOOLS_PYTHON")
    candidates = [explicit] if explicit else [sys.executable, "python3.12", "python3.11", "python3.10", "python3.13", "python3",
        "/opt/homebrew/bin/python3.12", "/opt/homebrew/bin/python3", "/usr/local/bin/python3",
        str(Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3.12")]
    for name in candidates:
        exe = shutil.which(name)
        if not exe:
            continue
        proc = subprocess.run([exe, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                              capture_output=True, text=True)
        if proc.returncode == 0 and tuple(map(int, proc.stdout.strip().split("."))) >= (3, 10):
            return exe, proc.stdout.strip()
    raise ValueError("扩展工具需要 Python 3.10+。可用 FRAMEHOUSE_TOOLS_PYTHON 指向已有的 Python 3.12 后重试。")


def install(name, base, version, root):
    repo, commit, module, probe = SPECS[name]
    relative = Path("venvs") / ("%s-%s-py%s" % (name, commit[:12], version))
    folder = root / relative
    runtime = folder / "bin/python"
    marker = folder / ".installed"
    env = {**os.environ, "PYTHONNOUSERSITE": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"}
    def check():
        subprocess.run([str(runtime), "-m", module, probe], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=True, env=env, timeout=60)
    ready = False
    if runtime.is_file() and marker.is_file():
        try:
            check()
            ready = True
        except (OSError, subprocess.SubprocessError):
            pass
    if not ready:
        print("正在安装 %s（%s）" % (name, commit[:12]), flush=True)
        subprocess.run([base, "-m", "venv", str(folder)], check=True)
        source = "https://codeload.github.com/%s/zip/%s" % (repo, commit)
        subprocess.run([str(runtime), "-m", "pip", "install", "--no-input", source], check=True, env=env)
        check()
        marker.write_text(commit + "\n", encoding="utf-8")
    wrapper = '#!/bin/sh\nset -eu\nhere=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)\n'
    if name == "autoclip":
        version_probe = [str(runtime), "-c", "from importlib.metadata import version; print(version('imageio-ffmpeg'))"]
        ff = subprocess.run(version_probe, capture_output=True, text=True, env=env)
        if ff.returncode or ff.stdout.strip() != "0.8.2":
            subprocess.run([str(runtime), "-m", "pip", "install", "--no-input", "imageio-ffmpeg==0.8.2"],
                           env=env, check=True)
        locate = ("from pathlib import Path; import imageio_ffmpeg as f; "
                  "print(next(Path(f.__file__).with_name('binaries').glob('ffmpeg-*')))")
        exe = Path(subprocess.check_output([str(runtime), "-c", locate], text=True, env=env).strip())
        filters = subprocess.check_output([str(exe), "-hide_banner", "-filters"], text=True, stderr=subprocess.DEVNULL)
        if ' subtitles ' not in filters:
            raise ValueError("AutoClip 的 FFmpeg 缺少字幕滤镜。")
        wrapper += 'if [ -z "${AUTOCLIP_FFMPEG_PATH:-}" ]; then export AUTOCLIP_FFMPEG_PATH="$here/%s"; fi\n' % exe.relative_to(root)
    wrapper += 'exec "$here/%s/bin/python" -m %s "$@"\n' % (relative, shlex.quote(module))
    with tempfile.NamedTemporaryFile(dir=root, mode="w", delete=False, encoding="utf-8") as stream:
        stream.write(wrapper)
    tmp = Path(stream.name)
    tmp.chmod(0o755)
    tmp.replace(root / name)
    print("就绪：%s" % (root / name), flush=True)


def main():
    parser = argparse.ArgumentParser(description="为 Framehouse 安装扩展媒体工具")
    parser.add_argument("tools", nargs="*", metavar="工具名", help="rea-video、autoclip，默认为两个工具")
    args = parser.parse_args()
    names = list(dict.fromkeys(args.tools or SPECS))
    if any(n not in SPECS for n in names):
        parser.error("可安装的工具为 rea-video 和 autoclip。")
    root = Path(os.environ.get("FRAMEHOUSE_DATA") or ROOT / "studio-data").expanduser().resolve() / "tools"
    try:
        base, version = python_runtime()
        root.mkdir(parents=True, exist_ok=True)
        with (root / ".install.lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            for name in names:
                install(name, base, version, root)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, "安装未完成：%s\n" % exc)


if __name__ == "__main__":
    main()
