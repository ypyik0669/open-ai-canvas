"""Storyboard sequencing, timing and optional language-model generation."""
import math
import re

from .providers import model_outline, model_shots


# Each profile supplies a distinct shot grammar. Every row is original to Framehouse.
PROFILES = {
    "产品": (
        ("亮相", "让主体轮廓从阴影中出现，保留一处高光引导视线", "85 mm 特写，滑轨横移"),
        ("使用前", "将主体置于真实使用环境，用环境比例交代大小", "35 mm 中景，平视固定机位"),
        ("触点", "手从画面侧面进入，以一个完整动作示范操作，接触点保持清晰", "100 mm 微距，焦点锁定接触面"),
        ("体验", "跟随操作结果移动，让功能变化在同一构图内发生", "50 mm 近景，短距离跟移"),
        ("验证", "还原同一机位下的使用前后状态，让差异一眼可见", "50 mm 平视，锁定曝光"),
        ("定版", "让主体与名称分别占用画面两侧，尾帧留出阅读时间", "65 mm 中近景，缓慢收停"),
    ),
    "纪实": (
        ("抵达", "从街区或工作场所进入，被摄者在远处先出现", "28 mm 广角，低速跟拍"),
        ("相遇", "在人物自然停步的位置观察一个有辨识度的日常动作", "50 mm 中景，肩平固定"),
        ("行动", "拍完整个动作，预留动作起落与环境里的反应", "35 mm 中近景，轻手持"),
        ("细节", "靠近手部或物件的使用痕迹，以质感回应上一镜", "85 mm 特写，浅景深"),
        ("回应", "动作停止后留住人物的视线，给现场声音留下空间", "50 mm 近景，静止"),
        ("离开", "退回现场的全貌，保留人物离开画框后的余韵", "28 mm 远景，固定"),
    ),
    "讲解": (
        ("提问", "把问题里的两个要素并置，先展示观众要解释的现象", "正视全景，锁定画框"),
        ("拆开", "让关键部件依次进入同一空间，沿阅读方向排列", "正交中景，匀速横移"),
        ("机制", "以一个可跟随的运动展示输入如何抵达输出", "局部特写，沿路径跟随"),
        ("例证", "用具体例子替换抽象标记，保留上一镜的空间关系", "中近景，匹配切换"),
        ("对照", "将两种状态并排，让变化量与标记同时出现", "俯视固定，双栏构图"),
        ("结论", "移除次要标记，只留下能够回答开场问题的图示", "正视全景，缓慢拉远"),
    ),
    "叙事": (
        ("建立", "从环境起笔，让主体从画框边缘进入，建立行动轴线", "28 mm 全景，固定长镜"),
        ("动机", "截取视线或手部停顿，让画外目标引出下一步行动", "65 mm 近景，视线侧留白"),
        ("推进", "让主体沿同一方向移动，前景划过时交代距离变化", "35 mm 中景，平行跟拍"),
        ("转折", "停下移动，将焦点从主体转移到改变局势的细节", "85 mm 特写，单次拉焦"),
        ("选择", "跟住主体作出的具体动作，用反应镜接住动作的后果", "50 mm 中近景，短推"),
        ("余韵", "以与开场呼应的构图停留，待动作结束再切黑", "35 mm 远景，缓慢后拉"),
    ),
}
LABELS = {"产品": r"广告|产品|商品|品牌|新品|卖点|catalog|product|commercial",
          "讲解": r"教学|知识|讲解|原理|科普|课程|教程|explainer|tutorial",
          "纪实": r"纪录|纪实|访谈|日常|人文|旅行|documentary|travel"}


def clean(value, limit=400):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def profile_for(brief, style):
    for text in (style, brief):
        for profile, pattern in LABELS.items():
            if re.search(pattern, text, flags=re.I):
                return profile
    return "叙事"


def allocate(weights, total):
    """Largest-remainder apportionment preserves total and minimum shot length."""
    count = len(weights)
    scale = 1 if int(total) == total and total >= count else 1000
    minimum = 1 if scale == 1 else 100  # each shot must be at least 100 ms
    maximum = 600 * scale
    timing = [minimum] * count
    spare = round(total * scale) - minimum * count
    open_slots = list(range(count))
    while open_slots and spare:
        peak = max(weights[i] for i in open_slots)
        scaled = {i: weights[i] / peak for i in open_slots}
        norm = sum(scaled.values())
        shares = {i: spare * scaled[i] / norm for i in open_slots}
        filled = [i for i in open_slots if shares[i] >= maximum - timing[i]]
        if filled:
            for i in filled:
                spare -= maximum - timing[i]
                timing[i] = maximum
            open_slots = [i for i in open_slots if timing[i] < maximum]
            continue
        floors = {i: math.floor(v) for i, v in shares.items()}
        for i in open_slots:
            timing[i] += floors[i]
        remainder = spare - sum(floors.values())
        order = sorted(open_slots, key=lambda i: (shares[i] - floors[i], -i), reverse=True)
        for i in order[:remainder]:
            timing[i] += 1
        break
    return [v / scale if scale > 1 else v for v in timing]


def _beats(brief):
    clauses = re.split(r"[。！？.!?\n；;]+|，(?:然后|接着|最后|随后)|\s*(?:→|->)\s*", brief)
    if len([v for v in clauses if v.strip()]) < 2:
        clauses = re.split(r"[,，]", brief)
    result = []
    for v in clauses:
        line = re.sub(r"^(?:请(?:帮我)?|帮我|我想要?|制作(?:一条|一支)?|拍摄(?:一条|一支)?|make a video about)\s*", "", v.strip(), flags=re.I)
        if line and not re.fullmatch(r"\d+\s*(?:秒|s|秒钟|个镜头)", line, flags=re.I):
            result.append(clean(line, 400))
    return result or [clean(brief)]


def _local(brief, count, style, profile):
    beats = _beats(brief)
    grammar = PROFILES[profile]
    shots = []
    for i in range(count):
        fraction = i / max(1, count - 1)
        role, action, camera = grammar[round(fraction * (len(grammar) - 1))]
        beat = beats[min(len(beats) - 1, int(i * len(beats) / count))]
        shot_label = beat.rstrip("，,:：")[:16]
        shots.append({"title": "%s · %s" % (role, shot_label),
                      "description": "%s。%s。" % (beat.rstrip("。"), action),
                      "camera": camera, "voiceover": "",
                      "prompt": "%s。拍摄内容：%s。%s。采用%s。保持相邻镜头主体外观、光向与运动方向连续。" %
                                (style or profile, beat, action, camera),
                      "duration": 1.30 if i in (0, count - 1) else (0.90 if i % 3 == 0 else 1.0)})
    return shots


def _checked_shots(rows, duration):
    shots, weights = [], []
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError("第 %d 镜的数据格式错误。" % i)
        shot = {}
        for key in ("title", "description", "camera", "prompt", "voiceover"):
            val = row.get(key, "" if key == "voiceover" else None)
            if not isinstance(val, str) or (key != "voiceover" and not val.strip()):
                raise ValueError("第 %d 镜缺少有效字段 %s。" % (i, key))
            shot[key] = val.strip()[:5000]
        try:
            weight = float(row["duration"])
            if not math.isfinite(weight) or weight <= 0:
                raise ValueError()
        except (TypeError, KeyError, ValueError):
            raise ValueError("第 %d 镜的时长必须为正数。" % i) from None
        weights.append(weight)
        shots.append(shot)
    # Preserve a model's exact timing when already valid; otherwise reconcile the cut.
    if math.isclose(sum(weights), duration, abs_tol=0.00001) and all(0.1 <= w <= 600 and round(w, 3) == w for w in weights):
        timing = [int(w) if w.is_integer() else w for w in weights]
    else:
        timing = allocate(weights, duration)
    for shot, length in zip(shots, timing):
        shot["duration"] = length
    return shots


def plan(brief, count, duration, style, provider="local"):
    if not isinstance(brief, str) or not brief.strip() or len(brief) > 24000:
        raise ValueError("创作简报需要 1 至 24000 个字符。")
    try:
        if isinstance(count, bool) or int(count) != float(count):
            raise ValueError()
        count, duration = int(count), float(duration)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("请提供有效的镜头数和总片长。") from None
    if not 1 <= count <= 64 or not math.isfinite(duration) or not 1 <= duration <= 3600:
        raise ValueError("镜头数支持 1 至 64，总片长支持 1 至 3600 秒。")
    if duration < count * 0.1 or duration > count * 600:
        raise ValueError("每镜支持 0.1 至 600 秒；请调整镜头数量或总片长。")
    brief, style = brief.strip(), clean(style, 256)
    profile = profile_for(brief, style)
    outline = None
    if provider == "local":
        rows = _local(brief, count, style, profile)
    elif provider in {"model", "openai", "openai-compatible"}:
        rows = model_shots(brief, count, duration, style)
        provider = "model"
    elif provider == "crew":
        outline = model_outline(brief, count, duration, style)
        rows = model_shots(brief, count, duration, style, outline)
    else:
        raise ValueError("未知的编排服务。请选择 local、model 或 crew。")
    shots = _checked_shots(rows, duration)
    steps = [
        {"role": "导演", "output": "按%s结构把简报拆为 %d 镜，首镜「%s」，尾镜「%s」。" %
         (profile, count, shots[0]["title"], shots[-1]["title"])},
        {"role": "摄影", "output": "首镜采用%s；摄影指令已附在每个镜头上。" % shots[0]["camera"]},
        {"role": "提示词编排", "output": "生成 %d 条带动作、构图和机位的逐镜指令。" % count},
        {"role": "场记", "output": "复核镜头数、必填字段与时长；时间线合计 %g 秒。" % sum(s["duration"] for s in shots)},
    ]
    result = {"shots": shots, "steps": steps, "provider": provider}
    if outline:
        steps.insert(0, {"role": "制片策划", "output": outline["treatment"]})
        steps.insert(1, {"role": "连续性规划", "output": outline["continuity"]})
        result["outline"] = outline
    return result
