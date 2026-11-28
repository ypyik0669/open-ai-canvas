#!/usr/bin/env python3
"""Framehouse single-user studio. Run with python3 server.py."""

import argparse
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import tempfile
import threading
import traceback
from urllib.parse import parse_qs, quote, unquote, urlsplit
from zipfile import ZipFile

import backup
import connectors
import engine
from engine import media_tools
import media
import revisions
import recipes
import director_service
from store import (
    EXPORTS,
    MEDIA,
    PUBLIC,
    Problem,
    db,
    dump,
    history,
    initialize,
    log_run,
    now,
    put_record,
    record,
    records,
    save_project,
    uid,
)

MAX_UPLOAD = 384 * 1024 * 1024


def upstream_job(asset, tool, options=None):
    options = options or {}
    if asset["type"] != "video":
        raise Problem("请选择一个视频素材。")
    if not media_tools.runtimes().get(tool):
        raise Problem("本机未配置该上游工具。", 409)
    subtitle = options.get("srt", "")
    platform = options.get("platform", "douyin")
    if (
        not isinstance(subtitle, str)
        or len(subtitle) > 512000
        or (subtitle and "-->" not in subtitle)
    ):
        raise Problem("请输入有效的 SRT 字幕（最多 512 KB）。")
    if tool == "autoclip" and platform not in media_tools.PLATFORMS:
        raise Problem("AutoClip 发布平台无效。")
    job = dict(
        id=uid(),
        title=asset["name"],
        status="queued",
        progress=0,
        created=now(),
        error="",
        url="",
    )
    put_record("jobs", job)

    def work():
        state = dict(job, status="running", progress=5)
        put_record("jobs", state)
        try:
            if tool == "rea-video":
                with tempfile.TemporaryDirectory(dir=EXPORTS) as folder:
                    result = media_tools.analyze(media.asset_path(asset), folder)
                    with ZipFile(EXPORTS / (job["id"] + ".zip"), "w") as z:
                        for f in Path(result["output"]).rglob("*"):
                            if f.is_file() and not f.is_symlink():
                                z.write(f, f.relative_to(folder))
                ext = ".zip"
            else:
                with tempfile.TemporaryDirectory(dir=EXPORTS) as folder:
                    sub_path = None
                    if subtitle:
                        sub_path = Path(folder) / "dialogue.srt"
                        sub_path.write_text(subtitle, encoding="utf8")
                    result = media_tools.autoclip(
                        media.asset_path(asset), platform=platform, subtitle=sub_path
                    )
                if result.get("timed_out"):
                    raise Problem(
                        "AutoClip 等待超时。请检查本地 AutoClip 项目 "
                        + str(result.get("project_id", ""))
                    )
                report = (
                    media_tools.autoclip_outputs(result["project_id"])
                    if result.get("project_id")
                    else result
                )
                phase = report.get("status", result.get("status", ""))
                if phase not in ("completed", "partial"):
                    raise Problem("AutoClip 未生成成片。当前状态 " + str(phase))
                root = Path(report["project_dir"]).resolve()
                ext = ".zip"
                files = []
                for i, row in enumerate(report.get("outputs", []), 1):
                    for key in ("video_path", "kit_path"):
                        f = Path(row.get(key) or "").resolve()
                        if root in f.parents and f.is_file():
                            files.append((f, f"{i:02d}/" + f.name))
                if not files:
                    raise Problem("AutoClip 完成响应中缺少可下载的视频或发布包。")
                with ZipFile(EXPORTS / (job["id"] + ext), "w") as z:
                    for f, member in files:
                        z.write(f, member)
                    z.writestr(
                        "manifest.json",
                        dump(
                            {
                                "project": result.get("project_id"),
                                "platform": platform,
                                "status": phase,
                                "files": [m for f, m in files],
                            }
                        ),
                    )
                if phase == "partial":
                    state["detail"] = "部分版本已完成，已收集可用成片。"
            state.update(status="done", progress=100, url="/exports/" + job["id"] + ext)
        except Exception as exc:
            state.update(status="error", error=str(exc)[:400])
        put_record("jobs", state)

    media.pool.submit(work)
    return job


class LocalServer(ThreadingHTTPServer):
    request_queue_size = 96


class Studio(BaseHTTPRequestHandler):
    server_version = "Framehouse/1.0"

    def json(self, value, code=200):
        data = dump(value).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def body(self, max_bytes):
        length = int(self.headers.get("Content-Length", 0))
        if not 0 < length <= max_bytes:
            raise Problem("文件或请求过大，或内容为空。", 413)
        data = self.rfile.read(length)
        if len(data) != length:
            raise Problem("未能读取完整文件。")
        return data

    def payload(self):
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            raise Problem("需要 JSON 格式的请求。", 415)
        p = json.loads(self.body(4 * 1024 * 1024))
        if not isinstance(p, dict):
            raise Problem("数据格式错误。")
        return p

    def upload(self):
        ct = self.headers.get("Content-Type", "")
        if not ct.startswith("multipart/form-data"):
            raise Problem("需要上传一个文件。", 415)
        msg = BytesParser(policy=policy.default).parsebytes(
            ("Content-Type: " + ct + "\r\nMIME-Version: 1.0\r\n\r\n").encode()
            + self.body(MAX_UPLOAD)
        )
        for part in msg.iter_parts():
            if (
                part.get_param("name", header="content-disposition") == "file"
                and part.get_filename()
            ):
                return part.get_filename(), part.get_payload(decode=True)
        raise Problem("缺少 file 文件字段。")

    def download(self, data, name, typ):
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Content-Type", typ)
        self.send_header(
            "Content-Disposition",
            "attachment; filename*=UTF-8''" + quote(name, safe=""),
        )
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def file(self, path, name=None):
        if not path.is_file():
            raise Problem("文件不存在。", 404)
        size = path.stat().st_size
        start, end = 0, size - 1
        partial = self.headers.get("Range")
        if partial:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", partial)
            if not m or not any(m.groups()):
                raise Problem("无效的媒体范围。", 416)
            if m[1]:
                start = int(m[1])
                end = min(end, int(m[2])) if m[2] else end
            else:
                start = max(0, size - int(m[2]))
            if start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return
        self.send_response(206 if partial else 200)
        self.send_header(
            "Content-Type",
            mimetypes.guess_type(str(path))[0] or "application/octet-stream",
        )
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("X-Content-Type-Options", "nosniff")
        if name:
            self.send_header(
                "Content-Disposition",
                "attachment; filename*=UTF-8''" + quote(name, safe=""),
            )
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command != "HEAD":
            with path.open("rb") as fp:
                fp.seek(start)
                remaining = end - start + 1
                while remaining:
                    chunk = fp.read(min(1024 * 256, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)

    def route(self):
        host = self.headers.get("Host", "")
        if host not in (
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        ):
            raise Problem("仅允许本机工作台访问。", 403)
        if self.command not in ("HEAD", "GET"):
            origin = self.headers.get("Origin")
            if origin and origin != "http://" + host:
                raise Problem("请求来源与工作台不一致。", 403)
        url = urlsplit(self.path)
        path = unquote(url.path)
        parts = path.strip("/").split("/")
        get = self.command in ("GET", "HEAD")
        post = self.command == "POST"
        if parts[0] != "api":
            if not get:
                raise Problem("方法不支持。", 405)
            base = {"media": MEDIA, "exports": EXPORTS}.get(parts[0], PUBLIC)
            rel = parts[1:] if base != PUBLIC else parts
            target = (
                base.joinpath(*rel) if path != "/" else PUBLIC / "index.html"
            ).resolve()
            if base.resolve() not in target.parents or any(
                x.startswith(".") for x in rel
            ):
                raise Problem("无效的文件路径。", 404)
            return self.file(target)
        if parts[:2] == ["api", "providers"]:
            import providerhub, cloud_jobs
            q = parse_qs(url.query)
            owner = getattr(self, "team_member", "本机")
            if parts[2:] == [] and get: return self.json(providerhub.overview())
            if parts[2:] == ["model"] and get:
                return self.json(providerhub.model_detail(q.get("source",[""])[0],q.get("id",[""])[0]))
            if parts[2:] == ["controls"] and get:
                return self.json(providerhub.enum_controls(q.get("source",[""])[0],q.get("id",[""])[0]))
            if parts[2:] == ["skills"] and get:
                return self.json(providerhub.public_skills(q.get("source",[""])[0],q.get("q",[""])[0]))
            if parts[2:] == ["runs"]:
                if get: return self.json(cloud_jobs.history(owner))
                if post: return self.json(cloud_jobs.submit(owner,self.payload()),201)
            if len(parts)==4 and parts[2]=="runs" and get:
                return self.json(cloud_jobs.refresh(owner,parts[3]))
            raise Problem("未找到这个服务操作。",404)
        if parts == ["api", "shutdown"] and post:
            if self.payload().get("service") != "framehouse":
                raise Problem("工作台标识无效。")
            if director_service.chatting:
                raise Problem("导演正在回答消息，请等待本轮讨论完成后再停止服务。", 409)
            if any(job["status"] in ("queued", "running") for job in records("jobs")):
                raise Problem("正在处理导出或剪辑，请在任务完成后停止工作台。", 409)
            if connectors.read_saved().get("localMode"):
                connectors.local_mode(False)
            self.json({"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        if parts == ["api", "status"] and get:
            return self.json(
                dict(
                    app="framehouse",
                    team=bool(getattr(self,"team_member",None)),
                    **connectors.status(),
                    tools=media_tools.runtimes(),
                )
            )
        if parts == ["api", "local-model"] and post:
            choice = self.payload().get("action")
            if choice not in ("start", "stop"):
                raise Problem("未知的模型操作。")
            return self.json(connectors.local_mode(choice == "start"))
        if parts == ["api", "settings"] and post:
            connectors.configure(self.payload())
            return self.json(connectors.status())
        if parts == ["api", "projects"]:
            if get:
                projects = records("projects")
                if parse_qs(url.query).get("summary") == ["1"]:
                    projects = [
                        {
                            **{
                                k: p.get(k, "")
                                for k in (
                                    "id",
                                    "title",
                                    "style",
                                    "ratio",
                                    "revision",
                                    "updated",
                                    "cover",
                                    "directorSession",
                                )
                            },
                            "shots": [{"duration": s["duration"]} for s in p["shots"]],
                        }
                        for p in projects
                    ]
                return self.json(projects)
            if post:
                return self.json(save_project(self.payload()), 201)
        if parts == ["api", "import"] and post:
            return self.json(backup.unpack(*self.upload()), 201)
        if parts == ["api", "assets"]:
            if get:
                return self.json(records("assets"))
            if post:
                return self.json(media.ingest(*self.upload()), 201)
        if len(parts) == 4 and parts[1] == "assets" and post:
            asset = record("assets", parts[2])
            if parts[3] == "analyze":
                return self.json(media.cuts(asset))
            if parts[3] in ("rea-video", "autoclip"):
                return self.json(
                    upstream_job(
                        asset,
                        parts[3],
                        self.payload()
                        if int(self.headers.get("Content-Length", 0))
                        else {},
                    ),
                    202,
                )
        if parts == ["api", "recipes"]:
            if get:
                return self.json(recipes.catalog())
            if post:
                return self.json(recipes.create(self.payload()), 201)
        if (
            len(parts) == 4
            and parts[1] == "recipes"
            and parts[3] == "favorite"
            and post
        ):
            return self.json(
                recipes.favorite(parts[2], self.payload().get("value") is True)
            )
        if parts == ["api", "director"]:
            if get:
                return self.json(director_service.summaries())
            if post:
                return self.json(director_service.create(self.payload()), 201)
        if len(parts) >= 3 and parts[1] == "director":
            ident = parts[2]
            if len(parts) == 3 and get:
                return self.json(director_service.fetch(ident))
            if parts[3:] == ["canvas"] and post and getattr(self,"team_member",None):
                from http.cookies import SimpleCookie
                import canvas_accounts
                jar=SimpleCookie(self.headers.get("Cookie","")); native=jar.get(canvas_accounts.NATIVE_COOKIE)
                return self.json(canvas_accounts.publish_session(director_service.fetch(ident),native.value if native else ""))
            if parts[3:] == ["recipe"] and post:
                return self.json(director_service.choose_recipe(ident, self.payload()))
            if parts[3:] == ["chat"] and post:
                return self.json(director_service.chat(ident, self.payload()))
            if parts[3:] == ["produce"] and post:
                return self.json(director_service.launch(ident, self.payload()), 202)
            if parts[3:] == ["download"] and get:
                item = director_service.fetch(ident)
                return self.download(
                    director_service.bundle(item),
                    item["title"] + " · 文字制作包.zip",
                    "application/zip",
                )
        if parts == ["api", "skills"] and get:
            return self.json(engine.skills())
        if parts[1:2] == ["jobs"] and get:
            return self.json(
                record("jobs", parts[2]) if len(parts) == 3 else records("jobs")
            )
        if len(parts) >= 3 and parts[1] == "projects":
            ident = parts[2]
            p = record("projects", ident)
            resource = parts[3:]
            if not resource:
                if get:
                    return self.json(p)
                if self.command == "PUT":
                    body = self.payload()
                    return self.json(save_project(body, ident, body.get("revision")))
                if self.command == "DELETE":
                    body = self.payload()
                    with db() as c:
                        if not c.execute(
                            "DELETE FROM projects WHERE id=? AND revision=?",
                            (ident, body.get("revision")),
                        ).rowcount:
                            raise Problem("项目已变更，请刷新重试。", 409)
                        for table in ("runs", "versions", "proposals"):
                            c.execute(
                                "DELETE FROM " + table + " WHERE project=?", (ident,)
                            )
                    return self.json({"ok": True})
            if resource == ["proposals"] and post:
                return self.json(revisions.proposal(p, self.payload()), 201)
            if (
                len(resource) == 3
                and resource[0] == "proposals"
                and resource[2] == "apply"
                and post
            ):
                return self.json(
                    revisions.apply_proposal(p, resource[1], self.payload())
                )
            if resource == ["versions"] and get:
                return self.json(revisions.versions(ident))
            if (
                len(resource) == 3
                and resource[0] == "versions"
                and resource[2] == "restore"
                and post
            ):
                return self.json(
                    revisions.restore(
                        ident, int(resource[1]), self.payload().get("revision")
                    )
                )
            if (
                len(resource) == 3
                and resource[0] == "results"
                and resource[2] == "import"
                and post
            ):
                item = next(
                    (
                        r
                        for r in history(ident)
                        if r["id"] == resource[1] and r["skillId"] == "libtv-status"
                    ),
                    None,
                )
                i = self.payload().get("index")
                if (
                    not item
                    or type(i) is not int
                    or not 0 <= i < len(item.get("media", []))
                ):
                    raise Problem("未找到该次会话的生成物。", 404)
                return self.json(connectors.import_result(item["media"][i]), 201)
            if resource == ["plan"] and post:
                body = self.payload()
                if body.get("revision") != p["revision"]:
                    raise Problem("项目已变更，请重新打开。", 409)
                opts = {
                    k: body.get(k, p.get(k))
                    for k in ("brief", "count", "duration", "style")
                }
                plan = engine.plan(**opts, provider=body.get("provider", "local"))
                shots = [dict(s, id=uid()) for s in plan["shots"]]
                p.update(
                    opts,
                    shots=shots,
                    steps=plan["steps"],
                    edges=[
                        {"from": a["id"], "to": b["id"]}
                        for a, b in zip(shots, shots[1:])
                    ],
                )
                saved = save_project(p, ident, body["revision"], reason="导演分镜编排")
                log_run(
                    ident,
                    "plan",
                    {
                        "title": "分镜编排 · "
                        + ("本地规则" if plan["provider"] == "local" else "模型"),
                        "text": "\n".join(
                            s["role"] + " · " + s["output"] for s in plan["steps"]
                        ),
                    },
                )
                return self.json(saved)
            if len(resource) == 2 and resource[0] == "skills" and post:
                body = self.payload()
                ids = {s["assetId"] for s in p["shots"] if s["assetId"]}
                p["assets"] = [a for a in records("assets") if a["id"] in ids]
                result = engine.run_skill(resource[1], p, body.get("instruction", ""))
                return self.json(log_run(ident, resource[1], result))
            if (
                len(resource) == 3
                and resource[0] == "shots"
                and resource[2] in ("image", "title-card")
                and post
            ):
                body = self.payload()
                if p["revision"] != body.get("revision"):
                    raise Problem("项目已变更，请重新打开后生成。", 409)
                shot = next((s for s in p["shots"] if s["id"] == resource[1]), None)
                if not shot:
                    raise Problem("镜头不存在。", 404)
                prompt = shot["prompt"] or shot["description"]
                if not prompt and resource[2] == "image":
                    raise Problem("请先填写镜头描述或提示词。")
                if resource[2] == "title-card":
                    from title_card import make_clip

                    asset = make_clip(body, shot, p["ratio"])
                else:
                    asset = connectors.generate_image(prompt)
                shot["assetId"] = asset["id"]
                try:
                    saved = save_project(p, ident, body["revision"])
                except Problem as e:
                    if e.status == 409:
                        raise Problem(
                            "生成素材已存入素材库。项目有新版本，请重新打开后绑定。",
                            409,
                        )
                    raise
                return self.json(saved)
            if resource == ["history"] and get:
                return self.json(history(ident))
            if resource == ["render"] and post:
                return self.json(media.launch(p), 202)
            if resource == ["export"] and get:
                fmt = parse_qs(url.query).get("format", ["json"])[0]
                if fmt == "bundle":
                    with tempfile.NamedTemporaryFile(suffix=".zip", dir=EXPORTS) as f:
                        backup.pack(p, f)
                        f.flush()
                        return self.file(Path(f.name), p["title"] + ".framehouse.zip")
                outputs = {
                    "json": (dump(p), "application/json"),
                    "srt": (media.captions(p), "application/x-subrip"),
                    "edl": (media.edl(p), "text/plain"),
                }
                if fmt not in outputs:
                    raise Problem("未知导出格式。")
                text, typ = outputs[fmt]
                return self.download(
                    text.encode(), p["title"] + "." + fmt, typ + "; charset=utf-8"
                )
        raise Problem("接口不存在。", 404)

    def dispatch(self):
        try:
            self.route()
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Problem as e:
            self.json({"error": str(e)}, e.status)
        except engine.ProviderError as e:
            self.json({"error": str(e)}, 502)
        except (ValueError, TypeError, KeyError) as e:
            self.json({"error": str(e)[:450]}, 400)
        except Exception:
            traceback.print_exc()
            self.json({"error": "操作未能完成，详情已记录在本地服务日志。"}, 500)

    do_GET = do_HEAD = do_POST = do_PUT = do_DELETE = dispatch


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--port", type=int, default=int(os.getenv("FRAMEHOUSE_PORT", "48765"))
    )
    args = parser.parse_args()
    initialize()
    director_service.initialize()
    connectors.apply(connectors.read_saved())
    server = LocalServer(("127.0.0.1", args.port), Studio)
    print(f"Framehouse  http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
