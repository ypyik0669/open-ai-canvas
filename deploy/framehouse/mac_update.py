"""Install or run the outbound main-branch updater on the existing studio Mac."""

import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import time


BASE = Path.home() / "Library/Application Support/FramehouseStudio"
DEPLOY = BASE / "deployment"
CHECKOUT = DEPLOY / "checkout"
REMOTE = "https://github.com/ypyik0669/open-ai-canvas.git"
LABEL = "my.psycioxyxs.framehouse.update"
DOMAIN = f"gui/{os.getuid()}"
INSTANCE = DOMAIN + "/" + LABEL
PLIST = Path.home() / "Library/LaunchAgents" / (LABEL + ".plist")


def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def write_file(path, data):
    temporary = path.with_name(path.name + ".next")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def write_json(path, obj):
    write_file(path, (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode())


def read_json(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def git(*args):
    return subprocess.check_output(["git", "-C", str(CHECKOUT), *args], text=True,
                                   stderr=subprocess.PIPE, timeout=240).strip()


def checkout_main():
    if not (CHECKOUT / ".git").is_dir():
        target = DEPLOY / "checkout.partial"
        shutil.rmtree(target, ignore_errors=True)
        subprocess.run(["git", "clone", "--depth=1", "--no-tags", "--single-branch",
                        "--branch", "main", REMOTE, str(target)], check=True, timeout=600)
        target.rename(CHECKOUT)
    if git("remote", "get-url", "origin") != REMOTE:
        raise RuntimeError("Managed checkout has an unexpected origin")
    git("fetch", "--depth=1", "--no-tags", "origin",
        "+refs/heads/main:refs/remotes/origin/main")
    revision = git("rev-parse", "--verify", "refs/remotes/origin/main^{commit}")
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Unexpected Git revision")
    return revision


def run_release(revision):
    log = DEPLOY / "last-build.log"
    with log.open("w+b") as out:
        proc = subprocess.Popen([sys.executable, "-B", str(CHECKOUT / "deploy/framehouse/mac_release.py"),
                                 revision], cwd=CHECKOUT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for line in proc.stdout:
            if out.tell() > 2 * 1024 ** 2:
                out.seek(-512 * 1024, os.SEEK_END)
                tail = out.read()
                out.seek(0)
                out.truncate()
                out.write(tail)
            out.write(line)
            out.flush()
        proc.stdout.close()
        return proc.wait()


def poll():
    with (DEPLOY / "update.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        attempt = DEPLOY / "attempt.json"
        revision = None
        try:
            revision = checkout_main()
            state = read_json(DEPLOY / "live.json")
            previous = read_json(attempt)
            if state.get("commit") == revision and not (DEPLOY / "pending.json").exists():
                if previous.get("status") != "live":
                    write_json(attempt, dict(status="live", commit=revision, time=now()))
                return
            if (previous.get("commit") == revision and previous.get("status") == "failed"
                    and time.time() - attempt.stat().st_mtime < 300):
                return
            git("switch", "--detach", revision)
            write_json(attempt, dict(status="building", commit=revision, time=now()))
            result = run_release(revision)
            if result == 75:
                write_json(attempt, dict(status="waiting", commit=revision, time=now()))
                return
            if result:
                raise RuntimeError("Release failed. See last-build.log.")
            write_file(DEPLOY / "mac_update.py", (CHECKOUT / "deploy/framehouse/mac_update.py").read_bytes())
            write_json(attempt, dict(status="live", commit=revision, time=now()))
            # This shallow checkout is disposable. Avoid retaining every fetched binary blob.
            git("reflog", "expire", "--expire=now", "--all")
            git("gc", "--prune=now", "--quiet")
        except Exception as exc:
            write_json(attempt, dict(status="failed", commit=revision, time=now(), detail=str(exc)))
            raise


def install():
    if sys.platform != "darwin" or not (BASE / "ingress/Caddyfile").is_file():
        raise SystemExit("Run install on the configured Framehouse macOS origin.")
    paths = [DEPLOY / "tools/bin", DEPLOY / "tools/go/bin", Path("/opt/homebrew/bin"),
             Path("/usr/local/bin"), Path("/usr/bin"), Path("/bin"), Path("/usr/sbin"), Path("/sbin")]
    path = os.pathsep.join(map(str, paths))
    for name in ("go", "bun", "node", "npm", "git"):
        if not shutil.which(name, path=path):
            raise SystemExit(f"Install {name} on the Mac or in deployment/tools/bin first.")
    runner = DEPLOY / "mac_update.py"
    write_file(runner, Path(__file__).read_bytes())
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    config = dict(Label=LABEL, ProgramArguments=["/usr/bin/python3", "-B", str(runner), "poll"],
                  RunAtLoad=True, StartInterval=60, ProcessType="Background",
                  WorkingDirectory=str(DEPLOY), EnvironmentVariables=dict(PATH=path, HOME=str(Path.home()),
                  GIT_TERMINAL_PROMPT="0", PYTHONUNBUFFERED="1"))
    body = plistlib.dumps(config)
    if PLIST.exists() and PLIST.read_bytes() == body:
        loaded = subprocess.run(["launchctl", "print", INSTANCE], stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL).returncode == 0
        if loaded:
            return
    else:
        subprocess.run(["launchctl", "bootout", INSTANCE], stderr=subprocess.DEVNULL)
        write_file(PLIST, body)
    subprocess.run(["launchctl", "bootstrap", DOMAIN, str(PLIST)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "poll", "status"])
    action = parser.parse_args().action
    os.umask(0o077)
    DEPLOY.mkdir(exist_ok=True, parents=True)
    if action == "install":
        install()
    elif action == "poll":
        poll()
    else:
        print(json.dumps(dict(live=read_json(DEPLOY / "live.json"), attempt=read_json(DEPLOY / "attempt.json"),
                              freeGiB=round(shutil.disk_usage(BASE).free / 1024**3, 1)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
