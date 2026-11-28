"""Persistent director conversations, background production, and delivery."""

import csv
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO, StringIO
import json
import threading
from zipfile import ZipFile, ZIP_DEFLATED
from store import (
    ROOT,
    Problem,
    db,
    dump,
    label,
    now,
    put_record,
    record,
    save_project,
    uid,
)
import media
import recipes
import direction_state as direction

SAMPLE = "studio-tour"
pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="director")
lock = threading.RLock()


def initialize():
    recipes.initialize()
    with db() as c:
        c.execute(
            "CREATE TABLE IF NOT EXISTS director_sessions (id TEXT PRIMARY KEY, updated TEXT, data TEXT)"
        )
    sample = ROOT / "productions" / "studio-tour.json"
    if not sample.exists():
        return
    with lock, db() as c:
        if c.execute(
            "SELECT 1 FROM director_sessions WHERE id=?", (SAMPLE,)
        ).fetchone():
            return
        prod = json.loads(sample.read_text())
        seed(prod)


def message(role, text):
    return {"role": role, "text": text, "created": now()}


def save(item):
    item["updated"] = now()
    with db() as c:
        c.execute(
            "INSERT OR REPLACE INTO director_sessions VALUES (?,?,?)",
            (item["id"], item["updated"], dump(item)),
        )
    return item


def seed(prod):
    brief = prod["brief"]
    try:
        project = record("projects", "red-dune")
        if project.get("directorSession") != SAMPLE:
            project = save_project(
                dict(project, directorSession=SAMPLE),
                project["id"],
                project["revision"],
                reason="关联导演会话",
            )
    except Problem:
        project = save_project(project_for(prod, SAMPLE))
    session = dict(
        id=SAMPLE,
        title="赤沙回声 · 导演示例",
        brief=brief,
        recipe="shot-design",
        engine="ondevice",
        projectId=project["id"],
        jobId="",
        status="done",
        production=prod,
        messages=[
            message("user", brief),
            message(
                "assistant",
                "我把短片拆成荒原、人物和接收器三个镜头。你可以查看文字包，或继续和我讨论节奏与镜头语言。",
            ),
        ],
    )
    save(session)


def fetch(ident):
    with db() as c:
        row = c.execute(
            "SELECT data FROM director_sessions WHERE id=?", (ident,)
        ).fetchone()
    if not row:
        raise Problem("找不到这段导演会话。", 404)
    item = json.loads(row[0])
    if (item.get("plan") or {}).get("schema") != direction.PLAN_SCHEMA:
        item["plan"] = direction.build(
            item["brief"],
            direction.user_turns(item["messages"]),
            item["recipe"],
            recipes.catalog(),
        )
    item["conversationBusy"] = ident in chatting
    # A restart marks outstanding jobs failed in the shared durable queue.
    if item.get("jobId") and item["status"] in ("queued", "running"):
        job = record("jobs", item["jobId"])
        if job["status"] == "error":
            item["status"] = "error"
    return item


def summaries():
    with db() as c:
        rows = [
            json.loads(r[0])
            for r in c.execute(
                "SELECT data FROM director_sessions ORDER BY updated DESC,rowid DESC"
            )
        ]
    return [
        {
            k: r.get(k, "")
            for k in (
                "id",
                "title",
                "updated",
                "recipe",
                "status",
                "projectId",
                "jobId",
            )
        }
        for r in rows
    ]


def engine_name(value):
    if isinstance(value,str) and value.startswith("relay:"):
        from providerhub import relay_director
        relay_director(value[6:])
        return value
    if value not in ("ondevice", "configured"):
        raise Problem("请选择本机导演或已配置的模型。")
    return value


def create(body):
    brief = body.get("brief", "")
    if not isinstance(brief, str) or not 1 <= len(brief.strip()) <= 60000:
        raise Problem("请粘贴 1–60000 字的创作简报。")
    brief = brief.strip()
    recipe = body.get("recipe") or "auto"
    plan = direction.build(brief, [], recipe, recipes.catalog())
    note = "已收到完整简报。" + direction.summary(plan) + " 可以直接在这里补充或修改。"

    fallback = (brief.splitlines()[0] or "创作简报")[:32]
    return save(
        dict(
            id=uid(),
            title=label(body.get("title"), 90) or fallback,
            brief=brief,
            engine=engine_name(body.get("engine", "ondevice")),
            recipe=recipe,
            plan=plan,
            status="draft",
            projectId="",
            jobId="",
            messages=[
                message("user", brief),
                message("assistant", note),
            ],
            production=None,
        )
    )


def project_for(prod, session_id):
    shots = []
    for i, source in enumerate(prod["shots"]):
        s = dict(source)
        s["id"] = str(s.get("id") or uid())
        s.setdefault("x", 50 + (i % 5) * 268)
        s.setdefault("y", 60 + (i // 5) * 224)
        shots.append(s)
    return dict(
        title=prod["title"],
        brief=prod.get("brief", ""),
        style=prod.get("style", "剧情短片"),
        ratio=prod.get("ratio", "9:16"),
        duration=sum(float(s["duration"]) for s in shots),
        count=len(shots),
        shots=shots,
        steps=prod.get("steps", []),
        edges=[{"from": a["id"], "to": b["id"]} for a, b in zip(shots, shots[1:])],
        directorSession=session_id,
    )


def active(item, field):
    job_id = item.get(field, "")
    return bool(job_id and record("jobs", job_id)["status"] in ("queued", "running"))


def choose_recipe(ident, body):
    with lock:
        item = fetch(ident)
        if ident in chatting or active(item, "jobId"):
            raise Problem("请等本轮结束后再更换工作流。", 409)
        target = body.get("recipe")
        if not isinstance(target, str):
            raise Problem("请选择一个工作流。")
        item["plan"] = direction.build(
            item["brief"],
            direction.user_turns(item["messages"]),
            target,
            recipes.catalog(),
        )
        item["recipe"] = target
        return save(item)


def chat(ident, body):
    instruction = label(body.get("instruction"), 20000)
    if not instruction:
        raise Problem("请输入希望导演处理的问题。")
    with lock:
        session = fetch(ident)
        engine = engine_name(body.get("engine") or session["engine"])
        recipe = body.get("recipe") or session["recipe"]
        catalog = recipes.catalog()
        plan = direction.build(
            session["brief"],
            direction.user_turns(session["messages"], instruction),
            recipe,
            catalog,
        )
        method = direction.method(plan, catalog)
        if active(session, "jobId"):
            raise Problem("文字资料还在整理，完成后可以继续修改。", 409)
        if session.get("conversationBusy") and ident in chatting:
            raise Problem("上一条消息还在处理。", 409)
        chatting.add(ident)
        session.update(conversationBusy=True)
        save(session)
    try:
        from production_agent import converse

        exact = (
            direction.recap(instruction, plan)
            or direction.compare_specs(instruction, plan)
            or direction.acknowledge(session["plan"], plan, instruction)
            or direction.exact_memory(
                session["brief"], session["messages"], instruction, plan
            )
        )
        result = (
            {"reply": exact}
            if exact
            else converse(
                session["brief"],
                session.get("production"),
                session["messages"],
                instruction,
                engine,
                plan=plan,
                method=method,
            )
        )
        reply = label(result.get("reply"), 40000)
        if not reply:
            raise Problem("模型没有返回答复，请重试。", 502)
        with lock:
            latest = fetch(ident)
            latest["messages"].extend(
                [message("user", instruction), message("assistant", reply)]
            )
            latest.update(
                conversationBusy=False, plan=plan, recipe=recipe, engine=engine
            )
            return save(latest)
    finally:
        with lock:
            chatting.discard(ident)
            latest = fetch(ident)
            if latest.get("conversationBusy"):
                latest["conversationBusy"] = False
                save(latest)


chatting = set()


def launch(ident, body):
    field = "jobId"
    with lock:
        item = fetch(ident)
        if active(item, field):
            return record("jobs", item[field])
        if ident in chatting:
            raise Problem("请等待导演答复后再开始制作。", 409)
        item["engine"] = engine_name(body.get("engine") or item["engine"])
        item["recipe"] = body.get("recipe") or item["recipe"]
        instruction = label(body.get("instruction"), 20000)
        if instruction:
            item["messages"].append(message("user", instruction))
        catalog = recipes.catalog()
        feedback = direction.user_turns(item["messages"])
        plan = direction.build(item["brief"], feedback, item["recipe"], catalog)
        item["plan"] = plan
        method = direction.method(plan, catalog)
        job = dict(
            id=uid(),
            title=item["title"] + " · 导演文字包",
            projectId=item["projectId"],
            sessionId=ident,
            status="queued",
            progress=0,
            created=now(),
            detail="准备制作",
            error="",
            url="",
        )
        put_record("jobs", job)
        item[field] = job["id"]
        item["status"] = "queued"
        save(item)
        old = None
        if item["projectId"]:
            try:
                old = record("projects", item["projectId"])
            except Problem as e:
                if e.status != 404:
                    raise

    def work():
        def progress(percent, detail):
            job.update(
                status="running",
                progress=max(1, min(99, int(percent))),
                detail=label(detail, 360),
            )
            put_record("jobs", job)

        try:
            progress(2, "正在读取原始简报与会话")
            from production_agent import produce

            context = direction.production_context(item["brief"], feedback, plan)
            prod = produce(
                context,
                item["engine"],
                method,
                progress,
                previous=item.get("production"),
            )
            if len(prod.get("sections", [])) != 8 or not prod.get("shots"):
                raise Problem("本轮制作资料不完整，原稿已保留。")
            projected = project_for(prod, ident)
            if old:
                for s in projected["shots"]:
                    same = next(
                        (
                            o
                            for o in old["shots"]
                            if o["id"] == s["id"] and o["prompt"] == s["prompt"]
                        ),
                        None,
                    )
                    if same:
                        s.update(assetId=same["assetId"], x=same["x"], y=same["y"])
                try:
                    proj = save_project(
                        projected,
                        old["id"],
                        old["revision"],
                        reason="导演会话 · 制作包",
                    )
                except Problem as e:
                    if e.status != 409:
                        raise
                    proj = save_project(projected)
            else:
                proj = save_project(projected)
            for s, saved in zip(prod["shots"], proj["shots"]):
                s["id"] = saved["id"]
            url = "/api/director/" + ident + "/download"
            notice = f"本轮完成《{prod['title']}》，共 {len(proj['shots'])} 镜、{sum(s['duration'] for s in proj['shots']):g} 秒。八项成果已整理，分镜已同步到画布。"
            with lock:
                latest = fetch(ident)
                latest.update(
                    production=prod,
                    projectId=proj["id"],
                    title=prod["title"],
                    status="done",
                )
                save(latest)
            job["projectId"] = proj["id"]
            with lock:
                latest = fetch(ident)
                latest["messages"].append(message("assistant", notice))
                save(latest)
            job.update(status="done", progress=100, url=url, detail=notice)
        except Exception as e:
            job.update(status="error", error=str(e)[:650], detail="本轮制作中断")
            with lock:
                latest = fetch(ident)
                latest["status"] = "error"
                save(latest)
        finally:
            put_record("jobs", job)

    pool.submit(work)
    return job


def bundle(session):
    prod = session.get("production")
    if not prod:
        raise Problem("制作包尚未就绪。")
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_DEFLATED) as z:
        z.writestr("原始简报.txt", session["brief"])
        z.writestr("导演会话.json", dump(session["messages"]))
        z.writestr("制作档案.json", dump(prod))
        if session.get("projectId"):
            try:
                z.writestr(
                    "画布项目.json", dump(record("projects", session["projectId"]))
                )
            except Problem:
                pass
        for i, sec in enumerate(prod["sections"], 1):
            name = "".join(ch for ch in sec["title"] if ch.isalnum() or ch in " ·_－")[
                :60
            ]
            z.writestr(
                f"{i:02d}-{name}.md",
                "# " + sec["title"] + "\n\n" + str(sec.get("body", "")),
            )
        rows = StringIO()
        table = csv.writer(rows)
        table.writerow(
            [
                "镜号",
                "时间入",
                "时间出",
                "秒",
                "景别／运镜",
                "画面与动作",
                "台词",
                "声音",
                "后期",
                "连续性",
                "中文关键帧",
                "英文关键帧",
                "中文视频",
                "英文视频",
                "避免",
            ]
        )
        t = 0
        subtitles = []
        for i, s in enumerate(prod["shots"], 1):
            x = s.get("extras", {})
            end = t + s["duration"]
            values = [
                i,
                media.stamp(t, "."),
                media.stamp(end, "."),
                s["duration"],
                s.get("camera"),
                s.get("description"),
                x.get("dialogue", s.get("voiceover")),
                x.get("sound"),
                x.get("post"),
                x.get("continuity"),
                x.get("zhKeyframe"),
                x.get("enKeyframe"),
                x.get("zhVideo", s.get("prompt")),
                x.get("enVideo"),
                x.get("negative"),
            ]
            table.writerow(
                [
                    (
                        "'" + v
                        if isinstance(v, str) and v.startswith(("=", "+", "-", "@"))
                        else v
                    )
                    for v in values
                ]
            )
            line = x.get("subtitle") or s.get("voiceover", "")
            if line:
                subtitles.append(
                    f"{len(subtitles) + 1}\n{media.stamp(t)} --> {media.stamp(end)}\n{line}\n"
                )
            t = end
        z.writestr("逐镜交付.csv", b"\xef\xbb\xbf" + rows.getvalue().encode())
        z.writestr("对白字幕.srt", "\n".join(subtitles))
    return out.getvalue()
