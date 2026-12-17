"""营销方案模型链路测试：用假 caller 模拟模型输出，不联网。"""
import json
import unittest

import plan_ai

CHANNELS = ["xiaohongshu", "douyin", "gongzhonghao", "pengyouquan"]


def make_fake(points=None, shares=None):
    rhythm = [
        {"phase": "预热", "days": "第 1–3 天", "focus": "测素材", "actions": ["做两个开头"]},
        {"phase": "集中", "days": "第 4–10 天", "focus": "放大", "actions": ["连续发布"]},
        {"phase": "收口", "days": "第 11–14 天", "focus": "复盘", "actions": ["整理数据"]},
    ]
    matrix = [
        {"phase": row["phase"], "channel": key, "action": "具体动作", "output": "产出物"}
        for row in rhythm
        for key in CHANNELS
    ]
    return {
        "theme": "烟台苹果·节点备选清单",
        "positioning": "用可核对的产地与规格信息完成一次放心采购。",
        "audience": "节前备水果的家庭用户，关注新鲜度与售后。",
        "focus": "先确认库存与价格，再集中表达。",
        "points": points if points is not None else ["单果 200 克以上", "果园现摘现发"],
        "channel_shares": shares if shares is not None else {"xiaohongshu": 20, "douyin": 45, "gongzhonghao": 10, "pengyouquan": 25},
        "channel_reasons": {key: "理由" for key in CHANNELS},
        "rhythm": rhythm,
        "matrix": matrix,
        "topics": ["节点清单", "真实问答"],
        "budget_shares": [
            {"item": "内容制作", "share": 40},
            {"item": "投放", "share": 30},
            {"item": "达人", "share": 20},
            {"item": "机动", "share": 10},
        ],
        "kpis": [{"name": "点击率", "definition": "点击除以曝光", "method": "投放后台"}],
        "risks": ["不承诺效果"],
    }


def caller_of(payload):
    raw = json.dumps(payload, ensure_ascii=False)
    return lambda messages: raw


class PlanAITests(unittest.TestCase):
    def generate(self, payload=None, features="单果 200 克以上，果园现摘现发", **kwargs):
        payload = payload if payload is not None else make_fake()
        return plan_ai.generate(
            "烟台红富士苹果",
            features,
            kwargs.get("platform", "all"),
            kwargs.get("goal", "节点促销"),
            kwargs.get("days", 14),
            kwargs.get("budget", 3000),
            caller=caller_of(payload),
        )

    def test_plan_assembled_from_model(self):
        plan = self.generate()
        self.assertEqual(plan["source"], "ai")
        self.assertEqual(plan["issues"], [])
        self.assertEqual(plan["warnings"], [])
        self.assertEqual(len(plan["matrix"]), len(plan["rhythm"]) * len(plan["channel_rows"]))
        self.assertEqual(sum(row["amount"] for row in plan["budget_rows"]), 3000)
        self.assertEqual(sum(row["share"] for row in plan["channel_rows"]), 100)
        self.assertIn("## 9. 阶段执行矩阵", plan["markdown"])

    def test_number_not_in_material_is_flagged(self):
        plan = self.generate(make_fake(points=["单果 300 克以上"]), features="产地直发")
        self.assertTrue(any("300" in warning for warning in plan["warnings"]))

    def test_claim_without_evidence_is_flagged(self):
        plan = self.generate(make_fake(points=["获得有机认证"]), features="产地直发")
        self.assertTrue(any("有机" in warning for warning in plan["warnings"]))

    def test_high_risk_word_warns(self):
        plan = self.generate(make_fake(points=["100%纯天然", "单果 200 克以上"]))
        self.assertTrue(any("高危词" in warning for warning in plan["warnings"]))

    def test_share_mismatch_is_reported(self):
        plan = self.generate(make_fake(shares={"xiaohongshu": 20, "douyin": 30, "gongzhonghao": 10, "pengyouquan": 25}))
        self.assertTrue(any("100" in issue for issue in plan["issues"]))

    def test_missing_fields_do_not_crash(self):
        plan = plan_ai.generate(
            "烟台红富士苹果", "产地直发", "all", "品牌曝光", 14, 0, caller=caller_of({})
        )
        self.assertTrue(plan["issues"])
        self.assertIn("## 1. 核心策略", plan["markdown"])

    def test_rhythm_count_is_checked(self):
        payload = make_fake()
        payload["rhythm"] = payload["rhythm"][:2]
        plan = self.generate(payload)
        self.assertTrue(any("阶段" in issue for issue in plan["issues"]))

    def test_bad_json_raises_value_error(self):
        with self.assertRaises(ValueError):
            plan_ai.generate("p", "f", "all", "品牌曝光", 14, 0, caller=lambda messages: "这不是 JSON")

    def test_messages_carry_fact_boundary(self):
        messages = plan_ai.build_messages("烟台苹果", "单果 200 克以上", "all", "节点促销", 14, 3000, "农产品", ["礼赠与包装"])
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("不得推测或编造", messages[0]["content"])
        self.assertIn("烟台苹果", messages[1]["content"])
        self.assertIn("礼赠与包装", messages[1]["content"])


if __name__ == "__main__":
    unittest.main()
