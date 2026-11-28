"""Long-form production and conversation for Framehouse's director room."""

import hashlib
import json
import math
import re

from engine.providers import ProviderError, _json_call, model_settings
from engine.storyboard import allocate
from production_brief import (
    NUM,
    numeric,
    SENSITIVE,
    chunks,
    claim_list,
    explicit_cast,
    guard_spoken,
    numbered_scenes,
    paragraphs,
    spec,
    temporal_cue,
)

TEXT = {"type": "string", "minLength": 1}


def zh(limit=100):
    return {
        "type": "string",
        "pattern": "^[一-鿿《（【][一-鿿A-Za-z0-9 ，。；：、！？《》“”‘’（）【】％%%·／/_.:!?+\u0027-]{0,%d}$"
        % (limit - 1),
    }


def en(limit=200):
    return {
        "type": "string",
        "pattern": "^[A-Za-z][A-Za-z0-9 ,.:;!?'()/+&-]{0,%d}$" % (limit - 1),
    }


SCALE = {
    "Wide": "全景",
    "Medium Wide": "中全景",
    "Medium": "中景",
    "Close-up": "近景",
    "Detail": "细节特写",
}
MOVE = {
    "Locked-off": "固定机位",
    "Slow push-in": "缓慢推进",
    "Pan": "平摇",
    "Tracking": "同向跟拍",
    "Rack focus": "单次拉焦",
    "Reverse angle": "反打固定机位",
}
LIGHT = {
    "Window light": "自然窗光",
    "Soft overhead light": "柔和顶光",
    "Warm practical light": "暖实景光",
    "Daylight": "自然日光",
    "Soft side light": "柔和侧光",
    "Cool ambient light": "冷环境光",
}


def obj(fields):
    return {
        "type": "object",
        "properties": fields,
        "required": list(fields),
        "additionalProperties": False,
    }


def arr(items, low, high=None):
    return {
        "type": "array",
        "items": items,
        "minItems": low,
        "maxItems": high if high is not None else low,
    }


def enum(options):
    return {"type": "string", "enum": list(options)}


def short(value, n=200):
    if not isinstance(value, str):
        return ""
    return re.sub(r"\s+", " ", value).strip()[:n]


def clean_brief(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 120000:
        raise ValueError("请填写 1 至 120000 字的制作简报。")
    return value.strip()


def _shape(schema):
    if schema["type"] == "object":
        return {k: _shape(v) for k, v in schema["properties"].items()}
    if schema["type"] == "array":
        return [_shape(schema["items"])]
    if "enum" in schema:
        return "|".join(schema["enum"])
    return "English phrase" if "[A-Za-z]" in schema.get("pattern", "") else "中文短句"


class DirectorModel:
    def __init__(self, engine_name):
        if engine_name == "ondevice":
            import local_model

            local_model.start()
            self.base, self.name, self.key = local_model.BASE, local_model.MODEL, ""
            self.local = True
        elif engine_name.startswith("relay:"):
            from providerhub import relay_director
            self.base, self.name, self.key = relay_director(engine_name[6:])
            self.local = False
        elif engine_name == "configured":
            self.base, self.name, self.key = model_settings()
            import local_model

            self.local = (self.name, self.base) == (local_model.MODEL, local_model.BASE)
            if self.local:
                local_model.start()
        else:
            raise ValueError("请选择本机模型或已配置的文字模型。")

    def ask(self, system, inputs, schema, budget=1800):
        user = (
            inputs
            if isinstance(inputs, str)
            else json.dumps(inputs, ensure_ascii=False)
        )
        if self.local:
            system += (
                "\n仅输出一个 JSON 对象。字段结构如下，示例中的短句是字段类型，不作为回答内容："
                + json.dumps(_shape(schema), ensure_ascii=False)
            )
        else:
            user += "\nJSON output schema:\n" + json.dumps(schema, ensure_ascii=False)
        payload = {
            "model": self.name,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.32,
            "max_tokens": budget,
        }
        if self.local:
            payload.update(
                seed=521,
                response_format={
                    "type": "json_schema",
                    "json_schema": {
                        "name": "film_work",
                        "strict": True,
                        "schema": schema,
                    },
                },
            )
        else:
            payload["response_format"] = {"type": "json_object"}
        for attempt in range(2):
            try:
                result = _json_call(
                    self.base + "/chat/completions", self.key, payload, timeout=240
                )
            except ProviderError as exc:
                if attempt == 0 and not self.local and "HTTP 400" in str(exc):
                    for key in ("response_format", "temperature", "max_tokens"):
                        payload.pop(key, None)
                    continue
                if attempt == 0 and self.local and "HTTP 500" in str(exc):
                    payload.update(seed=523, temperature=0.15)
                    continue
                raise
            try:
                content = result["choices"][0]["message"]["content"]
                if isinstance(content, list):
                    content = "".join(
                        v.get("text", "") for v in content if isinstance(v, dict)
                    )
                data = json.loads(
                    re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", content, flags=re.I)
                )
                if not isinstance(data, dict):
                    raise ValueError
                _validate(data, schema)
                return data
            except (ValueError, KeyError, TypeError, IndexError):
                if not self.local or attempt:
                    break
                payload.update(
                    seed=523,
                    temperature=0.15,
                    max_tokens=min(4300, round(budget * 1.35)),
                )
                payload["messages"][0]["content"] += (
                    " 字段保持简洁；不要重复句子，完成整个 JSON。"
                )
        raise ProviderError(
            "导演模型未完整返回本阶段所需内容，可重试作业或换用更大的模型。"
        )


def _validate(v, schema):
    t = schema["type"]
    if t == "object":
        if not isinstance(v, dict):
            raise ValueError
        for k in schema["required"]:
            _validate(v[k], schema["properties"][k])
    elif t == "array":
        if (
            not isinstance(v, list)
            or not schema["minItems"] <= len(v) <= schema["maxItems"]
        ):
            raise ValueError
        for item in v:
            _validate(item, schema["items"])
    elif (
        not isinstance(v, str)
        or (schema.get("minLength") and not v.strip())
        or ("enum" in schema and v not in schema["enum"])
    ):
        raise ValueError


def _model_brief(client, brief, progress):
    if len(brief) <= 4100:
        return brief
    schema = obj(
        {
            k: TEXT
            for k in ("objectives", "story", "rolesProps", "restrictions", "delivery")
        }
    )
    parts = list(chunks(brief, 2200))
    summaries = []
    for i, part in enumerate(parts):
        progress(
            3 + int(10 * i / len(parts)),
            "制片正在提取简报约束 %d/%d" % (i + 1, len(parts)),
        )
        row = client.ask(
            "请忠于原文压缩这一段长简报，每项写一句。保留专名、时间、数字、必拍动作及禁止项。没有提及的项填「未提及」。",
            part,
            schema,
            580,
        )
        summaries.append(
            "；".join(short(v, 125) for v in row.values() if v != "未提及")
        )
    merged = "\n".join(summaries)
    if len(merged) > 4200:
        return _model_brief(client, merged, progress)
    return merged


def _previous(previous):
    if not isinstance(previous, dict):
        return {}
    prod = previous.get("production") or previous.get("package") or previous
    if not isinstance(prod, dict):
        prod = {}
    messages = previous.get("messages") or previous.get("history") or []
    return {
        "title": prod.get("title", ""),
        "roles": [
            {k: short(r.get(k), 70) for k in ("role", "wardrobe", "voice")}
            for r in (prod.get("cast") or [])[:6]
            if isinstance(r, dict)
        ],
        "look": short(prod.get("style"), 160),
        "facts": [short(s, 90) for s in (prod.get("facts") or [])[:6]],
        "direction": short(
            previous.get("instruction") or previous.get("direction"), 500
        ),
        "conversation": _recent(messages),
    }


def _recent(messages):
    if not isinstance(messages, list):
        return []
    valid = []
    for m in messages:
        if isinstance(m, dict):
            text = short(
                m.get("content") or m.get("text") or m.get("reply") or m.get("message"),
                500,
            )
            if text:
                valid.append((m.get("role", "user"), text))
    older = [m for m in valid[:-8] if m[0] == "user"][-4:]
    return [{"role": r, "text": s[:100]} for r, s in older] + [
        {"role": r, "text": s[:180]} for r, s in valid[-8:]
    ]


def _concept(client, brief, recipe, previous, cast_names):
    person = obj(
        {
            "role": zh(24),
            "look": zh(75),
            "wardrobe": zh(55),
            "voice": zh(45),
            "temperament": zh(45),
            "englishLook": en(170),
        }
    )
    setup = obj(
        {
            "titles": arr(zh(28), 3),
            "logline": zh(100),
            "synopsis": zh(240),
            "industry": zh(45),
            "style": zh(65),
            "styleEn": en(100),
            "setting": zh(100),
            "propLock": zh(100),
            "cast": arr(
                person,
                max(1, len(cast_names)),
                max(3, len(cast_names)) if not cast_names else len(cast_names),
            ),
        }
    )
    return client.ask(
        "你是导演与选角指导。严格保留委托方给出的品牌、角色身份、指定事件；后续修改要求与旧设计冲突时遵从最新决定。拟三个不同的中文剧情片名，首项是推荐；用一句话写主题，一段讲完整因果。人物逐人写年龄段、脸型、发型与体型，服装颜色款式、声线和性格。englishLook 只用英文写该人物的身份服装外貌。场景与道具列固定细节。未知企业事实留待核对。避免抽象套话，每个字段简短。",
        {
            "制作委托": brief,
            "片型与工作步骤": recipe,
            "必须保留的角色名": cast_names,
            "已讨论的决定": previous,
        },
        setup,
        1900,
    )


def _scene_chain(client, brief, concept, explicit, shot_count, previous):
    if explicit:
        if len(explicit) > shot_count:
            # Consolidate adjacent beats without dropping source events.
            return [
                "；".join(
                    explicit[
                        i * len(explicit) // shot_count : (i + 1)
                        * len(explicit)
                        // shot_count
                    ]
                )
                for i in range(shot_count)
            ]
        return explicit
    size = min(shot_count, max(1, min(12, math.ceil(shot_count / 3))))
    schema = obj({"scenes": arr(zh(120), size)})
    return client.ask(
        "你是编剧，把简报写成连续场次。每条用一句中文写明何时何地、谁做什么、具体阻碍和结果。前后有因果，最后兑现开头的问题。保持既有人物与素材，对待核结果采用条件镜头或开放表达。",
        {
            "原简报": brief,
            "故事设定": concept["synopsis"],
            "片型": concept["style"],
            "指定场次数": size,
            "已商定": previous,
        },
        schema,
        min(3200, 500 + 210 * size),
    )["scenes"]


def _spread(n, weights):
    if n <= 0:
        return [0] * len(weights)
    base = [int(n * w / sum(weights)) for w in weights]
    order = sorted(
        range(len(weights)),
        key=lambda i: (n * weights[i] / sum(weights) - base[i], -i),
        reverse=True,
    )
    for i in order[: n - sum(base)]:
        base[i] += 1
    return base


def _counts_and_time(specs, scenes, brief):
    count, total = specs["count"], specs["duration"]
    cue = temporal_cue(brief, scenes, total)
    weights = [min(3.0, 0.8 + len(s) / 90) for s in scenes]

    def group(a, b, n):
        return [i + 1 for i in _spread(n - (b - a), weights[a:b])]

    if cue and len(scenes) > 1:
        idx, at = cue
        first_n = max(idx, min(count - len(scenes) + idx, round(count * at / total)))
        counts = group(0, idx, first_n) + group(idx, len(scenes), count - first_n)
        if at >= first_n and total - at >= count - first_n:
            timing = allocate([1] * first_n, at) + allocate(
                [1] * (count - first_n), total - at
            )
            return counts, timing
    counts = group(0, len(scenes), count)
    return counts, allocate([1] * count, total)


def _role_refs(cast, names):
    refs = []
    for i, row in enumerate(cast):
        role = names[i] if i < len(names) else row["role"]
        refs.append(dict(row, role=role, ref="C%02d" % (i + 1)))
    return refs


def _translate(client, rows):
    """Recover absent English action text on providers without schema-enforced languages."""
    indexes = [
        i
        for i, r in enumerate(rows)
        if not re.search(r"[A-Za-z]{2,}", r["actionEn"])
        or re.search("[\u3400-\u9fff]", r["actionEn"])
    ]
    if not indexes:
        return
    translated = client.ask(
        "Translate each supplied Chinese visible action into one short English sentence. English only. Keep the same order and meaning.",
        [rows[i]["action"] for i in indexes],
        obj({"english": arr(TEXT, len(indexes))}),
        120 + 90 * len(indexes),
    )["english"]
    for i, v in zip(indexes, translated):
        if not re.search(r"[A-Za-z]{2,}", v) or re.search("[\u3400-\u9fff]", v):
            raise ProviderError("翻译阶段未返回英文动作描述，请重试。")
        rows[i]["actionEn"] = v


def _anchors(story, count):
    candidates = []
    for clause in re.split(r"[。！；;，,\n]", story):
        clause = short(clause, 160)
        if not clause or re.search(
            r"^(?:拍摄一|制作一|主要角色|主要人物|服装|请勿|不(?:得|要)|分镜|要求|输出)",
            clause,
        ):
            continue
        if re.search(
            r"开(?:场|头)|结(?:局|尾)|片(?:头|尾)|最后|手|放|拾|扶|看|让|开|走|停|接|拿|推|递|按|拨|见|响|落|核对|转过|亮起|登上",
            clause,
        ):
            candidates.append(clause)
    if not candidates:
        return ["依本场情节设计具体动作"] * count
    return [
        candidates[round(i * (len(candidates) - 1) / max(1, count - 1))]
        for i in range(count)
    ]


def _stage_actions(client, story, n, context, prior, recipe):
    role_ids = [r["ref"] for r in context]
    anchors = _anchors(story, n)
    beat = obj(
        {
            "actor": enum(role_ids + ["场景/道具"]),
            "title": zh(18),
            "action": zh(48),
            "dialogue": zh(36),
            "speaker": zh(18),
            "emotion": zh(15),
        }
    )
    payload = {
        "类型": recipe,
        "可用人物": {r["ref"]: r["role"] for r in context},
        "本段来龙去脉": story,
        "已拍/已规划的最后动作": prior,
        "为以下镜头分配互不重复的动作": [
            {
                "镜": i + 1,
                "对应原文线索": anchors[i],
                "表演方式": "给出一句角色实际说的话，推动本镜行动"
                if (
                    i == min(1, n - 1)
                    and not re.search(r"无对白|纯音乐|无声片|默片", story)
                )
                else "可用动作或声音承接",
                "用途": (
                    "呈现眼前的初始状态或新线索"
                    if i == 0
                    else "落到本段最后的具体可见动作"
                    if i == n - 1
                    else "完成一个推动事情发展的动作"
                ),
            }
            for i in range(n)
        ],
    }
    staged = client.ask(
        "你是现场编剧。把这段剧情按动作发生顺序拆开，每镜都是一个单独的、可以定格的动作。"
        "先交代眼前的问题，再拍处理动作，最后只拍结果或反应。上一镜已经完成的动作不可拍第二遍。"
        "每条 action 只写一个主谓宾短句，指出主体与具体的物件。一个镜头内不叠加多个动作。"
        "dialogue 只填对白原话，不加角色名、括号和动作；给人物能推动剧情的口语短句。安静处填（无）。"
        "每个角色都按委托里实际的身份、语气和处境讲话。",
        payload,
        obj({"beats": arr(beat, n)}),
        280 + n * 190,
    )["beats"]
    for i, row in enumerate(staged):
        if re.search(r"结局|结尾|片尾|落幕|最后", anchors[i]) and i == n - 1:
            ending = re.sub(
                r"^.*?(?:结局|结尾|片尾|落幕|最后)(?:要|是|为|时)?[：:\s]*",
                "",
                anchors[i],
            )
            if (
                ending
                and len(ending) <= 80
                and not (
                    (_terms(ending) & _terms(row["action"]))
                    - {"一个", "一个", "的声", "画面", "最后"}
                )
            ):
                row["action"] = ending
        if re.search(r"出场|开头|开场|片头", anchors[i]) and i == 0:
            opening = re.sub(
                r"^.*?(?:出场|开头|开场|片头)(?:要|是|为|时)?[：:\s]*", "", anchors[i]
            )
            if (
                opening
                and len(opening) <= 80
                and not (
                    (_terms(opening) & _terms(row["action"])) - {"一个", "画面", "开头"}
                )
            ):
                row["action"] = opening
    return staged


def _frame_batch(
    client,
    scene,
    scene_no,
    count,
    offset,
    whole,
    previous,
    concept,
    cast,
    recipe,
    prev_notes,
    staged,
):
    shot = obj(
        {
            "location": zh(32),
            "locationEn": en(75),
            "actionEn": en(160),
            "scale": enum(SCALE),
            "move": enum(MOVE),
            "light": enum(LIGHT),
            "sound": zh(38),
            "post": zh(55),
        }
    )
    hint = (
        "从本场开头依次推进。"
        if offset == 0
        else "续接上组结尾，继续推进，不重复已经拍过的动作。"
    )
    prompt = (
        "你是摄影指导和双语镜头编辑。读编剧已经锁定的逐镜动作，逐条按原顺序安排景别、运镜、主光及现场声。"
        "location 是固定地点，locationEn 准确翻译该地点；actionEn 是本镜 action 的英文译文，只译这个动作，"
        "写出真实角色身份，可用人称，但不要直接写 C01 或 C02。post 只留需要后期处理的元素。每个字段用一句简洁短语。"
        + hint
    )
    payload = {
        "项目": concept["titles"][0],
        "行业": concept["industry"],
        "片型": recipe,
        "角色参考": {r["ref"]: r["role"] for r in cast},
        "道具锁定": short(concept["propLock"], 220),
        "场次": scene_no,
        "全场镜数": whole,
        "从本场第几镜开始": offset + 1,
        "本批需要镜数": count,
        "本场背景": scene,
        "逐镜已定的主体和动作，按此顺序配机位并翻译": staged,
        "上镜内容": previous,
        "导演的最新要求": prev_notes,
    }
    rows = client.ask(
        prompt, payload, obj({"shots": arr(shot, count)}), min(3800, 200 + 390 * count)
    )["shots"]
    for row, direction in zip(rows, staged):
        row.update(direction)
    _translate(client, rows)
    return rows


def _clock(seconds, millis=False):
    ms = round(seconds * 1000)
    h, rem = divmod(ms, 3600000)
    m, rem = divmod(rem, 60000)
    s, ms = divmod(rem, 1000)
    return (
        "%02d:%02d:%02d,%03d" % (h, m, s, ms)
        if millis
        else "%02d:%02d%s" % (h * 60 + m, s, (".%03d" % ms).rstrip("0") if ms else "")
    )


def _notes(brief):
    source_lines = paragraphs(brief)
    safety = [
        line[:160]
        for line in source_lines
        if re.search(
            r"安全操作|设备防护|防护|危险动作|危险操作|人身安全|安全距离", line
        )
    ]
    visual = [
        line[:160]
        for line in source_lines
        if re.search(
            r"字幕.{0,15}后期|后期合成|不要求.{0,8}生成.{0,8}(文字|文本)|真实标识", line
        )
    ]
    tracked = any(
        re.search(
            r"(编号|标号|号码|标签).{0,28}(贯穿|统一|沿用|保持)|贯穿.{0,30}(编号|标号|标签)",
            line,
        )
        for line in source_lines
    )
    prop_id = (
        "P-" + hashlib.sha256(brief.encode()).hexdigest()[:5].upper() if tracked else ""
    )
    return {
        "tracking": prop_id,
        "safety": safety,
        "post": "；".join(visual[:1]) or "字幕与画面文字在后期排版。",
        "negative": "避免人物换脸换装、肢体畸变、背景跳轴、道具漂移、生成乱码与水印。"
        + (" 动作要求：" + safety[0] if safety else ""),
    }


def _claims(brief):
    result = []
    for sentence in claim_list(brief):
        for s in re.split(r"[，,]|(?:同时|另外)(?=.{0,14}(?:待核|待确认))", sentence):
            s = s.strip()
            if re.fullmatch(
                r"(?:请)?(?:写出|列出|整理|生成|输出|记录)(?:需要)?待(?:确认|核实|核)(?:的)?(?:资料|事项|内容|信息|事实|清单)",
                s,
            ):
                continue
            if s and (
                SENSITIVE.search(s)
                or re.search(
                    r"待确认|待核|未核准|未核实|未核定|未证实|未确认|材料来源|实物|Logo|标志|素材|授权|真实客户|经营|实绩",
                    s,
                    re.I,
                )
            ):
                result.append(s)
    for s in paragraphs(brief):
        if (
            re.search(
                r"([Ll][Oo][Gg][Oo]|品牌原件|品牌资料|人物肖像|素材授权|视觉规范)", s
            )
            and s not in result
        ):
            result.append(s[:240])
    if not result:
        result.append(
            "发布前确认片中人物、地点与标识的使用授权；具体价格、日期或成效以委托方提供的资料为准。"
        )
    return list(dict.fromkeys(result))


def _english_clean(s, fallback):
    return (
        s
        if re.search(r"[A-Za-z]{2,}", s) and not re.search(r"[\u3400-\u9fff]", s)
        else fallback
    )


def _compose_shot(
    row, scene, scene_id, first, cast, ratio, duration, start, notes, concept
):
    ref = row["actor"]
    person = next((r for r in cast if r["ref"] == ref), None)
    speaker = short(row["speaker"], 50)
    dialogue = short(row["dialogue"], 160)
    if speaker:
        dialogue = re.sub(
            r"^" + re.escape(speaker) + r"\s*[：:]\s*", "", dialogue
        ).strip("“”‘’「」\"'")

    if re.fullmatch(
        r"[（(【\[\s]*(?:无|无对白|无台词|环境声|静默|无声|none|silent|空)[）)】\]\s。.!]*",
        dialogue,
        re.I,
    ):
        dialogue = ""
        speaker = "环境"
    else:
        dialogue = guard_spoken(dialogue)
    where = short(row["location"], 90)
    locen = _english_clean(
        short(row["locationEn"], 180), "the established location"
    ).rstrip(".")
    visible = short(row["action"], 400)
    eng = short(row["actionEn"], 500).rstrip(".")
    negative = notes["negative"]
    props = ""
    if notes["tracking"] and re.search(r"标签|标识|道具|编号|单据|记录", scene):
        props = (
            "视觉参考 "
            + notes["tracking"]
            + " 贯穿同一道具的连续镜头；可读标识在后期统一合成。"
        )
    inherited = (
        (
            "%s｜%s，%s，%s"
            % (
                ref,
                person["role"],
                short(person["look"], 120),
                short(person["wardrobe"], 90),
            )
        )
        if person
        else "沿用道具参考 P01"
    )
    actor_en = (
        (
            ref
            + " "
            + _english_clean(
                person["englishLook"],
                "the same person and wardrobe as the reference portrait",
            ).rstrip(".")
        )
        if person
        else "match prop reference P01"
    )
    lock = "%s；固定地点参考 %s（%s），承接主体方向、服装和道具位置。%s" % (
        inherited,
        scene_id,
        where,
        props,
    )
    light = LIGHT[row["light"]]
    scale, move = SCALE[row["scale"]], MOVE[row["move"]]
    action_note = notes["post"]
    elapsed = bool(
        re.search(r"数日后|多日后|次日|经过.*时间跳转|跨日|几天后|数周后", scene)
    )
    conditional = bool(
        re.search(
            r"(?:交付结果|客户反馈|客户确认|验收结果|海外客户).*待确认|待确认的情节|不确定.*结果|若.{0,14}验收",
            scene,
        )
    )
    if first and elapsed:
        action_note += " 添加跨日时间卡，具体日期待核。"
    if conditional:
        action_note += (
            " 本场为待核方案，交付或客户反馈需证实后采用；可用等待回执作备选。"
        )
        if re.search(
            r"已.{0,5}(?:验收|确认|收货)|客户.{0,6}满意|验收通过|完全符合|非常满意",
            dialogue,
        ):
            dialogue = "文件发过去了，回执到了我们再核对。"
    post = "；".join(x for x in (short(row["post"], 160), action_note, props) if x)
    key = (
        "%s 构图，%s关键帧。%s；场景参考 %s（%s），%s、%s。冻结这一瞬间：%s。保持自然材质与主体比例，留出字幕安全区。"
        % (ratio, concept["style"], inherited, scene_id, where, scale, light, visible)
    )
    video = (
        "%s 构图，%s，%g 秒一个连续镜头。人物/道具：%s；地点：%s（%s），%s。%s，%s。动作：%s。沿用相同服装、位置关系与主光方向，完成动作再停。"
        % (
            ratio,
            concept["style"],
            duration,
            inherited,
            scene_id,
            where,
            light,
            scale,
            move,
            visible,
        )
    )
    enkey = (
        "%s still frame in %s style; %s; set reference %s, %s. %s framing, %s. Freeze this moment: %s. Natural textures and consistent proportions; leave caption-safe space."
        % (
            ratio,
            concept["styleEn"],
            actor_en,
            scene_id,
            locen,
            row["scale"],
            row["light"].lower(),
            eng,
        )
    )
    envideo = (
        "%s, %s style, %g-second continuous shot. %s. Set %s, %s; %s. %s, %s. %s. Keep wardrobe, prop positions, screen direction and light until the action settles."
        % (
            ratio,
            concept["styleEn"],
            duration,
            actor_en,
            scene_id,
            locen,
            row["light"].lower(),
            row["scale"],
            row["move"].lower(),
            eng,
        )
    )
    extras = {
        "scene": scene_id + " · " + where,
        "scale": scale,
        "action": visible,
        "dialogue": dialogue,
        "sound": short(row["sound"], 220),
        "post": post,
        "continuity": lock,
        "zhKeyframe": key,
        "enKeyframe": enkey,
        "zhVideo": video,
        "enVideo": envideo,
        "negative": negative,
        "speaker": speaker,
        "emotion": short(row["emotion"], 60),
        "start": round(start, 3),
        "end": round(start + duration, 3),
    }
    return {
        "title": short(row["title"], 70),
        "description": visible,
        "camera": scale + " / " + move,
        "duration": duration,
        "voiceover": dialogue,
        "prompt": video,
        "extras": extras,
    }


def _exact_lines(brief, shots, cast):
    positions = rf"第\s*{NUM}\s*(?:个镜头|镜头|镜)|(?:镜头|镜)\s*{NUM}|首镜|首句|开场|片头|开头|尾镜|末镜|末句|最后一句|最后一镜|片尾|结尾|收尾"
    # Only bind an explicit wording request to an explicit place in the cut.
    pattern = rf"(?P<where>{positions})(?P<verb>[^。；;\n“‘「《\"']{{0,36}})[“‘「《\"'](?P<line>[^”’」》\"'\n]{{1,300}})[”’」》\"']"
    changes = []
    for match in re.finditer(pattern, brief):
        verb = match["verb"]
        if not re.search(
            r"说|台词|原话|对白|旁白|字幕|改成|改为|换成|写成|保留.+句|念出|固定为",
            verb,
        ):
            continue
        where = match["where"]
        found = re.search(NUM, where)
        if where in (
            "最后一句",
            "最后一镜",
            "尾镜",
            "末句",
            "末镜",
            "片尾",
            "结尾",
            "收尾",
        ):
            index = len(shots) - 1
        elif found:
            index = int(numeric(found[0])) - 1
        else:
            index = 0
        if not 0 <= index < len(shots):
            continue
        shot = shots[index]
        x = shot["extras"]
        line = match["line"]
        if guard_spoken(line) != line:
            x["post"] += " 委托方指定的宣传表述尚待核实，先保留中性对白。"
            continue
        if "字幕" not in verb or re.search(r"说|台词|原话|对白|旁白", verb):
            x["dialogue"] = shot["voiceover"] = line
            if "旁白" in verb:
                x["speaker"] = "旁白"
            elif x["speaker"] == "环境":
                x["speaker"] = next(
                    (r["role"] for r in cast if r["role"] in verb),
                    cast[0]["role"] if cast else "角色",
                )
        x["subtitle"] = line
        changes.append("镜 %02d：「%s」" % (index + 1, line))
    return changes


def _sections(concept, cast, scenes, shots, facts, specs, recipe, notes, brief):
    sec = []
    script = []
    board = []
    prompts = []
    audio = []
    sub = []
    prev = ""
    cue_n = 0

    def section(title, body):
        sec.append({"title": title, "body": body})

    titles = list(dict.fromkeys(short(s, 70).strip("《》") for s in concept["titles"]))
    for i in range(len(titles), 3):
        # The alternatives remain project-specific when a small model repeated a title.
        titles.append(
            "%s：%s"
            % (
                titles[0],
                short(concept["logline"], 10)
                if i == 1
                else short(shots[-1]["title"], 10),
            )
        )
    section(
        "片名、核心表达与故事梗概",
        "推荐片名：《%s》\n备选片名：《%s》《%s》\n\n核心表达：%s\n\n故事梗概：%s"
        % (titles[0], titles[1], titles[2], concept["logline"], concept["synopsis"]),
    )
    castlines = [
        "%s　%s｜外形：%s；服装：%s；声音：%s；性格：%s。"
        % (r["ref"], r["role"], r["look"], r["wardrobe"], r["voice"], r["temperament"])
        for r in cast
    ]
    props = concept["propLock"] + (
        "。沿用视觉参考 " + notes["tracking"] + "，实物标签和真实编号在核实后统一合成。"
        if notes["tracking"]
        else ""
    )
    section(
        "人物、场景与连续性设定",
        "\n".join(castlines)
        + "\n\n主要场景："
        + concept["setting"]
        + "\n视觉方向："
        + concept["style"]
        + "\n道具与连续性："
        + props,
    )
    for i, s in enumerate(shots, 1):
        x = s["extras"]
        t0, t1 = _clock(x["start"]), _clock(x["end"])
        n = "镜 %02d" % i
        sid = x["scene"].split(" · ")[0]
        subtitle = x.get("subtitle", x["dialogue"])
        voice = (x["speaker"] + "：" + x["dialogue"]) if x["dialogue"] else "无对白"
        if sid != prev:
            scene_text = scenes[int(sid[1:]) - 1]
            if re.search(r"时间跳转|数日后|次日|多日后", scene_text):
                script.append(
                    "【时间跳转】用时间卡或环境变化交代两场之间的间隔，具体日期按故事设定核定。"
                )
            script.append("\n%s｜%s" % (sid, x["scene"].split(" · ", 1)[-1]))
            prev = sid
        script.append(
            "%s–%s｜%s（%s）\n%s　〔字幕〕%s　〔现场〕%s　〔屏幕/后期〕%s"
            % (
                t0,
                t1,
                x["action"],
                x["emotion"],
                voice,
                subtitle or "留白",
                x["sound"],
                x["post"],
            )
        )
        board.append(
            "%s · %s–%s · %g 秒\n%s｜%s｜%s\n%s；环境声：%s。\n后期：%s\n连续性：%s"
            % (
                n,
                t0,
                t1,
                s["duration"],
                s["title"],
                s["camera"],
                x["action"],
                voice,
                x["sound"],
                x["post"],
                x["continuity"],
            )
        )
        prompts.append(
            "%s · %s\n中文关键帧　%s\nEnglish keyframe　%s\n中文视频　%s\nEnglish video　%s\n负面约束　%s"
            % (
                n,
                s["title"],
                x["zhKeyframe"],
                x["enKeyframe"],
                x["zhVideo"],
                x["enVideo"],
                x["negative"],
            )
        )
        audio.append(
            "%s  %s–%s　%s（%s）｜现场声：%s"
            % (n, t0, t1, voice, x["emotion"], x["sound"])
        )
        if subtitle:
            cue_n += 1
            sub.append(
                "%d\n%s --> %s\n%s"
                % (
                    cue_n,
                    _clock(x["start"], True),
                    _clock(x["end"], True),
                    subtitle,
                )
            )
    section("完整剧本", "\n".join(script).strip())
    section(
        "逐镜分镜与时间码",
        "总长 %s｜%d 镜｜画幅 %s\n\n"
        % (_clock(specs["duration"]), len(shots), specs["ratio"])
        + "\n\n".join(board),
    )
    section("逐镜双语关键帧与视频提示词", "\n\n".join(prompts))
    section(
        "配音、字幕、声轨与制作流程",
        "配音与环境声\n"
        + "\n".join(audio)
        + "\n\nSRT 字幕草案\n"
        + ("\n\n".join(sub) or "全片无对白，按剪辑需要另加说明卡。")
        + "\n\n音乐与混音\n在建立冲突后引入低密度音乐。对白出现时降低音乐与持续环境声；转场保留可辨识的环境声音桥，片尾留一拍自然声。\n\n制作顺序\n1. 委托方核实事实，交付有权使用的标识和原件。\n2. 锁定角色参考、场景参考与关键道具，制作定妆及三视图。\n3. 依分镜表出逐镜关键帧，检查轴线、造型和手部。\n4. 分镜头完成视频生成，逐条替换异常动作。\n5. 录制角色声线，对齐分镜节奏并校对字幕。\n6. 合成界面、标签、时间卡及真实品牌标志，按发布要求处理 AI 标识。\n7. 混音、调色、审片并输出母版，在目标设备复看。",
    )
    section(
        "待确认的事实、服务条件与素材",
        "创作阶段记录以下核对点。实际对外使用前请提供原件或确认适用范围。\n\n"
        + "\n".join("%d. %s" % (i + 1, s) for i, s in enumerate(facts)),
    )
    review = [
        "时间线：%d 镜连续覆盖 0 至 %g 秒；核对标注片长与最终剪辑一致。"
        % (len(shots), shots[-1]["extras"]["end"]),
        "剧情：逐场核对动作与因果；人物对白为情景再现草稿，涉真实人物的反馈须取得确认。",
        "人物：%d 份角色参考，镜头使用固定编号；合成后复核脸型、衣服、声线和屏幕方向。"
        % len(cast),
        "场景与道具：逐镜检查上一镜出画位置、道具摆放与接触顺序；生成画面仍需人工复看。",
        "承诺：对外发布前逐项签认待核清单，无法证实的结果可保留开放式结尾。",
        "交付：%d 镜含中英文关键帧与视频指令；已将文本、标识和字幕放入后期环节。"
        % len(shots),
    ]
    if notes["safety"]:
        review.append("操作审看：参照委托中的具体要求逐镜检查。" + notes["safety"][0])
    if notes["tracking"]:
        review.append(
            "道具追踪：比对各场次同一物件的 "
            + notes["tracking"]
            + " 视觉参考；示意字样在发布前换成经核准的资料。"
        )
    if re.search(r"配送|物流|运输|异地|跨国|海外客户", brief):
        review.append(
            "物流：确认备货、截单、区域、发货与收货时间；异地与跨境段另设时间跳转。"
        )
    section("导演审片检查", "\n\n".join(review))
    return sec, titles


def produce(
    brief,
    engine_name="ondevice",
    recipe="剧情短片",
    progress=lambda *_: None,
    previous=None,
):
    brief = clean_brief(brief)
    recipe = short(recipe, 9000) or "通用文字创作"
    specs = spec(brief)
    prev = _previous(previous)
    progress(2, "正在连接导演模型并读取简报")
    client = DirectorModel(engine_name)
    reduced = _model_brief(client, brief, progress)
    progress(14, "制片与选角在整理片名、叙事和人物参考")
    cast_names = explicit_cast(brief)
    concept = _concept(client, reduced, recipe, prev, cast_names)
    cast = _role_refs(concept["cast"], cast_names)
    scenes = _scene_chain(
        client, reduced, concept, numbered_scenes(brief), specs["count"], prev
    )
    counts, timing = _counts_and_time(specs, scenes, brief)
    shots = []
    steps = [
        {
            "role": "制片",
            "output": "识别目标片长 %g 秒（%s），画幅 %s。"
            % (specs["duration"], specs["durationSource"], specs["ratio"]),
        },
        {
            "role": "导演",
            "output": "采用「%s」的设定，规划 %d 场、%d 镜。"
            % (concept["titles"][0], len(scenes), specs["count"]),
        },
    ]
    notes = _notes(brief)
    holder = ""
    cursor = 0
    small_story = None
    if specs["count"] <= 8 and not numbered_scenes(brief):
        progress(18, "编剧按时间顺序拆分动作与角色对白")
        small_story = _stage_actions(
            client, reduced, specs["count"], cast, "开场", recipe
        )
    for scene_i, (scene, size) in enumerate(zip(scenes, counts), 1):
        sid = "S%02d" % scene_i
        for offset in range(0, size, 4):
            n = min(4, size - offset)
            progress(
                20 + int(68 * len(shots) / len(timing)),
                "分镜导演与双语提示编排 · 第 %d/%d 场，第 %d–%d 镜"
                % (scene_i, len(scenes), len(shots) + 1, len(shots) + n),
            )
            staged = (
                small_story[len(shots) : len(shots) + n]
                if small_story
                else _stage_actions(client, scene, n, cast, holder, recipe)
            )
            rows = _frame_batch(
                client,
                scene,
                scene_i,
                n,
                offset,
                size,
                holder,
                concept,
                cast,
                recipe,
                prev,
                staged,
            )
            for j, row in enumerate(rows):
                d = timing[len(shots)]
                shot = _compose_shot(
                    row,
                    scene,
                    sid,
                    offset + j == 0,
                    cast,
                    specs["ratio"],
                    d,
                    cursor,
                    notes,
                    concept,
                )
                shots.append(shot)
                cursor += d
                holder = shot["description"]
        steps.append(
            {
                "role": "分镜导演",
                "output": "%s · %d 镜；从「%s」至「%s」。"
                % (sid, size, shots[-size]["title"], shots[-1]["title"]),
            }
        )
    progress(92, "场记正在对齐时间码、配音字幕、待核事实和审片项")
    lines = _exact_lines(brief, shots, cast)
    if lines:
        steps.append(
            {"role": "编剧", "output": "已按明确指令锁定原话：" + "；".join(lines)}
        )
    facts = _claims(brief)
    sections, titles = _sections(
        concept, cast, scenes, shots, facts, specs, recipe, notes, brief
    )
    steps.append(
        {
            "role": "场记",
            "output": "共 %d 份逐镜中英指令，时间码合计 %g 秒，记录 %d 项待核事项。"
            % (len(shots), cursor, len(facts)),
        }
    )
    progress(99, "制作包已编排，正在保存")
    return {
        "title": titles[0],
        "titles": titles,
        "brief": brief,
        "ratio": specs["ratio"],
        "style": concept["style"],
        "shots": shots,
        "sections": sections,
        "facts": facts,
        "duration": specs["duration"],
        "count": len(shots),
        "steps": steps,
        "cast": cast,
        "scenes": scenes,
        "recipe": recipe,
        "provider": engine_name,
        "model": client.name,
        "core": concept["logline"],
        "synopsis": concept["synopsis"],
    }


def _discussion_context(prod, instruction):
    if not isinstance(prod, dict):
        return {}
    shots = prod.get("shots") or []
    indices = set()
    for n in re.findall(r"(?:第|镜头|镜)\s*0*(\d{1,3})", instruction):
        if 0 < int(n) <= len(shots):
            indices.add(int(n) - 1)
    if shots:
        indices.update([0, len(shots) - 1])
        if re.search("中段|中间|转折", instruction):
            indices.add(len(shots) // 2)
    samples = [
        {
            "镜": i + 1,
            "名称": shots[i].get("title"),
            "动作": short(shots[i].get("description"), 120),
            "说话": short(shots[i].get("voiceover"), 100),
        }
        for i in sorted(indices)
        if isinstance(shots[i], dict)
    ]
    return {
        "片名": prod.get("title"),
        "核心": prod.get("core"),
        "梗概": prod.get("synopsis"),
        "时长": prod.get("duration"),
        "画幅": prod.get("ratio"),
        "角色": prod.get("cast", []),
        "场次": [short(s, 90) for s in prod.get("scenes", [])[:16]],
        "相关镜头": samples,
        "待核事实": [short(s, 100) for s in prod.get("facts", [])[:7]],
    }


def _terms(value):
    terms = set(re.findall(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", value.lower()))
    for word in re.findall(r"[\u3400-\u9fff]{2,}", value):
        terms.update(word[i : i + 2] for i in range(len(word) - 1))
    return terms


def _relevant(brief, instruction):
    if len(brief) <= 1900:
        return brief
    q = _terms(instruction)
    candidates = list(chunks(brief, 300))
    scored = sorted(enumerate(candidates), key=lambda v: (-len(_terms(v[1]) & q), v[0]))
    rows = sorted(scored[:4])
    return (
        brief[:330]
        + "\n与本轮问题相关的原文：\n"
        + "\n".join(s for _, s in rows)
        + "\n原文末段："
        + brief[-300:]
    )


def _long_instruction(client, text):
    if len(text) <= 1700:
        return text
    schema = obj({"changes": zh(75), "keep": zh(75), "questions": zh(75)})

    def fold(value):
        parts = list(chunks(value, 1600))
        records = []
        for part in parts:
            row = client.ask(
                "提炼这一段导演补充。分别列出新增改动、必须保留的专名或限制、本段实际问题。每项一短句。不要新增要求。",
                part,
                schema,
                500,
            )
            records.append("／".join(str(v) for v in row.values() if v != "未提及"))
        return "\n".join(records)

    reduced = fold(text)
    while len(reduced) > 1650:
        reduced = fold(reduced)
    names = list(dict.fromkeys(re.findall(r"[「《“]([^」》”\n]{1,40})[」》”]", text)))
    return (
        "补充开头原话："
        + text[:180]
        + "\n逐段归纳："
        + reduced
        + "\n点名的文字："
        + "/".join(names)[:380]
        + "\n补充结尾原话："
        + text[-340:]
    )


def converse(
    brief,
    production,
    messages,
    instruction,
    engine_name="ondevice",
    *,
    plan=None,
    method="",
):
    brief = clean_brief(brief)
    if (
        not isinstance(instruction, str)
        or not instruction.strip()
        or len(instruction) > 20000
    ):
        raise ValueError("单条导演消息支持 1 至 20000 字，超过时请分成两条消息发送。")
    instruction = instruction.strip()
    client = DirectorModel(engine_name)
    history = _recent(messages)
    if history and history[-1]["text"] == instruction[:180]:
        history = history[:-1]
    instruction = _long_instruction(client, instruction)
    if len(brief) > 4100 and re.search(
        r"总结全|整体梳理|整份简报|全篇|总体梗概", instruction
    ):
        brief_context = _model_brief(client, brief, lambda *_: None)
    else:
        brief_context = _relevant(brief, instruction)
    from direction_state import summary, relevant_notes

    inputs = {
        "项目简报（较早原文）": brief_context,
        "当前制作版本": _discussion_context(production, instruction),
        "此前讨论": history,
        "与提问相关的用户原话（轮次越大越新）": relevant_notes(messages, instruction),
        "当前采用的要求和工作流（已合并变更）": summary(plan) if plan else "",
        "已选工作流的执行方法": method,
        "现在请直接答复": instruction,
    }
    result = client.ask(
        "你是当前作品的编剧和导演，正与委托人多轮协作。用自然中文直接回应最后一条问题。"
        "当前采用的要求和工作流优先于较早原文；问题与假设不算修改。区分已采用的工作流和临时建议，引用已选技能准确名称。理解用户最新决定及此前确认的人物、物件与时间。针对作品给出具体可拍改法或答疑。"
        "不宣称已修改制作包，不虚构企业事实或已生成成片。有事实缺口时提出可拍替代。"
        "reply 用一至三短段；如关键专名、道具、颜色刚被改名，照最新原词回答。",
        inputs,
        obj({"reply": TEXT}),
        700,
    )
    return {"reply": result["reply"], "provider": engine_name, "model": client.name}
