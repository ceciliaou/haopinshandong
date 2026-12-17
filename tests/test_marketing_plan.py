"""营销方案生成回归测试。"""
import unittest

import marketing_plan


class MarketingPlanTests(unittest.TestCase):
    def test_plan_structure_and_budget(self):
        plan = marketing_plan.generate(
            "烟台红富士苹果",
            "脆甜多汁，产地直发，果园现摘现发，坏果包赔",
            platform="xiaohongshu",
            goal="新品种草",
            days=14,
            budget=3000,
        )
        self.assertEqual(plan["goal"], "新品种草")
        self.assertEqual(plan["days"], 14)
        self.assertEqual(len(plan["channel_rows"]), 1)
        self.assertEqual(sum(row["share"] for row in plan["channel_rows"]), 100)
        self.assertEqual(sum(row["share"] for row in plan["budget_rows"]), 100)
        self.assertEqual(sum(row["amount"] for row in plan["budget_rows"]), 3000)
        self.assertIn("## 1. 核心策略", plan["markdown"])

    def test_all_channels_and_points_use_supplied_facts(self):
        features = "脆甜多汁，产地直发，果园现摘现发，坏果包赔"
        plan = marketing_plan.generate("烟台红富士苹果", features, platform="all", days=30, budget=0)
        self.assertEqual(len(plan["channel_rows"]), 4)
        self.assertEqual(sum(row["share"] for row in plan["channel_rows"]), 100)
        self.assertEqual(len(plan["rhythm"]), 3)
        for point in plan["points"]:
            self.assertIn(point, features)
        self.assertTrue(all(row["amount"] == 0 for row in plan["budget_rows"]))

    def test_high_risk_material_adds_risk_warning(self):
        plan = marketing_plan.generate(
            "烟台苹果",
            "国家级认证的最佳苹果，100%纯天然，根治便秘",
            platform="xiaohongshu",
            goal="节点促销",
            days=7,
            budget=1000,
        )
        self.assertGreater(plan["audit"]["counts"]["high"], 0)
        self.assertTrue(any("高风险词" in risk for risk in plan["risks"]))


if __name__ == "__main__":
    unittest.main()
