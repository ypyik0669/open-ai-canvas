"""Bounded shot revision proposals with explicit review before application."""

import re
import json
from engine.providers import _model_json
from store import Problem, db, dump, label, now, number, save_project, uid

FIELDS = {"title", "description", "prompt", "camera", "voiceover", "duration"}
CHINESE = "零一二三四五六七八九"
SHOT_MARK = re.compile(r"第\s*([\d零一二三四五六七八九十]+)\s*(?:个)?镜(?:头)?")


def chinese_number(s):
    if s.isdigit():
        return int(s)
    if "十" in s:
        left, right = s.split("十", 1)
        return (CHINESE.find(left) if left else 1) * 10 + (
            CHINESE.find(right) if right else 0
        )
    return CHINESE.find(s)


def selected_shots(project, shot_id, instruction):
    shots = project["shots"]
    if shot_id:
        shots = [s for s in shots if s["id"] == shot_id]
    else:
        indices = [chinese_number(x) - 1 for x in SHOT_MARK.findall(instruction)]
        if indices:
            if any(i < 0 or i >= len(shots) for i in indices):
                raise Problem("改稿指令中的镜头编号超出项目范围。")
            shots = [s for i, s in enumerate(shots) if i in indices]
    if not shots:
        raise Problem("请先选择已有的镜头。")
    return shots


def local_changes(shots, instruction):
    changes = []
    duration = re.search(
        r"(?:改为|改成|设为|调整为|缩至|缩短到|缩短至|延长到|延长至|时长(?:为)?|保留)\s*(\d+(?:\.\d+)?)\s*秒",
        instruction,
    )
    if not duration:
        duration = re.search(
            r"(\d+(?:\.\d+)?)\s*秒(?:钟)?(?:每镜|/镜|镜头)", instruction
        )
    speed = re.search(
        r"(?:加快剪辑|加快节奏|节奏加快|剪快一点|慢下来|放慢节奏|节奏放慢)", instruction
    )
    fields = {}
    for alias, field in (
        ("镜头名|标题", "title"),
        ("运镜|机位", "camera"),
        ("旁白|台词", "voiceover"),
        ("画面描述|描述", "description"),
        ("提示词", "prompt"),
    ):
        m = re.search(
            r"(?:"
            + alias
            + r")\s*(?:改为|改成|换成|设为|调整为|为|[：:])\s*[「“\"]?([^。；;\n」”\"]+)",
            instruction,
        )
        if m:
            val = re.split(
                r"[，,]\s*(?:并|再)?(?=(?:运镜|机位|标题|旁白|台词|画面描述|提示词|时长|描述)\s*(?:改|换|设|调整|为|[：:]))",
                m[1],
            )[0]
            fields[field] = val.lstrip("：: ").strip().rstrip("，, ")
    if "camera" not in fields:
        m = re.search(
            r"(?:采用|改用|换为|改成|换成)(缓推|推镜|缓慢推进|固定机位|跟拍|手持|拉远|俯拍)",
            instruction,
        )
        if m:
            fields["camera"] = m[1]
    if re.search(r"(?:移除|取消|清空|删除)(?:全部)?(?:旁白|台词)", instruction):
        fields["voiceover"] = ""
    for shot in shots:
        edits = dict(fields)
        if duration:
            edits["duration"] = number(duration[1], 0.1, 600, "修改后的时长")
        elif speed:
            ratio = 1.25 if any(t in speed[0] for t in ("慢", "放慢")) else 0.8
            edits["duration"] = round(max(0.1, min(600, shot["duration"] * ratio)), 2)
        changes.extend(
            {"shotId": shot["id"], "field": f, "after": v} for f, v in edits.items()
        )
    if not changes:
        raise Problem(
            "本地规则支持调整时长、快慢、运镜和替换文字。可写“时长改为 3 秒，运镜改为缓推”或“旁白改为：我回来了”。自由改写可选择模型。"
        )
    return changes


def scoped_changes(project, selected, instruction):
    marks = list(SHOT_MARK.finditer(instruction))
    if not marks:
        return local_changes(selected, instruction)
    allowed = {s["id"] for s in selected}
    pending = []
    changes = []
    for index, mark in enumerate(marks):
        ordinal = chinese_number(mark[1]) - 1
        if (
            not 0 <= ordinal < len(project["shots"])
            or project["shots"][ordinal]["id"] not in allowed
        ):
            raise Problem("指令里的镜号与选定范围不一致。")
        pending.append(project["shots"][ordinal])
        end = marks[index + 1].start() if index + 1 < len(marks) else len(instruction)
        fragment = instruction[mark.end() : end].strip(" ，,、和与及")
        if not fragment:
            continue
        changes.extend(local_changes(pending, fragment))
        pending = []
    if pending:
        raise Problem("请说明要怎样修改指定镜头。")
    return changes


def proposal(project, body):
    instruction = label(body.get("instruction"), 3000)
    if not instruction:
        raise Problem("请填写改稿要求。")
    if body.get("revision") != project["revision"]:
        raise Problem("项目已有新版本，请刷新后重新提案。", 409)
    selected = selected_shots(project, body.get("shotId"), instruction)
    allowed = {s["id"]: s for s in selected}
    provider = body.get("provider", "local")
    if provider == "model":
        prompt = (
            "你负责对已有影视分镜做局部修改。只返回 JSON 对象，changes 数组每项使用 shotId、field、after。"
            "只使用输入镜头 ID，仅修改符合指令的字段，字段可选 title,description,prompt,camera,voiceover,duration。"
            "时长单位秒，数值0.1至600。每个镜头每个字段一次。保留未要求变动的内容。"
        )
        data = [dict(id=s["id"], **{f: s[f] for f in sorted(FIELDS)}) for s in selected]
        result = _model_json(
            prompt,
            {
                "project": project["title"],
                "brief": project["brief"],
                "instruction": instruction,
                "shots": data,
            },
        )
        changes = result.get("changes")
    elif provider == "local":
        changes = scoped_changes(project, selected, instruction)
    else:
        raise Problem("未知的改稿方式。")
    if not isinstance(changes, list) or len(changes) > len(selected) * len(FIELDS):
        raise Problem("提案格式无效，请重试。", 422)
    diffs = []
    seen = set()
    for item in changes:
        if (
            not isinstance(item, dict)
            or item.get("shotId") not in allowed
            or item.get("field") not in FIELDS
        ):
            raise Problem("提案包含范围外的镜头或字段，请重新生成。", 422)
        field = item["field"]
        shot = allowed[item["shotId"]]
        key = (shot["id"], field)
        if key in seen:
            raise Problem("提案对同一字段给出了多项修改。", 422)
        seen.add(key)
        value = item.get("after")
        if field == "duration":
            value = number(value, 0.1, 600, "修改后的时长")
        elif (
            not isinstance(value, str)
            or len(value) > 12000
            or (field == "title" and not value.strip())
        ):
            raise Problem("提案文本无效，请重新生成。", 422)
        if value != shot[field]:
            diffs.append(
                {
                    "shotId": shot["id"],
                    "title": shot["title"],
                    "field": field,
                    "before": shot[field],
                    "after": value,
                }
            )
    summary = (
        f"为 {len(set(d['shotId'] for d in diffs))} 个镜头拟定了 {len(diffs)} 项修改。"
        if diffs
        else "当前镜头已经符合这次要求。"
    )
    item = dict(
        id=uid(),
        revision=project["revision"],
        summary=summary,
        changes=diffs,
        instruction=instruction,
        created=now(),
    )
    with db() as c:
        c.execute(
            "INSERT INTO proposals VALUES (?,?,?)",
            (item["id"], project["id"], dump(item)),
        )
        c.execute(
            "DELETE FROM proposals WHERE project=? AND rowid NOT IN (SELECT rowid FROM proposals WHERE project=? ORDER BY rowid DESC LIMIT 100)",
            (project["id"], project["id"]),
        )
    return item


def apply_proposal(project, proposal_id, body):
    with db() as c:
        row = c.execute(
            "SELECT data FROM proposals WHERE id=? AND project=?",
            (proposal_id, project["id"]),
        ).fetchone()
    if not row:
        raise Problem("找不到这份改稿提案。", 404)
    item = json.loads(row[0])
    if (
        body.get("revision") != project["revision"]
        or item["revision"] != project["revision"]
    ):
        raise Problem("提案基于旧版镜头，请重新生成提案。", 409)
    indices = body.get("indices")
    if (
        not isinstance(indices, list)
        or not indices
        or any(type(i) is not int or not 0 <= i < len(item["changes"]) for i in indices)
    ):
        raise Problem("请选择有效的修改项。")
    shots = {s["id"]: s for s in project["shots"]}
    for i in dict.fromkeys(indices):
        d = item["changes"][i]
        shots[d["shotId"]][d["field"]] = d["after"]
    return save_project(
        project,
        project["id"],
        body["revision"],
        reason="导演改稿 · " + item["instruction"][:60],
    )


def versions(ident):
    with db() as c:
        rows = c.execute(
            "SELECT revision,updated,title,count,reason FROM versions WHERE project=? ORDER BY revision DESC",
            (ident,),
        )
        return [
            dict(zip(("revision", "updated", "title", "count", "reason"), r))
            for r in rows
        ]


def restore(ident, revision, expected):
    with db() as c:
        row = c.execute(
            "SELECT data FROM versions WHERE project=? AND revision=?",
            (ident, revision),
        ).fetchone()
    if not row:
        raise Problem("该历史版本不可用。", 404)
    return save_project(
        json.loads(row[0]), ident, expected, reason=f"恢复自第 {revision} 版"
    )
