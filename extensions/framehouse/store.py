"""Local project storage and revision-checked saves."""

import contextlib
import json
import math
import os
from pathlib import Path
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4


ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
DATA = (
    Path(os.getenv("FRAMEHOUSE_DATA", str(ROOT / "studio-data"))).expanduser().resolve()
)
MEDIA, EXPORTS = DATA / "media", DATA / "exports"


def uid():
    return uuid4().hex


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Problem(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


@contextlib.contextmanager
def db():
    connection = sqlite3.connect(str(DATA / "studio.sqlite3"), timeout=20)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False)


def initialize():
    for path in (DATA, MEDIA, EXPORTS):
        path.mkdir(parents=True, exist_ok=True)
    with db() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript("""
          CREATE TABLE IF NOT EXISTS projects (id TEXT PRIMARY KEY, revision INTEGER, updated TEXT, data TEXT);
          CREATE TABLE IF NOT EXISTS assets (id TEXT PRIMARY KEY, data TEXT);
          CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, data TEXT);
          CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, project TEXT, created TEXT, data TEXT);
          CREATE TABLE IF NOT EXISTS versions (project TEXT, revision INTEGER, updated TEXT, title TEXT, count INTEGER, reason TEXT, data TEXT, PRIMARY KEY (project,revision));
          CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, project TEXT, data TEXT);
          CREATE INDEX IF NOT EXISTS proposals_by_project ON proposals(project);
          CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
        """)
        for (data,) in c.execute(
            "SELECT p.data FROM projects p WHERE NOT EXISTS (SELECT 1 FROM versions v WHERE v.project=p.id AND v.revision=p.revision)"
        ).fetchall():
            snapshot(c, json.loads(data), "工作室快照")
        for ident, data in c.execute("SELECT id,data FROM jobs").fetchall():
            job = json.loads(data)
            if job["status"] in ("running", "queued"):
                job.update(status="error", error="服务重启中断了导出，可以重新导出。")
                c.execute("UPDATE jobs SET data=? WHERE id=?", (dump(job), ident))
        if c.execute("SELECT 1 FROM meta WHERE key='samples'").fetchone():
            return
        from samples import samples

        assets, projects = samples()
        c.executemany(
            "INSERT INTO assets VALUES (?,?)", [(a["id"], dump(a)) for a in assets]
        )
        for project in projects:
            project.update(revision=1, updated=now())
            c.execute(
                "INSERT INTO projects VALUES (?,?,?,?)",
                (project["id"], 1, project["updated"], dump(project)),
            )
            snapshot(c, project, "原创样片")
        c.execute("INSERT INTO meta VALUES ('samples','1')")


def record(table, ident):
    if table not in ("projects", "assets", "jobs"):
        raise ValueError(table)
    with db() as c:
        r = c.execute("SELECT data FROM " + table + " WHERE id=?", (ident,)).fetchone()
    if not r:
        raise Problem("找不到这项记录。", 404)
    return json.loads(r[0])


def records(table):
    if table not in ("projects", "assets", "jobs"):
        raise ValueError(table)
    order = "updated DESC, rowid ASC" if table == "projects" else "rowid DESC"
    with db() as c:
        return [
            json.loads(r[0])
            for r in c.execute("SELECT data FROM " + table + " ORDER BY " + order)
        ]


def put_record(table, obj):
    if table not in ("assets", "jobs"):
        raise ValueError(table)
    with db() as c:
        c.execute(
            "INSERT OR REPLACE INTO " + table + " VALUES (?,?)", (obj["id"], dump(obj))
        )
    return obj


def label(v, maxlen=12000):
    return str(v or "").strip()[:maxlen]


def number(value, low, high, field):
    try:
        n = float(value)
        if not math.isfinite(n) or not low <= n <= high:
            raise ValueError()
        return n
    except (TypeError, ValueError, OverflowError):
        raise Problem(field + "超出支持范围。")


def normalize(raw):
    if not isinstance(raw, dict):
        raise Problem("项目格式错误。")
    p = {
        k: label(raw.get(k), limit)
        for k, limit in (
            ("title", 100),
            ("brief", 60000),
            ("style", 100),
            ("audioAssetId", 100),
        )
    }
    p["title"] = p["title"] or "未命名项目"
    if raw.get("directorSession"):
        p["directorSession"] = label(raw["directorSession"], 100)
    p["ratio"] = raw.get("ratio", "16:9")
    if p["ratio"] not in ("16:9", "9:16", "1:1", "2.39:1", "4:3", "2.35:1"):
        raise Problem("画幅不受支持。")
    p["count"] = int(number(raw.get("count", 6), 1, 120, "镜头数"))
    p["duration"] = number(raw.get("duration", 30), 1, 3600, "目标时长")
    p["shots"], p["edges"] = [], []
    assets = {a["id"]: a for a in records("assets")}
    shots = raw.get("shots", [])
    if not isinstance(shots, list) or len(shots) > 120:
        raise Problem("每个项目可包含最多 120 个镜头。")
    ids = set()
    for i, s in enumerate(shots):
        if not isinstance(s, dict):
            raise Problem("镜头格式错误。")
        shot = {
            k: label(s.get(k))
            for k in (
                "title",
                "description",
                "prompt",
                "camera",
                "voiceover",
                "assetId",
            )
        }
        shot["id"] = label(s.get("id"), 100) or uid()
        if shot["id"] in ids:
            raise Problem("镜头标识重复。")
        ids.add(shot["id"])
        if shot["assetId"] and (
            shot["assetId"] not in assets or assets[shot["assetId"]]["type"] == "audio"
        ):
            raise Problem("第 %d 镜的画面素材不可用。" % (i + 1))
        shot["title"] = shot["title"] or "镜头 %02d" % (i + 1)
        shot["duration"] = number(s.get("duration", 4), 0.1, 600, "镜头时长")
        shot["trimStart"] = number(s.get("trimStart", 0), 0, 172800, "入点")
        shot["x"] = number(
            s.get("x", 50 + (i % 3) * 300), -100000, 100000, "画布横坐标"
        )
        shot["y"] = number(
            s.get("y", 50 + (i // 3) * 230), -100000, 100000, "画布纵坐标"
        )
        stage = s.get("stage")
        if stage is not None:
            if not isinstance(stage, dict) or len(dump(stage)) > 8192:
                raise Problem("机位预演数据无效。")
            shot["stage"] = stage
        extras = s.get("extras")
        if extras is not None:
            if not isinstance(extras, dict) or len(dump(extras)) > 80000:
                raise Problem("逐镜制作资料格式或长度不符。")
            shot["extras"] = extras
        p["shots"].append(shot)
    if sum(s["duration"] for s in p["shots"]) > 3600:
        raise Problem("时间线总长度最多为 60 分钟。")
    if p["audioAssetId"] and (
        p["audioAssetId"] not in assets or assets[p["audioAssetId"]]["type"] != "audio"
    ):
        raise Problem("配乐素材不可用。")
    seen = set()
    edges = raw.get("edges", [])
    if not isinstance(edges, list) or any(not isinstance(e, dict) for e in edges):
        raise Problem("连线必须是对象列表。")
    for e in edges:
        f, t = e.get("from"), e.get("to")
        if f in ids and t in ids and f != t and (f, t) not in seen:
            p["edges"].append({"from": f, "to": t})
            seen.add((f, t))
    steps = raw.get("steps", [])
    p["steps"] = [
        {"role": label(s.get("role"), 100), "output": label(s.get("output"))}
        for s in steps[:200]
        if isinstance(s, dict)
    ]
    cover = next(
        (
            assets[s["assetId"]].get("thumbnail") or assets[s["assetId"]]["url"]
            for s in p["shots"]
            if s["assetId"]
        ),
        "",
    )
    p["cover"] = cover
    return p


def snapshot(c, project, reason):
    c.execute(
        "INSERT INTO versions VALUES (?,?,?,?,?,?,?)",
        (
            project["id"],
            project["revision"],
            project["updated"],
            project["title"],
            len(project["shots"]),
            reason,
            dump(project),
        ),
    )
    c.execute(
        "DELETE FROM versions WHERE project=? AND revision<=?",
        (project["id"], project["revision"] - 100),
    )


def save_project(raw, ident=None, expected=None, reason="工作台编辑"):
    project = normalize(raw)
    project["updated"] = now()
    if ident is None:
        project.update(id=uid(), revision=1)
        with db() as c:
            c.execute(
                "INSERT INTO projects VALUES (?,?,?,?)",
                (project["id"], 1, project["updated"], dump(project)),
            )
            snapshot(c, project, "项目创建")
    else:
        if not isinstance(expected, int):
            raise Problem("缺少有效项目版本，请重新打开项目。", 409)
        project.update(id=ident, revision=expected + 1)
        with db() as c:
            change = c.execute(
                "UPDATE projects SET revision=?,updated=?,data=? WHERE id=? AND revision=?",
                (expected + 1, project["updated"], dump(project), ident, expected),
            )
            if change.rowcount != 1:
                raise Problem("项目已在其他窗口更改。请先重新打开最新版本。", 409)
            snapshot(c, project, reason)
    return project


def log_run(project_id, skill_id, result):
    entry = dict(result, id=uid(), skillId=skill_id, created=now())
    with db() as c:
        c.execute(
            "INSERT INTO runs VALUES (?,?,?,?)",
            (entry["id"], project_id, entry["created"], dump(entry)),
        )
    return entry


def history(project_id):
    with db() as c:
        return [
            json.loads(r[0])
            for r in c.execute(
                "SELECT data FROM runs WHERE project=? ORDER BY rowid DESC LIMIT 100",
                (project_id,),
            )
        ]
