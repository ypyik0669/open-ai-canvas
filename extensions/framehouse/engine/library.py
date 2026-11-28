"""Project-aware skill catalog. Results are serializable production artifacts."""
import math
import re
from bisect import bisect_left, bisect_right
from statistics import median

from .providers import libtv_query, libtv_submit
from .storyboard import clean


CATALOG = [
    ("directing", "六岗导演会审", "导演", "根据当前镜头书写调度、表演、摄影和交接意见。", "MasterLeos/leos-six-department-directing-team-skill-v1"),
    ("motion", "动效提示编译", "提示词", "把片长、画幅与分镜编译成逐帧动效制作简报。", "joeseesun/opus-video-prompts"),
    ("reference", "参考片节奏拆解", "参考分析", "读取素材实测时长和场景切点，给出节奏表。", "JuneYaooo/rea-video"),
    ("cut", "节奏粗剪候选", "后期", "从检测到的切点推导可裁取的片段与入出点。", "zhouxiaoka/autoclip"),
    ("continuity", "连续性审稿", "审片", "逐镜核对时长、素材、口播密度与重复指令。", "MasterLeos/leos-six-department-directing-team-skill-v1"),
    ("libtv", "LibTV 生成清单", "生成", "把分镜编译成可以交给 LibTV Agent 的生成要求。", "libtv-labs/libtv-skills"),
    ("libtv-submit", "提交到 LibTV", "云端作业", "向官方 Agent 提交生成任务，使用绑定账户的额度。", "libtv-labs/libtv-skills"),
    ("libtv-status", "查询 LibTV 作业", "云端作业", "按会话编号读取最新回复和生成物地址。", "libtv-labs/libtv-skills"),
]


def skills():
    return [{"id": sid, "name": name, "category": category, "description": desc,
             "source": "https://github.com/" + repo,
             "requiresConfirmation": sid == "libtv-submit",
             "requiresInstruction": sid in ("libtv-submit", "libtv-status")}
            for sid, name, category, desc, repo in CATALOG]


def number(value):
    try:
        val = float(value)
        return val if math.isfinite(val) and val > 0 else 0
    except (TypeError, ValueError, OverflowError):
        return 0


def _label(shot, i):
    return "镜 %02d「%s」" % (i + 1, clean(shot.get("title"), 90) or "未命名")


def _cuts(asset):
    length = number(asset.get("duration"))
    raw = asset.get("cuts") or asset.get("sceneTimes") or []
    if not isinstance(raw, list):
        return []
    times = (number(t.get("time") if isinstance(t, dict) else t) for t in raw)
    return sorted({round(t, 3) for t in times if 0 < t < length})


def _selected_assets(project):
    rows = project.get("assets") or []
    return [a for a in rows if isinstance(a, dict)]


def _continuity(project, shots):
    issues = []
    seen = {}
    assets = {a.get("id"): a for a in _selected_assets(project) if a.get("id")}
    total = sum(number(s.get("duration")) for s in shots)
    for i, shot in enumerate(shots):
        prefix = _label(shot, i)
        length = number(shot.get("duration"))
        if not length:
            issues.append(prefix + " 缺少正时长，时间线无法给它留出空间。")
        if not clean(shot.get("camera")):
            issues.append(prefix + " 尚未记录景别或机位，建议补上与前镜的机位关系。")
        prompt = clean(shot.get("prompt"), 5000)
        if not prompt:
            issues.append(prefix + " 缺少生成提示词。")
        elif prompt in seen:
            issues.append("%s 与镜 %02d 的提示词相同，复核是否需要复用同一镜头。" % (prefix, seen[prompt]))
        else:
            seen[prompt] = i + 1
        asset_id = shot.get("assetId") or shot.get("asset_id")
        if asset_id:
            if asset_id not in assets:
                issues.append(prefix + " 绑定的素材已无法找到。")
            elif str(assets[asset_id].get("type", "")).startswith("video"):
                source = number(assets[asset_id].get("duration"))
                remaining = max(0, source - number(shot.get("trimStart")))
                if source > 0 and length > remaining + 0.05:
                    issues.append("%s 从入点起可用 %g 秒，镜头比可用素材长 %g 秒，请检查尾帧效果。" % (prefix, round(remaining, 2), round(length-remaining, 2)))
        voice = clean(shot.get("voiceover"), 2000)
        speech_units = len(re.findall(r"[\u4e00-\u9fff]|[a-zA-Z0-9]+", voice))
        if length and speech_units > length * 4.5:
            issues.append(prefix + " 的口播偏密，建议精简或延长该镜头。")
    goal = number(project.get("targetDuration") or project.get("duration"))
    if goal and abs(total - goal) > 0.01:
        issues.append("目标片长 %g 秒，时间线合计 %g 秒，相差 %g 秒。" % (goal, total, round(abs(total-goal), 2)))
    return {"issues": issues, "seconds": round(total, 3)}


def _direct(project, shots, instruction):
    report = _continuity(project, shots)
    first, last = shots[0], shots[-1]
    mid_i = len(shots) // 2
    middle = shots[mid_i]
    rows = [
        ("导演", "从%s进入，以%s收束。优先复核从中段动作到结局的因果衔接。" %
         (_label(first, 0), _label(last, len(shots)-1))),
        ("表演指导", "%s的可见动作：%s。为动作补一个明确的起点和停顿。" %
         (_label(middle, mid_i), clean(middle.get("description"), 140) or "待补动作")),
        ("场面调度", "在%s标出主体进画方向；后续移动镜沿同一屏幕方向，越轴时补正面过渡。" % _label(first, 0)),
        ("摄影指导", "%s从%s进入，尾镜收在%s。核对两端主光方向。" %
         (_label(first, 0), clean(first.get("camera")) or "待补机位", clean(last.get("camera")) or "待补机位")),
        ("提示词编辑", "%s：%s" % (_label(middle, mid_i), clean(middle.get("prompt"), 300) or "需要补充主体、动作、构图和连续性条件。")),
        ("场记", report["issues"][0] if report["issues"] else "%d 镜共 %g 秒。字段及素材引用检查通过，运动轴线需要结合画面判断。" %
         (len(shots), report["seconds"])),
    ]
    return {"title": "六岗会审记录", "text": "\n\n".join(r + "｜" + msg for r, msg in rows),
            "notes": [{"role": r, "output": msg} for r, msg in rows]}


def _motion(project, shots, instruction):
    # Cumulative rounding prevents drift at non-integer frame boundaries.
    fps = 24
    match = re.search(r"\b(24|25|30|50|60)\s*(?:fps|帧)", instruction, flags=re.I)
    if match:
        fps = int(match.group(1))
    cursor = 0.0
    rows = []
    for i, shot in enumerate(shots):
        left = round(cursor * fps)
        cursor += number(shot.get("duration"))
        right = round(cursor * fps)
        if right <= left:
            raise ValueError(_label(shot, i) + " 缺少足够时长，请先调整时间线。")
        rows.append({"shot": i+1, "inFrame": left, "outFrameExclusive": right,
                     "holdFrame": min(right-1, left + round((right-left)*0.67)),
                     "camera": clean(shot.get("camera")),
                     "action": clean(shot.get("description") or shot.get("title"), 800)})
    lines = ["制作一条 %s、每秒 %d 帧的动效短片，共 %d 帧。镜头尾帧采用开区间。" %
             (clean(project.get("ratio")) or "16:9", fps, rows[-1]["outFrameExclusive"])]
    for r in rows:
        lines.append("镜 %02d  [%d, %d)  %s。%s。第 %d 帧前完成主要动作，余下时间供阅读或衔接。" %
                     (r["shot"], r["inFrame"], r["outFrameExclusive"], r["action"], r["camera"], r["holdFrame"]))
    if instruction:
        lines.append("制作要求：" + instruction)
    return {"title": "逐帧动效制作简报", "text": "\n\n".join(lines), "fps": fps, "timeline": rows}


def _reel(project, instruction, cutting):
    assets = [a for a in _selected_assets(project) if str(a.get("type", "")).startswith("video") and number(a.get("duration"))]
    if not assets:
        return {"title": "需要参考视频", "text": "先为项目绑定一段视频素材，再运行此技能。可在素材库检测场景切点。", "segments": []}
    target = 15.0
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:秒|s\b)", instruction, re.I)
    if match:
        target = min(600, max(0.25, number(match.group(1))))
    lines, segments = [], []
    for a in assets:
        duration = number(a.get("duration"))
        scanned = min(duration, number(a.get("analyzedSeconds")) or duration)
        cuts = [t for t in _cuts(a) if t < scanned]
        marks = [0.0] + cuts + [scanned]
        spans = [b - x for x, b in zip(marks, marks[1:])]
        name = clean(a.get("name")) or "素材"
        if not cutting:
            lines.append("%s · %g 秒 · %s × %s" % (name, duration, a.get("width") or "?", a.get("height") or "?"))
            if scanned < duration:
                lines.append("切点检测覆盖片头 %g 秒，余下 %g 秒待分析。" % (scanned, duration-scanned))
            if cuts:
                lines.append("已记录 %d 处切点，段长中位数 %.2f 秒。切点（秒）：%s。" %
                             (len(cuts), median(spans), "、".join("%g" % t for t in cuts[:64])))
                for i, (start, end) in enumerate(zip(marks, marks[1:]), 1):
                    segments.append({"assetId": a.get("id"), "segment": i, "in": start, "out": end})
            elif "analyzedSeconds" in a:
                lines.append("检测范围内未找到超过阈值的硬切。")
            else:
                lines.append("当前无可用切点记录。可在素材库运行检测。")
            continue
        length = min(target, scanned)
        # Prefer a contiguous cut with the most complete scenes. Tie-break by end proximity, then earliest start.
        candidates = sorted({min(m, scanned-length) for m in marks})
        def rank(start):
            end = start + length
            left, right = bisect_left(marks, start), bisect_right(marks, end)
            complete = max(0, right - left - 1)
            nearest_start = marks[max(0, left-1):left+1]
            nearest_end = marks[max(0, right-1):right+1]
            boundary = min(abs(end-x) for x in nearest_end) + min(abs(start-x) for x in nearest_start)
            return (-complete, boundary, start)
        start = min(candidates, key=rank)
        end = min(start + length, scanned)
        segments.append({"assetId": a.get("id"), "name": name, "in": round(start, 3), "out": round(end, 3)})
        reason = "按完整场景数与切点贴合度选择" if cuts else "未取得切点，先从片头选取"
        lines.append("%s：%.2f–%.2f 秒（%s）。" % (name, start, end, reason))
    return {"title": "粗剪入出点" if cutting else "参考片节奏表", "text": "\n".join(lines), "segments": segments}


def _manifest(project, shots, instruction):
    lines = ["项目「%s」｜%s" % (clean(project.get("title")) or "未命名项目", clean(project.get("ratio")) or "16:9")]
    if project.get("brief"):
        lines.append("简报：" + clean(project["brief"], 2000))
    if instruction:
        lines.append("本次制作要求：" + instruction)
    for i, shot in enumerate(shots):
        lines.append("%s，%g 秒。%s" % (_label(shot, i), number(shot.get("duration")),
                                        clean(shot.get("prompt") or shot.get("description"), 1600)))
    return "\n".join(lines)


def run_skill(skill_id, project, instruction=""):
    if not isinstance(project, dict):
        raise ValueError("项目数据格式不正确。")
    instruction = clean(instruction, 8000)
    shots = [s for s in project.get("shots", []) if isinstance(s, dict)]
    if skill_id in ("reference", "cut"):
        return _reel(project, instruction, skill_id == "cut")
    if skill_id == "libtv-status":
        result = libtv_query(instruction)
        summary = "会话已返回 %d 条消息。\n%s" % (result["messageCount"], result["latest"] or "等待 Agent 回复。")
        if result["media"]:
            summary += "\n\n生成物\n" + "\n".join(result["media"])
        return dict(title="LibTV 会话进度", text=summary, **result)
    if skill_id == "libtv-submit":
        if not instruction:
            raise ValueError("请填写这次要提交给 LibTV 的生成要求。")
        submitted = libtv_submit(_manifest(project, shots, instruction))
        return dict(title="已提交到 LibTV", text="会话编号：%s\n%s\n在「查询 LibTV 作业」中输入会话编号即可读取结果。"
                    % (submitted["sessionId"], submitted["projectUrl"]), **submitted)
    if not shots:
        raise ValueError("这个技能需要分镜，请先生成或添加一个镜头。")
    if skill_id == "directing":
        result = _direct(project, shots, instruction)
        if instruction:
            result["text"] = "本轮会审重点：" + instruction + "\n\n" + result["text"]
        return result
    if skill_id == "motion":
        return _motion(project, shots, instruction)
    if skill_id == "continuity":
        report = _continuity(project, shots)
        head = "%d 镜，共 %g 秒，发现 %d 项可检查的问题。" % (len(shots), report["seconds"], len(report["issues"]))
        return dict(title="连续性审稿结果", text="\n".join([head] + report["issues"]), **report)
    if skill_id == "libtv":
        return {"title": "LibTV 生成清单", "text": _manifest(project, shots, instruction)}
    raise ValueError("找不到这个技能。")
