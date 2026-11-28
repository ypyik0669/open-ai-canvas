"""Build one pinned revision and activate it on the existing macOS studio origin."""

import hashlib
import http.client
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing

from mac_update import BASE, CHECKOUT, DEPLOY, DOMAIN, git, now, read_json, write_file, write_json


RELEASES = DEPLOY / "releases"
SHARED = DEPLOY / "components"
CURRENT = DEPLOY / "current"
CACHE = DEPLOY / "cache"
LIVE = DEPLOY / "live.json"
PENDING = DEPLOY / "pending.json"
PLISTS = Path.home() / "Library/LaunchAgents"
LABEL = "my.psycioxyxs.framehouse."
HOST = "studio.psycioxyxs.my"
GIB = 1024 ** 3
MIN_FREE = 8 * GIB
COMPONENTS = {
    "canvas": ["backend", "plugin-packages", "yingce-agent", "VERSION"],
    "web": ["web", "VERSION", "CHANGELOG.md"],
    "team": ["extensions/framehouse"],
    "gateway": ["deploy/framehouse/Caddyfile"],
}
SERVER_FILES = ("backend", "plugin-packages", "yingce-agent", "VERSION", "yingce-server")


def component_keys(revision):
    builder = git("rev-parse", revision + ":deploy/framehouse/mac_release.py")
    return {name: hashlib.sha256((builder + git("ls-tree", revision, "--", *paths)).encode()).hexdigest()
            for name, paths in COMPONENTS.items()}


def change_set(old, new):
    return {name for name in COMPONENTS if old.get(name) != new[name]}


def clone_tree(src, dest, **options):
    # All releases are on one filesystem. Published component files are immutable.
    shutil.copytree(src, dest, symlinks=True, copy_function=os.link, **options)


def build_env():
    CACHE.mkdir(exist_ok=True)
    return dict(os.environ, GOCACHE=str(CACHE / "go-cache"), GOMODCACHE=str(CACHE / "go-mod"),
                npm_config_cache=str(CACHE / "npm"), BUN_INSTALL_CACHE_DIR=str(CACHE / "bun"),
                CI="true", VITE_FRAMEHOUSE_WORKSPACE="true")


def run(args, cwd=None, env=None, timeout=1800):
    subprocess.run(list(map(str, args)), cwd=cwd, env=env, check=True, timeout=timeout)


def build(stage, previous, revision, changed):
    env = dict(build_env(), CANVAS_BUILD_COMMIT=revision, CANVAS_BUILD_TIME=now())
    if "canvas" in changed:
        for item in ("backend", "plugin-packages", "yingce-agent"):
            # The checkout is managed by git. Never include build outputs or installed dependencies.
            shutil.copytree(CHECKOUT / item, stage / item, symlinks=True,
                            ignore=shutil.ignore_patterns("node_modules", "__pycache__"))
        shutil.copy2(CHECKOUT / "VERSION", stage / "VERSION")
        runtime = stage / "backend/agent-runtime/pi"
        run(["npm", "ci", "--omit=dev", "--ignore-scripts", "--no-audit", "--no-fund"], runtime, env)
        version = (stage / "VERSION").read_text().strip()
        prefix = "yingce/backend/internal/buildinfo."
        flags = f"-s -w -X {prefix}Version={version} -X {prefix}Commit={revision} -X {prefix}BuildTime={env['CANVAS_BUILD_TIME']}"
        run(["go", "build", "-trimpath", "-ldflags", flags, "-o", stage / "yingce-server", "./cmd/server"],
            stage / "backend", env)
    else:
        for item in SERVER_FILES:
            (stage / item).symlink_to((previous / item).resolve())
    if "web" in changed:
        web = CHECKOUT / "web"
        run(["bun", "install", "--frozen-lockfile"], web, env)
        run(["bun", "run", "build"], web, env)
        (web / "dist").rename(stage / "web")
        assets = stage / "web/assets"
        names = sorted(p.name for p in assets.iterdir() if p.is_file())
        write_json(stage / "assets.json", names)
        previous_web = previous / "web" if previous else BASE / "canvas-web"
        old_names = read_json(previous / "assets.json") if previous else []
        if not previous and (previous_web / "assets").is_dir():
            old_names = [p.name for p in (previous_web / "assets").iterdir() if p.is_file()]
        for name in old_names:
            if not (assets / name).exists():
                os.link(previous_web / "assets" / name, assets / name)
    else:
        clone_tree(previous / "web", stage / "web")
        os.link(previous / "assets.json", stage / "assets.json")
    for entry in ("index.html", "studio-entry.html"):
        if not (stage / "web" / entry).is_file():
            raise RuntimeError(f"Missing frontend entry {entry}")
    write_json(stage / "web/studio-version.json", dict(commit=revision, builtAt=env["CANVAS_BUILD_TIME"]))
    if "team" in changed:
        shutil.copytree(CHECKOUT / "extensions/framehouse", stage / "app",
                        ignore=shutil.ignore_patterns("研究", "studio-data", "__pycache__"))
        for source in (stage / "app").rglob("*.py"):
            compile(source.read_bytes(), str(source), "exec")
    else:
        (stage / "app").symlink_to((previous / "app").resolve())
    shutil.copy2(CHECKOUT / "deploy/framehouse/Caddyfile", stage / "Caddyfile")
    run([BASE / "bin/caddy", "validate", "--config", stage / "Caddyfile", "--adapter", "caddyfile"],
        env=dict(env, FRAMEHOUSE_CANVAS_DIST=str(stage / "web")))


def local_get(port, path):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        conn.request("GET", path, headers={"Host": HOST, "Accept": "application/json"})
        response = conn.getresponse()
        return response.status, response.read()
    finally:
        conn.close()


def healthy(revision):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            ready, raw = local_get(48786, "/api/health/ready")
            team, _ = local_get(48781, "/api/studio/director")
            entry, page = local_get(48780, "/join")
            marker, version = local_get(48780, "/studio-version.json")
            if (ready == 200 and json.loads(raw)["data"]["ready"] and team == 401
                    and entry == 200 and b"/assets/studioEntry-" in page and marker == 200
                    and json.loads(version)["commit"] == revision):
                return
        except (OSError, http.client.HTTPException, ValueError, KeyError):
            pass
        time.sleep(.5)
    raise RuntimeError("Studio readiness, invitation page, or release revision did not match")


def active_jobs(changed):
    if "canvas" in changed:
        _, body = local_get(48786, "/api/health/ready")
        if json.loads(body)["data"].get("activeWorkerTasks"):
            return True
        path = BASE / "canvas-data/open_ai_canvas.db"
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as conn:
            for table in ("tasks", "ecommerce_agent_runs", "creation_runs"):
                if conn.execute(f"SELECT 1 FROM {table} WHERE lower(status) IN "
                                "('running','processing','queued','pending') LIMIT 1").fetchone():
                    return True
    if "team" in changed:
        path = BASE / "team/studio.sqlite3"
        with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as conn:
            for (data,) in conn.execute("SELECT data FROM jobs UNION ALL SELECT data FROM director_sessions"):
                item = json.loads(data)
                if item.get("status") in ("queued", "running") or item.get("conversationBusy"):
                    return True
    return False


def point(path, dest):
    temp = path.with_name(path.name + ".next")
    temp.unlink(missing_ok=True)
    temp.symlink_to(dest)
    os.replace(temp, path)


def checkpoint(changed, revision):
    # A consistent SQLite snapshot includes WAL data. Never overwrite a live database on rollback.
    files = []
    if "canvas" in changed:
        files.append(BASE / "canvas-data/open_ai_canvas.db")
    if "team" in changed:
        files.extend(BASE / "team" / name for name in ("studio.sqlite3", "team-access.sqlite"))
    if not files:
        return
    dest = DEPLOY / "db-checkpoint"
    dest.mkdir(exist_ok=True, mode=0o700)
    for path in files:
        tmp = dest / (path.name + ".next")
        tmp.unlink(missing_ok=True)
        with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as source, \
                closing(sqlite3.connect(tmp)) as backup:
            source.backup(backup)
        os.replace(tmp, dest / path.name)
    write_json(dest / "latest.json", dict(before=revision, files=[p.name for p in files], time=now()))


def plist_for(service):
    return PLISTS / (LABEL + service + ".plist")


def configure(service):
    config = plistlib.loads(plist_for(service).read_bytes())
    env, args = config["EnvironmentVariables"], config["ProgramArguments"]
    if service == "canvas":
        args[0] = str(CURRENT / "yingce-server")
        config["WorkingDirectory"] = str(CURRENT / "backend")
        env["CANVAS_PI_RUNTIME_DIR"] = str(CURRENT / "backend/agent-runtime/pi")
    elif service == "team":
        args[-1] = str(CURRENT / "app/team_server.py")
        config["WorkingDirectory"] = str(CURRENT / "app")
    elif service == "gateway":
        args[args.index("--config") + 1] = str(CURRENT / "Caddyfile")
        env["FRAMEHOUSE_CANVAS_DIST"] = str(CURRENT / "web")
    return plistlib.dumps(config)


def restart(service, config):
    plist = plist_for(service)
    target = DOMAIN + "/" + LABEL + service
    loaded = subprocess.run(["launchctl", "print", target], stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL).returncode == 0
    if loaded and plist.read_bytes() == config:
        run(["launchctl", "kickstart", "-k", target], timeout=45)
        return
    if loaded:
        run(["launchctl", "bootout", target], timeout=45)
    write_file(plist, config)
    run(["launchctl", "bootstrap", DOMAIN, plist], timeout=45)


def rollback(pending):
    old = pending.get("previous")
    if old:
        point(CURRENT, RELEASES / old)
    for service in pending["services"]:
        original = DEPLOY / "original-plists" / (service + ".plist")
        restart(service, configure(service) if old else original.read_bytes())
    if old:
        healthy(old)
    else:
        CURRENT.unlink(missing_ok=True)
    PENDING.unlink()


def activate(revision, old, services):
    originals = DEPLOY / "original-plists"
    originals.mkdir(exist_ok=True)
    for service in services:
        saved = originals / (service + ".plist")
        if not saved.exists():
            write_file(saved, plist_for(service).read_bytes())
    journal = dict(previous=old, target=revision, services=services)
    write_json(PENDING, journal)
    try:
        point(CURRENT, RELEASES / revision)
        for service in services:
            restart(service, configure(service))
        healthy(revision)
        write_json(LIVE, dict(commit=revision, previous=old, publishedAt=now()))
    except BaseException:
        rollback(journal)
        raise
    PENDING.unlink()


def prune(keep):
    for path in RELEASES.iterdir():
        if path.name not in keep and re.fullmatch("[0-9a-f]{40}|[.]preparing", path.name):
            shutil.rmtree(path)


def share_runtime(stage, keys, changed):
    # Processes keep their physical working directory and Python resolves __file__.
    # Keep that directory alive across web-only and documentation releases.
    for kind, files in (("canvas", SERVER_FILES), ("team", ("app",))):
        if kind not in changed:
            continue
        bucket = SHARED / kind
        bucket.mkdir(parents=True, exist_ok=True)
        dest = bucket / keys[kind]
        partial = bucket / ".preparing"
        if partial.exists():
            shutil.rmtree(partial)
        partial.mkdir()
        for name in files:
            (stage / name).rename(partial / name)
        if dest.exists():
            shutil.rmtree(partial)
        else:
            partial.rename(dest)
        for name in files:
            (stage / name).symlink_to(dest / name)


def prune_runtime():
    retained = [read_json(d / "components.json") for d in RELEASES.iterdir() if d.is_dir()]
    for kind in ("canvas", "team"):
        bucket = SHARED / kind
        if bucket.exists():
            keep = {r.get(kind) for r in retained}
            for path in bucket.iterdir():
                if path.name not in keep and re.fullmatch(r"[0-9a-f]{64}|[.]preparing", path.name):
                    shutil.rmtree(path)


def trim_cache():
    for name, limit in (("go-cache", 2 * GIB), ("go-mod", 2 * GIB), ("bun", GIB), ("npm", GIB // 2)):
        path = CACHE / name
        if path.exists() and int(subprocess.check_output(["du", "-sk", str(path)]).split()[0]) * 1024 > limit:
            if name == "go-mod":
                run(["go", "clean", "-modcache"], CHECKOUT / "backend", build_env())
            else:
                shutil.rmtree(path)


def deploy(revision):
    if not re.fullmatch("[0-9a-f]{40}", revision) or git("rev-parse", "HEAD") != revision:
        raise ValueError("Revision does not match the managed checkout")
    RELEASES.mkdir(exist_ok=True)
    state = read_json(LIVE)
    pending = read_json(PENDING)
    if pending:
        if state.get("commit") == pending["target"]:
            healthy(state["commit"])
            PENDING.unlink()
        else:
            rollback(pending)
    old = state.get("commit")
    if old == revision:
        return 0
    previous = RELEASES / old if old else None
    keys = component_keys(revision)
    changed = change_set(read_json(previous / "components.json") if previous else {}, keys)
    candidate = RELEASES / revision
    prune({old, state.get("previous"), revision})
    prune_runtime()
    if not candidate.exists():
        if shutil.disk_usage(DEPLOY).free < MIN_FREE:
            trim_cache()
            if shutil.disk_usage(DEPLOY).free < MIN_FREE:
                print("Waiting for 8 GiB of free space before building.")
                return 75
        stage = RELEASES / ".preparing"
        stage.mkdir()
        try:
            print("Building", revision, ", ".join(sorted(changed)), flush=True)
            build(stage, previous, revision, changed)
            share_runtime(stage, keys, changed)
            write_json(stage / "components.json", keys)
            stage.rename(candidate)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
    services = [name for name in ("canvas", "team", "gateway") if name in changed]
    if active_jobs(changed):
        print("Waiting for active studio work to finish.")
        return 75
    checkpoint(changed, revision)
    activate(revision, old, services)
    prune({old, revision})
    prune_runtime()
    trim_cache()
    print("Published", revision, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(deploy(sys.argv[1]))
