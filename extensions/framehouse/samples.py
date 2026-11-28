"""Original editable example films and source stills."""


def samples():
    art = [
        ("dune", "环门 · 赤沙远景", 1920, 819),
        ("signal", "归航者 · 人物背影", 1921, 819),
        ("relay", "接收器 · 信号特写", 1921, 819),
        ("tide", "黑礁 · 海岸航拍", 1672, 941),
        ("bloom", "红掌 · 香氛静物", 1672, 941),
    ]
    assets = [
        dict(
            id=k,
            name=n,
            type="image",
            url="/art/" + k + ".jpg",
            thumbnail="/art/" + k + ".jpg",
            duration=0,
            width=w,
            height=h,
            source="原创样片",
        )
        for k, n, w, h in art
    ]
    assets.append(
        dict(
            id="ambient",
            name="荒原电波 · 原创环境音",
            type="audio",
            url="/art/ambient.m4a",
            thumbnail="",
            duration=15,
            hasAudio=True,
            width=0,
            height=0,
            source="原创样片",
        )
    )

    def sample(ident, title, brief, style, shots):
        seq = []
        for i, (asset, name, action, camera, line, seconds) in enumerate(shots):
            seq.append(
                dict(
                    id=ident + str(i + 1),
                    title=name,
                    description=action,
                    camera=camera,
                    prompt=f"{style}。{action}。{camera}，保留前后镜的光线方向与质感。",
                    voiceover=line,
                    assetId=asset,
                    duration=seconds,
                    trimStart=0,
                    x=45 + i * 290,
                    y=75 + (i % 2) * 72,
                )
            )
        return dict(
            id=ident,
            title=title,
            brief=brief,
            style=style,
            count=len(seq),
            duration=sum(s["duration"] for s in seq),
            ratio="16:9",
            shots=seq,
            edges=[{"from": a["id"], "to": b["id"]} for a, b in zip(seq, seq[1:])],
            steps=[],
            audioAssetId="ambient" if ident == "red-dune" else "",
            cover="/art/" + seq[0]["assetId"] + ".jpg",
        )

    return assets, [
        sample(
            "red-dune",
            "赤沙回声",
            "一名孤独的航天员穿过赤沙，在日落前捕捉到一段来自故乡的信号。",
            "科幻叙事",
            [
                (
                    "dune",
                    "荒原上的环门",
                    "风扫过红色沙丘，地平线上伫立着一座沉默的环门",
                    "远景 · 缓推",
                    "这里的风，吹了很久。",
                    6,
                ),
                (
                    "signal",
                    "归航者",
                    "宇航员在悬崖边停下，回望远处的环门",
                    "中远景 · 固定",
                    "直到今天，我听见了回声。",
                    5,
                ),
                (
                    "relay",
                    "微弱的信号",
                    "手套旋动旧接收器，一颗微弱的信号灯亮起",
                    "特写 · 缓推",
                    "收到。",
                    4,
                ),
            ],
        ),
        sample(
            "tideline",
            "潮汐之间",
            "以海岸线的形变，记录海水在玄武岩上留存与消失的纹理。",
            "自然纪录",
            [
                (
                    "tide",
                    "海岸呼吸",
                    "浪头沿黑色玄武岩裂缝推进",
                    "俯拍 · 固定",
                    "潮水写下海岸的轮廓。",
                    5,
                ),
                (
                    "tide",
                    "潮退",
                    "白色浪沫退去，露出层层纹理",
                    "俯拍 · 缓推",
                    "而后，再次将它抹去。",
                    4,
                ),
            ],
        ),
        sample(
            "bloom-noir",
            "绯色标本",
            "一支以红掌、琥珀玻璃和暖调侧光构成的独立香氛广告。",
            "产品广告",
            [
                (
                    "bloom",
                    "一抹绯红",
                    "红掌的弧线引出香氛的琥珀色瓶身",
                    "静物 · 固定",
                    "绯色，停在指尖。",
                    4,
                ),
                (
                    "bloom",
                    "余香",
                    "光线在瓶身上缓慢掠过",
                    "特写 · 缓推",
                    "余香，留在空气里。",
                    4,
                ),
            ],
        ),
    ]
