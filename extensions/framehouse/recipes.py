"""Original director workflows. Their direction is provided to the planning agent."""

import json
import re
from store import Problem, db, dump, label, uid

GROUPS = [
    "专业影视",
    "商业广告",
    "短剧漫剧",
    "动漫游戏",
    "音乐 MV",
    "自媒体创作",
    "通用技能",
]
# Each step specifies an operation and what the creator must receive.
BUILTINS = [
    (
        "auto",
        "自动搭配技能",
        "通用技能",
        "从简报里识别题材、人物、镜头和声音要求，组合相应的工作方法。",
        [
            "读取用途、受众、时长与画幅",
            "匹配所需工作方法",
            "把事实与待确认项分开",
            "根据所选交付整理文字成果",
        ],
    ),
    (
        "industrial",
        "工业品牌剧情片",
        "商业广告",
        "从一张订单或一次现场异常切入，把材料、履约与事实核验写成戏。",
        [
            "登记已给事实与待证实项，限制可公开的客户、检测与服务表述",
            "安排车间冲突、受阻、解决、验收与有时间跳转的结果",
            "建立人物、来料、批次、单据和包装的连续性表",
            "按主要动作拆镜，在后期叠加真实业务文字",
            "复核时长、工序、交付条件及发布素材",
        ],
    ),
    (
        "tvc",
        "剧情 TVC 广告片",
        "商业广告",
        "通过角色的一次选择呈现品牌价值，生成可剪辑的剧情广告。",
        [
            "提取受众、购买障碍与证据",
            "设计有代价的选择和故事转折",
            "把产品价值落到动作与道具",
            "确定品牌首次出场、声画结尾与单一行动引导",
        ],
    ),
    (
        "shot-design",
        "电影镜头设计师",
        "专业影视",
        "为每次视角变化找到动机，输出景别、轴线和逐镜双语提示。",
        [
            "标记人物视线与场景轴线",
            "为每场选择主镜头和反应镜头",
            "给出机位、焦段意图、主体运动及切点",
            "逐镜核对空间方向与前后景",
        ],
    ),
    (
        "film-look",
        "电影质感画面",
        "专业影视",
        "为同一部片建立可复用的光线、材质、肤色和构图参考。",
        [
            "提炼参考图的光向、反差及色温",
            "建立人物材质、空间色彩与道具尺度",
            "按景别生成不同关键帧与视频提示",
            "复核高光、肤色和跨镜色彩连续性",
        ],
    ),
    (
        "casting",
        "角色选角与定妆",
        "专业影视",
        "把角色外形、声音、服装与表演习惯固定为可跨镜复用的设定。",
        [
            "根据人物的职业与行动确定普通外形",
            "给每个角色固定脸型、发型、身材、服装和声音",
            "输出正侧面定妆参考要求及角色引用",
            "核对每镜出场、服装换场和声音归属",
        ],
    ),
    (
        "acting",
        "微表情与反应镜",
        "专业影视",
        "用停顿、呼吸和视线写出情绪转折，给表演和剪辑留空间。",
        [
            "为角色逐场填写动机与克制点",
            "用眼神、手部或呼吸替代抽象情绪形容词",
            "每镜保留一个可见主动作",
            "按反应时间安排留白和切点",
        ],
    ),
    (
        "reverse-cut",
        "参考片拆解与再创作",
        "通用技能",
        "提取参考片节奏和镜头功能，用自己的题材重新设计。",
        [
            "有参考视频时核对检测切点和段长，无视频时列出待提供素材",
            "提取开场钩子、信息揭示、情绪曲线与声音转场",
            "围绕新人物和新场景设计原创可拍动作",
            "对照节奏记录与新脚本，避免复制原作者画面及台词",
        ],
    ),
    (
        "short-drama",
        "女性向叙事短剧",
        "短剧漫剧",
        "以人物目标和关系推动连续剧情，为每个反转保留动机。",
        [
            "建立女主角自己的目标及两方关系",
            "把关键选择拆为场次和伏笔",
            "用视线与反应交代信息差",
            "输出可衔接的分集或短片结尾",
        ],
    ),
    (
        "wuxia",
        "古典武侠导演",
        "专业影视",
        "用景别、空间和节奏表现武侠氛围，固定人物、服制与场景。",
        [
            "选定时代氛围、人物关系和空间格局",
            "设计人物出入场、转身与留白",
            "为室内外镜头固定服色与光向",
            "输出美术清单、分镜、声场与后期衔接",
        ],
    ),
    (
        "comedy",
        "喜剧节奏编排",
        "短剧漫剧",
        "用铺垫、误会和揭晓设计可拍摄的喜剧节奏。",
        [
            "明确每个角色知道的信息与目标",
            "先布置正常预期再设置视觉反差",
            "为包袱保留静止反应镜",
            "核对揭晓顺序与对白停顿",
        ],
    ),
    (
        "animation",
        "动画与游戏短片",
        "动漫游戏",
        "将角色设定和动作拆解为一致的动画分镜。",
        [
            "固定角色比例、轮廓、颜色和环境材质",
            "拆解准备动作、主动作、收势",
            "安排关键姿势、运动方向与空间接点",
            "输出逐镜参考和音效节点",
        ],
    ),
    (
        "mv",
        "音乐 MV 导演",
        "音乐 MV",
        "把段落和情绪写进画面。拿到音轨后可再锁定拍点。",
        [
            "识别已有音轨或标注 BPM 待定",
            "给主歌、过渡和高潮建立视觉母题",
            "按段落设计表演和节奏性切换",
            "给出对拍、环境音和收尾标记",
        ],
    ),
    (
        "product",
        "产品静物与质感",
        "商业广告",
        "用细节镜头呈现产品的使用情境、结构和材质。",
        [
            "区分已确认产品参数与待核卖点",
            "设定材质、比例、背景和拍摄光位",
            "以使用动作连接细节与全貌",
            "保留包装、品牌标记和法务文字的后期位置",
        ],
    ),
    (
        "vertical",
        "竖屏口播与店铺引导",
        "自媒体创作",
        "从真实受众问题进入，安排适合手机的画面与字幕。",
        [
            "提炼受众要解决的问题",
            "前五秒给可见动作或矛盾",
            "分配口播、反应与演示镜头",
            "检查字幕安全区、证据与店铺引导",
        ],
    ),
    (
        "social-doc",
        "纪实人物短片",
        "自媒体创作",
        "以现场声音、纪实细节与人物选择讲清经历。",
        [
            "区分原话、整理对白与待核事实",
            "设计环境、手部与反应镜的观察顺序",
            "避免无依据的证言、成绩和因果承诺",
            "编排留白、同期声、时间跳转",
        ],
    ),
    (
        "world",
        "东方空间与美术",
        "动漫游戏",
        "围绕建筑尺度、人物比例和自然光建立一致空间。",
        [
            "画出人物与建筑的相对尺度",
            "选定结构、天气和材质词典",
            "安排环境交代、人物视角与空间反打",
            "复核消失点、动线和光线变化",
        ],
    ),
    (
        "post",
        "混剪与声音设计",
        "通用技能",
        "把配音、音乐、现场声和字幕组织成可交给剪辑师的轨道。",
        [
            "提取镜头入出点与对白时长",
            "拆分对白、环境声、音效和音乐声部",
            "生成字幕安全区和时码表",
            "核对结尾响度过渡与缺失素材",
        ],
    ),
]


def initialize():
    with db() as c:
        c.executescript("""
            CREATE TABLE IF NOT EXISTS recipe_custom (id TEXT PRIMARY KEY, data TEXT);
            CREATE TABLE IF NOT EXISTS recipe_stars (id TEXT PRIMARY KEY);
        """)


def catalog():
    entries = [
        dict(id=i, name=n, category=g, description=d, steps=s, isCustom=False)
        for i, n, g, d, s in BUILTINS
    ]
    with db() as c:
        entries.extend(
            json.loads(r[0])
            for r in c.execute("SELECT data FROM recipe_custom ORDER BY rowid DESC")
        )
        stars = {row[0] for row in c.execute("SELECT id FROM recipe_stars")}
    return [dict(row, isFavorite=row["id"] in stars) for row in entries]


def get(ident):
    match = next((r for r in catalog() if r["id"] == ident), None)
    if not match:
        raise Problem("找不到这个工作流。", 404)
    return match


def direction(ident):
    recipe = get(ident)
    return recipe["name"] + "｜" + " → ".join(recipe["steps"])


def create(payload):
    steps = payload.get("steps")
    if isinstance(steps, str):
        steps = steps.splitlines()
    if not isinstance(steps, list):
        raise Problem("请每行填写一个工作步骤。")
    steps = [label(x, 600) for x in steps if isinstance(x, str) and x.strip()]
    name = label(payload.get("name"), 70)
    if not name or not 1 <= len(steps) <= 16:
        raise Problem("请填写工作流名称及 1–16 个步骤。")
    group = payload.get("category", "通用技能")
    if group not in GROUPS:
        raise Problem("分类无效。")
    triggers = payload.get("triggers", "")
    if isinstance(triggers, str):
        triggers = re.split(r"[,，、;；\n]", triggers)
    if not isinstance(triggers, list) or any(not isinstance(t, str) for t in triggers):
        raise Problem("请用逗号分隔触发词。")
    triggers = list(dict.fromkeys(t.strip() for t in triggers if t.strip()))
    if len(triggers) > 12 or any(not 2 <= len(t) <= 40 for t in triggers):
        raise Problem("可填写最多 12 个触发词，每个 2–40 字。")
    row = dict(
        id=uid(),
        name=name,
        category=group,
        description=label(payload.get("description"), 220),
        steps=steps,
        isCustom=True,
        triggers=triggers,
    )
    with db() as c:
        c.execute("INSERT INTO recipe_custom VALUES (?,?)", (row["id"], dump(row)))
    return dict(row, isFavorite=False)


def favorite(ident, value):
    get(ident)
    with db() as c:
        if value:
            c.execute("INSERT OR IGNORE INTO recipe_stars VALUES (?)", (ident,))
        else:
            c.execute("DELETE FROM recipe_stars WHERE id=?", (ident,))
    return get(ident)


def match(ident, brief):
    from direction_state import build

    rows = catalog()
    plan = build(brief, [], ident, rows)
    by_id = {row["id"]: row for row in rows}
    return [by_id[item["id"]] for item in plan["skills"]]
