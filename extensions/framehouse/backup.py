"""Portable projects with referenced media; imported files get new local IDs."""

from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED
from media import asset_path, ingest
from store import Problem, record, save_project, dump, MEDIA, db


def pack(project, output):
    assets = {s["assetId"] for s in project["shots"] if s.get("assetId")}
    if project.get("audioAssetId"):
        assets.add(project["audioAssetId"])
    with ZipFile(output, "w") as z:
        manifest = []
        for ident in sorted(assets):
            asset = record("assets", ident)
            path = asset_path(asset)
            member = "media/" + ident + path.suffix
            z.write(path, member, compress_type=ZIP_STORED)
            manifest.append(dict(id=ident, name=asset["name"], file=member))
        z.writestr(
            "project.json",
            dump(
                {
                    "format": "framehouse-project/1",
                    "project": project,
                    "assets": manifest,
                }
            ),
            compress_type=ZIP_DEFLATED,
        )


def unpack(name, blob):
    if name.lower().endswith(".json"):
        try:
            p = json.loads(blob)
        except (ValueError, UnicodeError):
            raise Problem("项目 JSON 无法解析。")
        if not isinstance(p, dict):
            raise Problem("项目 JSON 需要包含一个项目对象。")
        return save_project(p.get("project", p))
    staged = []
    try:
        with ZipFile(BytesIO(blob)) as z:
            members = z.infolist()
            if (
                len(members) > 130
                or sum(m.file_size for m in members) > 384 * 1024 * 1024
            ):
                raise Problem("项目包含的文件过多或过大。")
            entry = json.loads(z.read("project.json"))
            if entry.get("format") != "framehouse-project/1":
                raise Problem("无法识别项目包版本。")
            p = entry["project"]
            mapping = {}
            for a in entry["assets"]:
                ext = Path(a["file"]).suffix
                new = ingest(
                    Path(a["name"]).stem + ext,
                    z.read(a["file"]),
                    "项目包导入",
                    persist=False,
                )
                staged.append(new)
                mapping[a["id"]] = new["id"]
            for s in p["shots"]:
                if s.get("assetId"):
                    s["assetId"] = mapping[s["assetId"]]
            if p.get("audioAssetId"):
                p["audioAssetId"] = mapping[p["audioAssetId"]]
        with db() as c:
            c.executemany(
                "INSERT INTO assets VALUES (?,?)", [(a["id"], dump(a)) for a in staged]
            )
        return save_project(p)
    except Exception as e:
        with db() as c:
            for a in staged:
                c.execute("DELETE FROM assets WHERE id=?", (a["id"],))
                asset_path(a).unlink(missing_ok=True)
                if a.get("thumbnail", "").startswith("/media/"):
                    (MEDIA / Path(a["thumbnail"]).name).unlink(missing_ok=True)
        if isinstance(e, Problem):
            raise
        raise Problem("无法导入项目包，请选择从 Framehouse 导出的项目。")
