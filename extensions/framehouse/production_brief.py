"""Read editorial specifications and distinguish source claims from public copy."""

import math
import re

NUM = r"(?:\d+(?:\.\d+)?|[零〇一二两三四五六七八九十百]+)"
M = r"(?:minutes?|mins?|分钟|分|m(?![a-z]))"
S = r"(?:seconds?|secs?|秒钟|秒|s(?![a-z]))"
D = rf"{NUM}\s*(?:{M}(?:\s*(?:{NUM}\s*{S}|半))?|{S})"
SEP = r"(?:至|到|~|～|－|—|–|-|\bto\b)"
TIME = re.compile(rf"(?P<a>{D})\s*(?:(?:钟)?\s*{SEP}\s*(?P<b>{D}))?", re.I)
SHORT_RANGE = re.compile(rf"(?<![\d.:：])(?P<a>{NUM})\s*{SEP}\s*(?P<b>{D})", re.I)
RATIO = re.compile(
    r"(?<![\d:：])(2\.(?:35|39)\s*[:：x×]\s*1|16\s*[:：x×]\s*9|9\s*[:：x×]\s*16|4\s*[:：x×]\s*3|1\s*[:：x×]\s*1)(?!\d)",
    re.I,
)
SENSITIVE = re.compile(
    r"认证|证书|专利|年产|产能|吞吐量|吨位|交期|库存|交付率|市场份额|客户名称|客户名单|市场排名|获奖|零缺陷|全球(?:第|领先)|行业(?:第|领先)|销量|成立(?:于|年份)|注册资本|保证|承诺|精度|标准编号|合作(?:客户|伙伴)|牌号|ISO\s*\d|ASTM\s*[A-Z0-9]|CE认证|IATF|\d+(?:\.\d+)?\s*(?:吨|微米|μm|mm|万元|亿美元|家客户|个国家|项专利|%|％)",
    re.I,
)
UNCERTAIN = re.compile(
    r"待核|待确认|未经|未证实|未核准|未核定|未确认|未核实|尚未|不(?:得|能|要|可|应)|禁止|切勿|严禁|除非|若|是否|核实|请核对|占位|根据.+为准|以.+为准|不确定|无依据|别写|不能声称"
)
CLAIM_EN = re.compile(
    r"\b(?:certified|guaranteed|guarantees?|world.?leading|industry.?leading|best.selling|globally ranked|zero defects?|patented|ISO\s?\d|ASTM\s+[A-Z0-9]|achieves? \d|\d+(?:\.\d+)?\s*(?:tons?|percent|%|microns?))\b",
    re.I,
)


def numeric(value):
    try:
        return float(value)
    except ValueError:
        pass
    digits = dict(zip("零〇一二两三四五六七八九", [0, 0, 1, 2, 2, 3, 4, 5, 6, 7, 8, 9]))
    total = last = 0
    for c in value:
        if c in "十百":
            total += (last or 1) * (10 if c == "十" else 100)
            last = 0
        else:
            last = digits.get(c, 0)
    return total + last


def seconds(text):
    minute = re.search(rf"({NUM})\s*{M}", text, re.I)
    sec = re.search(rf"({NUM})\s*{S}", text, re.I)
    return (
        (numeric(minute[1]) * 60 if minute else 0)
        + (numeric(sec[1]) if sec else 0)
        + (30 if "半" in text else 0)
    )


def duration_for(brief):
    candidates = []
    for match in [*TIME.finditer(brief), *SHORT_RANGE.finditer(brief)]:
        a, b = match["a"], match["b"]
        is_range = bool(b)
        if is_range and not re.search(rf"{M}|{S}", a, re.I):
            a += "分" if re.search(M, b, re.I) else "秒"
        length = round((seconds(a) + seconds(b)) / 2) if is_range else round(seconds(a))
        if not 1 <= length <= 3600:
            continue
        prefix = re.split(
            r"[。；;\n]", brief[max(0, match.start() - 40) : match.start()]
        )[-1]
        after = brief[match.end() : match.end() + 32]
        if re.search(
            r"(?:单镜|每镜|每个镜头|每一镜|开头|片尾|最后|结尾|第[一二三四五六七八九十\d]+镜|镜头[一二三四五六七八九十\d]+|镜\d+)[^。；;\n]{0,8}$",
            prefix,
        ):
            continue
        score = 2 if is_range else 0
        if re.search(rf"{NUM}\s*个?镜头[、，,及和\s]*$", prefix) or RATIO.search(
            after[:15]
        ):
            score += 8
        if re.search(r"前的|后的|等了|过去的|倒计时|闭馆前|等待了", prefix):
            score -= 8
        if re.search(
            r"片长|总时长|成片时长|成片长度|时长|running time|duration", prefix, re.I
        ):
            score += 10
        if re.search(r"制作|拍摄|创作|一[段支条部]|film|video", prefix, re.I):
            score += 3
        candidates.append((score, -match.start(), length, match.group()))
    if not candidates:
        return 60, "简报未指定，创作暂定 60 秒"
    _, _, val, label = max(candidates)
    return val, label


def spec(brief):
    original, split, feedback = brief.partition("后续修改要求（按时间顺序）")
    if split:
        result = spec(original)
        for line in (s for s in feedback.splitlines() if s.strip()):
            override = spec(line)
            if override["durationSource"] != "简报未指定，创作暂定 60 秒":
                result.update(
                    duration=override["duration"],
                    durationSource=override["durationSource"],
                )
            if RATIO.search(line) or re.search(
                r"竖屏|横屏|portrait|landscape", line, re.I
            ):
                result["ratio"] = override["ratio"]
            if re.search(r"(?:个镜头|个分镜|镜头数|分镜数|shots?\b)", line, re.I):
                result["count"] = override["count"]
        if (
            result["duration"] < result["count"] * 0.1
            or result["duration"] > result["count"] * 600
        ):
            raise ValueError("修改后的片长与镜头数不匹配，请一并调整。")
        return result
    total, source = duration_for(brief)
    aspect = RATIO.search(brief)
    ratio = (
        re.sub(r"\s+", "", aspect.group())
        .replace("：", ":")
        .replace("×", ":")
        .lower()
        .replace("x", ":")
        if aspect
        else ("9:16" if re.search(r"竖屏|竖幅|portrait", brief, re.I) else "16:9")
    )
    count_match = re.search(
        rf"(?P<a>{NUM})(?:\s*{SEP}\s*(?P<b>{NUM}))?\s*(?:个(?:独立)?镜头|个分镜|镜头总数|个镜头|镜(?:\s*[，。；\n]|$)|shots?\b)",
        brief,
        re.I,
    )
    if not count_match:
        count_match = re.search(
            rf"(?:镜头数|分镜数|shot count)\s*[:：]?\s*(?P<a>{NUM})(?:\s*{SEP}\s*(?P<b>{NUM}))?",
            brief,
            re.I,
        )
    explicit = (
        round(
            (numeric(count_match["a"]) + numeric(count_match["b"] or count_match["a"]))
            / 2
        )
        if count_match
        else 0
    )
    if explicit and not 1 <= explicit <= 120:
        raise ValueError("制作包支持 1 至 120 镜，请调整简报中的镜头数量。")
    cadence = re.search(
        r"(?:每[个一]?镜头?|单镜头?|通常按|每个镜头[^。\n]{0,16}?按)\s*(\d+(?:\.\d+)?)\s*(?:—|–|~|至|到|-)\s*(\d+(?:\.\d+)?)\s*秒",
        brief,
    )
    typical = (
        (float(cadence[1]) + float(cadence[2])) / 2
        if cadence
        else (6.5 if total > 120 else 4.8)
    )
    count = explicit or max(3, min(120, round(total / max(1, typical))))
    count = max(count, math.ceil(total / 600))
    if total < count * 0.1:
        raise ValueError("简报的指定片长不足以容纳镜头数量。")
    return {"duration": total, "ratio": ratio, "count": count, "durationSource": source}


def paragraphs(text):
    return [s.strip(" •\t-") for s in re.split(r"[\n。；;]+", text) if s.strip(" •\t-")]


def claim_list(brief):
    rows = []
    for line in paragraphs(brief):
        if (SENSITIVE.search(line) or UNCERTAIN.search(line)) and line not in rows:
            rows.append(line[:240])
    return rows


DIRECT_CLAIM = re.compile(
    r"保证|承诺|包过|绝不|永不|零缺陷|全球(?:第|领先)|行业(?:第|领先)|(?:已经|已|全面|全部|全线|正式|成功)(?:[\u4e00-\u9fffA-Za-z0-9 -]{0,9})(?:通过|认证|获批|达标|验收|签约)|(?:一定|必定|保证).{0,5}(?:到货|发货|完成)|\d+(?:\.\d+)?\s*(?:吨|万元|亿美元|家客户|个国家|项专利|%|％)|符合(?:ISO|ASTM|IATF)",
    re.I,
)


def guard_spoken(line):
    """An unchecked marketing claim must not become a spoken performance guarantee."""
    if (
        (DIRECT_CLAIM.search(line) or CLAIM_EN.search(line))
        and not UNCERTAIN.search(line)
        and not any(x in line for x in ("？", "?"))
    ):
        return "这项要求，我们一起核对资料再确认。"
    return line


def chunks(brief, limit=1900):
    current = ""
    for line in re.split(r"(?<=[。！？；\n])", brief):
        if current and len(current) + len(line) > limit:
            yield current.strip()
            current = ""
        while len(line) > limit:
            yield line[:limit].strip()
            line = line[limit:]
        current += line
    if current.strip():
        yield current.strip()


def numbered_scenes(text):
    section = re.search(
        r"(?m)^\s*(?:[一二三四五六七八九十\d]+[、.．)）]\s*)?(?:完整)?(?:故事主线|剧情主线|故事节拍|剧情大纲|故事节点|叙事主线|场次安排)[：:\s]*\n",
        text,
    )
    if not section:
        return []
    part = re.split(
        r"\n\s*[一二三四五六七八九十]+[、．]", text[section.end() :], maxsplit=1
    )[0]
    rows = re.findall(
        r"(?ms)^\s*\d{1,2}[、.．)）]\s*(.*?)(?=^\s*\d{1,2}[、.．)）]|\Z)", part
    )
    return [s.strip() for s in rows if s.strip()][:36]


def explicit_cast(brief):
    match = re.search(
        r"(?:主要角色[为是包有括]*|主要人物[为是包有括]+|主角[为是：:]+)([^。\n；;]{2,140})",
        brief,
    )
    if not match:
        return []
    return [
        s.strip(" 、和及，,")
        for s in re.split(r"[、，,]|(?:以及|和|与|及)(?=[^、，,]{1,14}$)", match[1])
        if s.strip()
    ][:6]


def temporal_cue(brief, scenes, total):
    cue = re.search(
        r"(?:尽量)?(?:在)?前\s*(\d+)(?:\s*[—–~～至到-]\s*(\d+))?\s*秒[^。\n]{0,58}?(?:品牌|品牌名|品牌口播|店铺)",
        brief,
    )
    if not cue:
        return None
    lo, hi = int(cue[1]), int(cue[2] or cue[1])
    brands = re.findall(r"\b[A-Z][A-Z0-9]{1,}(?:[ \t]+[A-Z][A-Z0-9]{1,})+\b", brief)
    for i, scene in enumerate(scenes):
        if i and (
            any(brand in scene for brand in brands)
            or re.search(r"刷到|发现.*?品牌|品牌出场", scene)
        ):
            return i, min(total, max(1, round((lo + hi) / 2)))
    return None
