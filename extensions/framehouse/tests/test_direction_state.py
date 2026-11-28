"""Regression tests for the director's effective brief, without model or media jobs."""

import unittest

import direction_state as state
from production_brief import spec
from recipes import BUILTINS


CATALOG = [dict(id=key, name=name, steps=steps) for key, name, _, _, steps in BUILTINS]
CATALOG.append(
    dict(
        id="custom-proof",
        name="借展隐私复核",
        triggers=["匿名展签"],
        steps=["核对隐私授权"],
    )
)


def plan(brief, turns=(), mode="auto"):
    return state.build(brief, list(turns), mode, CATALOG)


def values(current):
    return {r["label"]: r["value"] for r in current["requirements"]}


def skills(current):
    return {r["id"] for r in current["skills"]}


class DirectorStateTests(unittest.TestCase):
    def test_duration_in_combined_conversational_specs(self):
        brief = "做一个60秒9:16竖屏工业品牌广告"
        change = "正式改成38秒、16:9横屏的纪实人物访谈，取消广告和竖屏"
        self.assertEqual(values(plan(brief, [change]))["片长"], "38 秒")
        self.assertNotIn("片长", values(plan("开头改成4秒、最后留白")))

    def test_adopted_specs_outlast_hypothetical_and_reach_writer(self):
        brief = "音乐 MV、动画、品牌广告。片长60秒，竖屏 9:16。"
        turns = [
            "方向改成纪实访谈。取消音乐 MV、动画和广告。片长改为45秒，改用16:9。保留双语字幕。",
            "如果改成30秒竖屏会怎样？请只比较。",
            "最终片长为38秒。",
        ]
        current = plan(brief, turns)
        self.assertEqual(values(current), {"画幅": "16:9", "片长": "38 秒"})
        self.assertEqual(skills(current), {"social-doc", "post"})
        writer = state.production_context(brief, turns, current)
        self.assertNotIn("30秒", writer)
        self.assertEqual(
            (spec(writer)["duration"], spec(writer)["ratio"]), (38, "16:9")
        )

    def test_negative_comparison_and_qualified_ban(self):
        brief = "这是工业品牌短片，希望写实，而不是动画、游戏过场或炫技广告。不要用一条总提示词代替逐镜设计。"
        self.assertEqual(skills(plan(brief)), {"industrial", "tvc", "shot-design"})

    def test_negation_reenable_and_new_trigger(self):
        current = plan("只讨论", ["启用匿名展签和配音。", "取消匿名展签。"])
        self.assertEqual(skills(current), {"post"})
        self.assertEqual(
            skills(plan("取消匿名展签。", ["重新启用匿名展签。"])), {"custom-proof"}
        )
        self.assertEqual(skills(plan("纪录片和配音。", mode="casting")), {"casting"})

    def test_field_updates_and_old_literal_recall(self):
        brief = "展签代号是「灰桐」。"
        user = [
            "片长定为45秒。",
            "校对笔记。" * 125
            + "把展签代号从「灰桐」改为「青栎」。纸夹背面贴着「柳纹六号」。",
        ]
        user += ["请列出当前技能。"] * 20
        current = plan(brief, user)
        self.assertEqual(values(current)["展签代号"], "青栎")
        messages = [{"role": "user", "text": brief}] + [
            {"role": "user", "text": t} for t in user
        ]
        self.assertEqual(
            state.exact_memory(
                brief, messages, "你记得纸夹背面写着什么？只说原话。", current
            ),
            "柳纹六号",
        )
        self.assertIsNone(
            state.exact_memory(brief, messages, "还记得钟楼门匾写着什么？", current)
        )

    def test_question_does_not_disable_skill_or_replace_state(self):
        base = plan("片长45秒，16:9，采用访谈。")
        text = "如果改成30秒竖屏会怎样？"
        self.assertEqual(
            values(plan("片长45秒，16:9，采用访谈。", [text])), values(base)
        )
        self.assertIn("减少 15 秒", state.compare_specs(text, base))
        self.assertEqual(
            state.recap("你现在会用哪些技能？", base), "本轮工作流为纪实人物短片。"
        )
        mixed = plan("横屏，片长45秒。", ["最终片长定为38秒，如果加动画会怎样？"])
        self.assertEqual(values(mixed)["片长"], "38 秒")
        self.assertNotIn("animation", skills(mixed))

    def test_historical_assistant_reply_cannot_assign_workflows(self):
        messages = [
            {"role": "user", "text": "资料室访谈"},
            {"role": "assistant", "text": "也可以考虑动画。"},
            {"role": "user", "text": "保留现场声。"},
        ]
        self.assertEqual(
            skills(plan(messages[0]["text"], state.user_turns(messages))),
            {"social-doc", "post"},
        )


if __name__ == "__main__":
    unittest.main()
