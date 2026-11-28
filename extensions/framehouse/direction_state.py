"""Rebuild the current brief and skill evidence from the user's original words."""

import re

from production_brief import D, NUM, RATIO, duration_for, numeric
from store import Problem

PLAN_SCHEMA = 1

# Every built-in has a public routing vocabulary; custom workflows use their name or their trigger phrases.
TOPICS = {
    "industrial": r"工业|加工厂|工厂|制造业|零切|批次追溯|机械加工",
    "tvc": r"品牌(?:广告|短片|片|剧情)?|广告片?|\bTVC\b",
    "casting": r"选角|定妆|角色设定|人物设定|固定服装|人物一致性",
    "acting": r"微表情|表演|反应镜|情绪变化",
    "reverse-cut": r"拉片|参考片|拆解原片|逐帧分析",
    "mv": r"音乐\s*MV|\bMV\b|music video|节拍|对拍|卡点",
    "animation": r"动画|动漫|游戏|二次元",
    "wuxia": r"武侠|江湖",
    "comedy": r"喜剧|无厘头|搞笑",
    "short-drama": r"女频|分集|短剧|漫剧",
    "social-doc": r"纪实|纪录片?|记录片|访谈|口述史",
    "vertical": r"抖音|竖屏|竖幅|口播|9\s*[:：]\s*16",
    "shot-design": r"镜头设计|逐镜|分镜|摄影|机位|运镜",
    "post": r"剪辑|后期混音|配音|音效|字幕|环境[声音]|现场声|同期声|音轨",
    "film-look": r"电影质感|影视质感|电影感|布光|光影|肤色|色温|调色",
    "product": r"产品静物|静物|产品特写|材质细节|产品质感",
    "world": r"东方空间|空间美术|场景美术|建筑尺度|世界观|场景搭建",
}
TOPIC_CHANGE = re.compile(
    r"(?:方向|题材|类型|风格|片型|体裁).{0,6}(?:改|换|转)|(?:改拍|改做|改走)"
)
GENRES = {"tvc", "social-doc", "mv", "animation", "wuxia", "comedy", "short-drama"}
NEG = re.compile(
    r"请勿|切勿|并非|而非|而不是|绝非|取消|排除|去掉|去除|删掉|删除|关闭|不再|不用|不要|不做|不拍|不走|不想|不需要|不使用|不采用|别用|放弃|避免|禁止|(?:^|[，,])别|(?:^|[，,])不(?:是|要)|\b(?:no|without|exclude|remove|drop)\b",
    re.I,
)
AFFIRM = re.compile(
    r"代替|取代|只要|只用|保留|仍用|继续|恢复|重新启用|启用|加入|加上|增加|需要|改(?:成|用|为|做|拍|回)|换成|换为|而是|采用|\binstead\b|\bkeep\b",
    re.I,
)
HYPOTHETICAL = re.compile(
    r"^(?:如果|假如|假设|假若|倘若|要是|备选|仅供比较|考虑一下|会怎样|可不可以|能不能|是否|先比较|\bwhat if\b|\bif we\b)|会怎样|试想",
    re.I,
)
QUERY = re.compile(
    r"^(?:请|麻烦|能否|帮我|先|再|仅|只|你|现在|一下|\s)*(?:复述|回顾|列出|推荐|比较|告诉我|说明|解释|为什么|有哪|有哪些|是什么|核对一下|确认一下目前)"
)
CHANGE = r"(?:从.{1,70}?)?(?:现在)?(?:最终)?(?:改(?:成|为|叫|用|名为)?|换(?:成|为)|调整为|定(?:为|在)|固定为|名为|命名为|叫作|叫做|设为|是|为|用|[：:])"
VALUE = r"[「『《“‘\x22']?([^」』》”’\x22'，,。；;！？?\n]{1,60})"
FIELDS = re.compile(
    r"(片尾(?:原话|字幕|台词|文案)|结尾(?:原话|字幕|台词|文案)|目标受众|目标观众|受众|观众|主角名(?:字)?|角色名(?:字)?|道具(?:代号|名(?:字)?)|[\u4e00-\u9fffA-Za-z0-9]{1,6}?(?:代号|编号)|场地名(?:称)?|场馆名(?:称)?|项目名(?:称)?|片名|色调|旁白语言|字幕语言|交付格式|发布时间|截止日期|(?:品牌|店铺|产品)名(?:称)?)\s*"
    + "(?:"
    + CHANGE
    + r"|(?=[「『《“‘]))"
    + r"\s*"
    + VALUE
)
ALIASES = {
    "目标观众": "受众",
    "目标受众": "受众",
    "观众": "受众",
    "结尾原话": "片尾原话",
    "场地名称": "场地名",
    "主角名字": "主角名",
    "角色名字": "角色名",
}


def fragments(text):
    """Split assertions from questions without carrying a negation across sentences."""
    for raw in re.findall(r"[^。；;！!?？\n]+[?？]?", str(text)):
        raw = re.sub(r"^@(?:导演|摄影|编剧|场记|剪辑)\s*", "", raw.strip())
        parts = re.split(r"[，,]", raw)
        hypothetical = False
        for part in parts:
            part = part.strip()
            if not part:
                continue
            explicit = bool(
                re.search(
                    r"正式|现(?:行|在)(?:规格|要求)?(?:改|采用)|最终|确定(?:用|改|为)|还是(?:改|用|定)|请(?:改|换)",
                    part,
                )
            )
            if explicit:
                hypothetical = False
            if HYPOTHETICAL.search(part):
                hypothetical = True
            if hypothetical or QUERY.match(part) or part.endswith(("?", "？")):
                continue
            if re.search(
                r"(?:请勿|禁止|不要|不用|不必|先别).{0,5}(?:调用|生成|制作).*(?:工具|音视频|视频|图片)",
                part,
            ):
                continue
            yield part


def _negative(text, pos):
    marks = [(m.start(), True) for m in NEG.finditer(text[:pos])]
    # “不需要” is one negative phrase, not an affirmative “需要”.
    for m in AFFIRM.finditer(text[:pos]):
        if not any(n.start() <= m.start() < n.end() for n in NEG.finditer(text[:pos])):
            marks.append((m.start(), False))
    return bool(marks and max(marks)[1])


def _entry(label, value, line, turn):
    return {"label": label, "value": value, "source": line[:230], "turn": turn}


def _fields(line, turn):
    found = []
    # Preserve arbitrary field names in a direct replacement, e.g. “把联络暗号从「A」改为「B」”.
    named = re.search(
        r"(?:把|将)([\w\u3400-\u9fff]{1,15})从[「『《“‘\x22']?[^，,。；;]{1,55}?(?:改为|改成|换为|换成)[「『《“‘\x22']([^」』》”’\x22'\n]{1,60})",
        line,
    )
    if named and named[1] not in ("片长", "画幅", "镜头数"):
        found.append(_entry(ALIASES.get(named[1], named[1]), named[2], line, turn))
    # For “从 A 改为 B”, only the adopted side supplies the numeric specification.
    final = re.split(r"改为|改成|调整为|换成|换为|定为|改用", line)[-1]
    ratio = RATIO.search(final)
    if (ratio or re.search(r"横屏|竖屏|竖幅|横幅", final)) and not _negative(
        line,
        line.rfind(final)
        + (
            ratio.start() if ratio else re.search(r"横屏|竖屏|竖幅|横幅", final).start()
        ),
    ):
        v = (
            re.sub(r"\s+", "", ratio[0])
            .lower()
            .replace("：", ":")
            .replace("×", ":")
            .replace("x", ":")
            if ratio
            else ("9:16" if re.search("竖屏|竖幅", final) else "16:9")
        )
        found.append(_entry("画幅", v, line, turn))
    if re.search(
        r"片长|总时长|成片时长|(?:^|最终)时长|duration", line, re.I
    ) or re.match(
        r"^(?:(?:请|正式)?(?:改成|改为|缩到|缩至|延长到)|(?:做|制作|拍摄)(?:一个|一条|一部))?\s*"
        + D + r"(?=$|[、\s]|\d+[:：]|横屏|竖屏|的|广告|短片)", line, re.I
    ):
        n, source = duration_for(final)
        if not source.startswith("简报未指定") and not NEG.search(final):
            found.append(_entry("片长", f"{n:g} 秒", line, turn))
    count = re.search(
        r"(" + NUM + r")\s*(?:个分镜|个镜头|镜(?:$|以内)|shots?\b)", final, re.I
    )
    if count and not NEG.search(final):
        found.append(_entry("镜头数", str(int(numeric(count[1]))), line, turn))
    for m in FIELDS.finditer(line):
        if _negative(line, m.start()):
            continue
        k = re.sub(r"^(?:请将|请把|现将|把|将|记住|新的|原有的|本次的)", "", m[1])
        k = ALIASES.get(k, k)
        if k and m[2].strip():
            found.append(_entry(k, m[2].strip(), line, turn))
    return found


def user_turns(messages, instruction=""):
    turns = [
        str(m["text"])
        for m in messages[1:]
        if m.get("role") == "user" and m.get("text")
    ]
    return turns + ([instruction] if instruction else [])


def _pattern(row):
    words = [re.escape(row["name"])]
    if row["id"] in TOPICS:
        words.append(TOPICS[row["id"]])
    words.extend(re.escape(word) for word in row.get("triggers", []) if word)
    return re.compile("|".join(words), re.I)


def _source(line, pos):
    start = max(0, pos - 70)
    return (
        ("…" if start else "")
        + line[start : start + 180]
        + ("…" if start + 180 < len(line) else "")
    )


def build(brief, turns, selection, catalog):
    by_id = {r["id"]: r for r in catalog}
    if selection not in by_id:
        raise Problem("找不到这个工作流。", 404)
    patterns = {r["id"]: _pattern(r) for r in catalog if r["id"] != "auto"}
    fields, skills = {}, {}
    for turn, text in enumerate([brief, *turns]):
        for line in fragments(text):
            for key in list(fields):
                if re.search(
                    r"(?:取消|删除|撤销|作废|清除)(?:此前的|原定的|已定的|对)?"
                    + re.escape(key)
                    + r"(?:的要求|限制|设定)?$",
                    line,
                ) or re.search(re.escape(key) + r"(?:暂不限定|作废|不限|待定)$", line):
                    fields.pop(key)
            for row in _fields(line, turn):
                old = fields.get(row["label"])
                if old and old["value"] == row["value"]:
                    row = old
                elif old:
                    row["previous"] = old["value"]
                fields[row["label"]] = row
                if (
                    row["label"] == "画幅"
                    and row["value"] != "9:16"
                    and re.fullmatch(
                        r"竖屏|竖幅|9\s*[:：]\s*16",
                        skills.get("vertical", {}).get("term", ""),
                    )
                ):
                    skills.pop("vertical", None)
            matches = sorted(
                (m.start(), key, m)
                for key, rx in patterns.items()
                for m in rx.finditer(line)
            )
            if TOPIC_CHANGE.search(line) and any(
                k in GENRES and not _negative(line, i) for i, k, m in matches
            ):
                for k in GENRES:
                    skills.pop(k, None)
            for i, key, m in matches:
                if (
                    key == "vertical"
                    and fields.get("画幅", {}).get("value") not in (None, "9:16")
                    and re.fullmatch(r"竖屏|竖幅|9\s*[:：]\s*16", m[0])
                ):
                    continue
                # A ban on a style of advertising or acting does not cancel the entire discipline.
                if _negative(line, i) and re.search(
                    r"炫技|夸张|模特式|普通宣传|生硬|硬性|生造", line[max(0, i - 6) : i]
                ):
                    continue
                if _negative(line, i) or re.match(
                    r"(?:这一项|这个方向|方向)?(?:取消|去掉|作废|不要了|不做了)",
                    line[m.end() :],
                ):
                    skills.pop(key, None)
                else:
                    skills[key] = {
                        "id": key,
                        "name": by_id[key]["name"],
                        "turn": turn,
                        "source": _source(line, i),
                        "term": m[0],
                    }
    if selection != "auto":
        r = by_id[selection]
        skills = {
            selection: {
                "id": selection,
                "name": r["name"],
                "source": "手动指定",
                "turn": None,
            }
        }
    return {
        "schema": PLAN_SCHEMA,
        "mode": selection,
        "turnCount": len(turns),
        "requirements": list(fields.values()),
        "skills": sorted(
            skills.values(),
            key=lambda r: (
                r["id"] != "industrial",
                r["id"] not in GENRES,
                -int(r["turn"] or 0),
            ),
        ),
    }


def summary(plan):
    current = "；".join(r["label"] + "为" + r["value"] for r in plan["requirements"])
    methods = "、".join(r["name"] for r in plan["skills"])
    return (
        "当前要求："
        + (current or "尚未提取明确规格")
        + "。\n当前工作流："
        + (methods or "尚未匹配到具体技能，可继续补充或手动选择")
        + "。"
    )


def method(plan, catalog):
    by_id = {r["id"]: r for r in catalog}
    return "\n".join(
        r["name"] + "｜" + " → ".join(by_id[r["id"]]["steps"]) for r in plan["skills"]
    )


def recap(instruction, plan):
    """Exact readback for a request solely about saved requirements and assigned skills."""
    text = instruction.strip("。？！? ").lower()
    if re.fullmatch(
        r"(?:你|那|那么|本轮|现在|目前|实际|已经|自动|会|打算|要|准备|选择|选了|选|启用|使用|搭配|用|的|有|了|哪些|什么|哪几个|哪几种|几个|哪|这次|这个项目|哪些个|会用|[\s，,])*(?:技能|skills?|工作流)(?:有哪些|是什么|呢|了吗|了|呀|啊)?",
        text,
        re.I,
    ):
        text = "列出当前技能"
    if not re.match(
        r"^(?:@\S+\s+)?(?:请|先|帮我|麻烦|只|再|简单|直接)*(?:复述|列出|列一下|回顾|总结一下|告诉我)",
        text,
    ):
        return None
    if re.search(
        r"为什么|怎么办|怎么改|建议|是否合理|写|分析|解释|能否|改成|改为|换成|比较|确认项|风险|待确认|待核|缺少|原先|原始|之前的|上一版|历史|区别|过程",
        text,
    ):
        return None
    words = [r for r in plan["requirements"] if r["label"] in text]
    all_fields = bool(
        re.search(
            r"(?:现行|当前|最终|现在|已确认|最新|生效的)(?:的)?(?:要求|规格|约束|决定)",
            text,
        )
    )
    wants_skills = bool(re.search(r"技能|skills?|工作流", text))
    # For a mixed/unrecognized question leave the answer to the model.
    if not all_fields and not wants_skills:
        return None
    residue = re.sub(
        r"^(?:@\S+\s+)?(?:请|先|帮我|麻烦|只|再|简单|直接)*(?:复述|列出|列一下|回顾|总结一下|告诉我)",
        "",
        text,
    )
    for key in [r["label"] for r in words] + [
        "skills",
        "skill",
        "工作流",
        "技能",
        "要求",
        "规格",
        "约束",
        "决定",
        "导演",
        "现在",
        "目前",
        "会用",
        "使用",
        "选择",
        "选了",
        "现行",
        "当前",
        "最新",
        "最终",
        "已确认",
        "生效",
        "以及",
        "和",
        "与",
        "并",
        "列出",
        "有哪些",
        "哪些",
        "的",
    ]:
        residue = residue.replace(key, "")
    if re.search(r"[\w\u3400-\u9fff]", residue):
        return None
    parts = []
    if all_fields or words:
        rows = plan["requirements"] if all_fields else words
        parts.append(
            "、".join(r["label"] + "为" + r["value"] for r in rows) + "。"
            if rows
            else "还没有记录明确规格。"
        )
    if wants_skills:
        parts.append(
            "本轮工作流为" + "、".join(r["name"] for r in plan["skills"]) + "。"
            if plan["skills"]
            else "目前未匹配到具体技能。"
        )
    return "\n".join(parts) or None


def relevant_notes(messages, query):
    """Retrieve previous user-authored clauses from any turn, including long messages."""
    from production_agent import _terms

    q = _terms(query)
    seen = {}
    for turn, text in enumerate(user_turns(messages), 1):
        for line in re.split(r"[。；;！!?？\n]", text):
            for i in range(0, len(line), 220):
                part = line[i : i + 220]
                score = len(q & _terms(part))
                if score:
                    seen[part] = (score, turn)
    ranked = sorted(seen, key=lambda s: (seen[s], s), reverse=True)[:5]
    return [
        {"轮": seen[line][1], "原话": line}
        for line in sorted(ranked, key=lambda s: seen[s][1])
    ]


def production_context(brief, turns, plan):
    """Keep the original and adopted changes within the writer's full brief limit."""
    if not turns:
        return brief
    # Questions and alternatives belong to discussion, not to the production brief.
    notes = [line for text in turns for line in fragments(text)]
    if not notes:
        return brief
    current = "\n".join(r["label"] + "：" + r["value"] for r in plan["requirements"])
    header = "\n\n后续修改要求（按时间顺序）\n"
    end = (
        "\n当前采用的要求\n"
        + current
        + "\n工作流："
        + ("、".join(r["name"] for r in plan["skills"]) or "通用文字创作")
    )
    room = max(0, 120000 - len(brief) - len(header) - len(end))
    return (
        brief + header + "\n".join(notes)[-room:] + end
        if room
        else brief + header + end
    )


def compare_specs(question, plan):
    """Compare measurable alternatives while retaining the approved version."""
    if not HYPOTHETICAL.search(question) or not re.search(
        r"怎样|比较|区别|会如何|差别|差多少", question
    ):
        return None
    if re.search(
        r"台词|故事|人物|品牌|推荐|预算|成本|如何拍|建议|怎么拍|翻译|技能", question
    ):
        return None
    approved = {r["label"]: r["value"] for r in plan["requirements"]}
    rows = []
    candidate, source = duration_for(question)
    if "片长" in approved and not source.startswith("简报未指定"):
        prior = float(approved["片长"].split()[0])
        diff = candidate - prior
        if diff:
            rows.append(
                f"片长从 {prior:g} 秒变为 {candidate:g} 秒，可用时间{'增加' if diff > 0 else '减少'} {abs(diff):g} 秒（{abs(diff / prior):.0%}）。"
            )
    ratio = next(
        (r["value"] for r in _fields(question, 0) if r["label"] == "画幅"), None
    )
    if ratio and "画幅" in approved and approved["画幅"] != ratio:
        rows.append(
            f"画幅从 {approved['画幅']} 变为 {ratio}。"
            + (
                "竖屏要重新安排同框人物和字幕换行。"
                if ratio == "9:16"
                else "需要重新检查主体位置和字幕安全区。"
            )
        )
    if not rows:
        return None
    now = "、".join(approved[k] for k in ("片长", "画幅") if k in approved)
    return "按这个备选方案，" + "".join(rows) + "\n工作单仍采用 " + now + "。"


def acknowledge(previous, plan, instruction):
    """Confirm explicit changes against the same state used by the router."""
    if not re.search(
        r"(?:请|只需|只要|先)(?:只)?确认(?:这项改动|一下|收到)?[。！!\s]*$", instruction
    ) or re.search(r"[?？]|是否|待确认", instruction):
        return None
    before = {r["label"]: r["value"] for r in previous["requirements"]}
    delta = [
        r["label"] + "为" + r["value"]
        for r in plan["requirements"]
        if before.get(r["label"]) != r["value"]
    ]
    old = {r["id"]: r["name"] for r in previous["skills"]}
    new = {r["id"]: r["name"] for r in plan["skills"]}
    added = [v for k, v in new.items() if k not in old]
    removed = [v for k, v in old.items() if k not in new]
    result = []
    if delta:
        result.append("已更新工作单，" + "、".join(delta) + "。")
    if added:
        result.append("已加入" + "、".join(added) + "。")
    if removed:
        result.append("已移除" + "、".join(removed) + "。")
    return "\n".join(result) or None


QUOTED = re.compile(r"[「『《“‘\x22]([^」』》”’\x22\n]{1,110})[」』》”’\x22]")
MEMORY_STOP = (
    "还记得",
    "记不记得",
    "现在",
    "之前",
    "目前",
    "那张",
    "上面",
    "只说",
    "告诉我",
    "请回答",
    "回答",
    "只要",
    "文字",
    "名字",
    "叫什么",
    "的原话",
    "什么",
    "当时",
    "那句",
    "记得",
)


def exact_memory(brief, messages, question, plan):
    """Read a requested literal from its source when the referent is sufficiently specific."""
    from production_agent import _terms

    if not re.search(
        r"只说|只答|只回答|只给|原话|原文|还记得|叫什么|是什么来着|写着什么|贴着什么",
        question,
    ):
        return None
    if re.search(r"为什么|建议|是否合理|以前.{0,4}(?:叫|写)|最初|旧版|原先", question):
        return None
    for row in plan["requirements"]:
        if (
            sum(r["label"] in question for r in plan["requirements"]) == 1
            and row["label"] in question
            and not re.search(r"还有|以及|和|分别|另外|以及|同时", question)
        ):
            return row["value"]
    query = question
    for word in MEMORY_STOP:
        query = query.replace(word, " ")
    terms = _terms(query)
    if not terms:
        return None
    results = {}
    superseded = {}
    for turn, text in enumerate([brief, *user_turns(messages)]):
        for line in fragments(text):
            quotes = QUOTED.findall(line)
            if len(quotes) >= 2 and re.search(
                r"从.{1,110}(?:改为|改成|换成|换为)|(?:改为|改成|换成|换为).{1,110}原",
                line,
            ):
                superseded[quotes[0]] = quotes[-1]
            if not quotes:
                continue
            context = QUOTED.sub("", line)
            score = len(terms & _terms(context))
            if score < 2:
                continue
            match = list(QUOTED.finditer(line))[-1]
            if _negative(line, match.start()):
                continue
            results[quotes[-1]] = max(results.get(quotes[-1], (0, -1)), (score, turn))
    if not results:
        return None
    ranked = sorted(results, key=results.get, reverse=True)
    best = ranked[0]
    if len(ranked) > 1 and results[best] == results[ranked[1]]:
        return None
    visited = set()
    while best in superseded and best not in visited:
        visited.add(best)
        best = superseded[best]
    return best
