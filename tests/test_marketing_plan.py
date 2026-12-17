"""营销方案生成回归测试。"""
import unittest

import content_gaps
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

    # --- 以下为优化后新增的断言 ---

    def test_verified_facts_rank_before_claims(self):
        plan = marketing_plan.generate(
            "烟台红富士苹果",
            "很好吃，很新鲜，单果 200 克以上，果园现摘现发，坏果包赔",
            platform="xiaohongshu",
            goal="品牌曝光",
            days=14,
        )
        self.assertTrue(plan["points"])
        self.assertTrue(marketing_plan._is_fact(plan["points"][0]), "首条卖点应为可核对事实")
        self.assertIn("很好吃", plan["claims"])

    def test_high_risk_fragment_removed_from_points(self):
        plan = marketing_plan.generate(
            "烟台苹果",
            "单果 200 克以上，100%纯天然，产地直发",
            platform="xiaohongshu",
            goal="新品种草",
            days=14,
        )
        self.assertTrue(plan["blocked"], "应留下被剔除的表述")
        self.assertNotIn("100%纯天然", plan["points"])
        self.assertEqual(plan["blocked"][0]["text"], "100%纯天然")
        self.assertTrue(plan["blocked"][0]["words"])
        self.assertTrue(any("已剔除" in risk for risk in plan["risks"]))

    def test_channel_shares_follow_goal(self):
        promo = marketing_plan.generate("烟台苹果", "单果 200 克以上", platform="all", goal="节点促销")
        repeat = marketing_plan.generate("烟台苹果", "单果 200 克以上", platform="all", goal="复购促活")
        shares = {row["key"]: row["share"] for row in promo["channel_rows"]}
        repeat_shares = {row["key"]: row["share"] for row in repeat["channel_rows"]}
        self.assertEqual(max(shares, key=shares.get), "douyin")
        self.assertEqual(max(repeat_shares, key=repeat_shares.get), "pengyouquan")
        self.assertEqual(sum(shares.values()), 100)
        self.assertEqual(sum(repeat_shares.values()), 100)
        for row in promo["channel_rows"]:
            self.assertTrue(row["reason"])

    def test_gap_list_matches_category(self):
        plan = marketing_plan.generate(
            "烟台红富士苹果",
            "单果 200 克以上，产地直发",
            platform="xiaohongshu",
            goal="品牌曝光",
            days=14,
        )
        self.assertEqual(plan["category"], content_gaps.detect_category("烟台红富士苹果 单果 200 克以上，产地直发"))
        self.assertTrue(plan["gaps"]["items"])
        for item in plan["gaps"]["items"]:
            self.assertIn(item["priority"], ("优先补", "建议补", "锦上添花"))
            self.assertTrue(item["angle"])
        self.assertIn("## 8. 素材缺口清单", plan["markdown"])

    def test_matrix_covers_every_phase_and_channel(self):
        plan = marketing_plan.generate("烟台苹果", "单果 200 克以上", platform="all", goal="品牌曝光", days=30)
        self.assertEqual(len(plan["matrix"]), len(plan["rhythm"]) * len(plan["channel_rows"]))
        for row in plan["matrix"]:
            self.assertTrue(row["action"])
            self.assertTrue(row["output"])
        self.assertIn("## 9. 阶段执行矩阵", plan["markdown"])

    def test_kpi_rows_have_definition_and_method(self):
        for goal in marketing_plan.GOALS:
            plan = marketing_plan.generate("烟台苹果", "单果 200 克以上", platform="all", goal=goal)
            self.assertEqual(len(plan["kpi_rows"]), len(plan["kpis"]))
            for row in plan["kpi_rows"]:
                self.assertNotEqual(row["definition"], "待定义")
                self.assertNotEqual(row["method"], "待确定采集方式")
        self.assertIn("## 10. 指标口径与采集方式", plan["markdown"])

    def test_validate_passes_for_all_combinations(self):
        for goal in marketing_plan.GOALS:
            for days in (7, 14, 30):
                for platform in ("xiaohongshu", "all"):
                    for budget in (0, 5000):
                        plan = marketing_plan.generate(
                            "烟台红富士苹果", "单果 200 克以上，产地直发", platform, goal, days, budget
                        )
                        self.assertEqual(plan["issues"], [], f"{goal}/{days}/{platform}/{budget} 自检失败")

    def test_empty_material_falls_back_without_crash(self):
        plan = marketing_plan.generate("", "", platform="all", goal="不存在目标", days=99, budget=-100)
        self.assertEqual(plan["product"], "好品山东")
        self.assertEqual(plan["goal"], "品牌曝光")
        self.assertEqual(plan["days"], 14)
        self.assertEqual(plan["budget"], 0)
        self.assertEqual(plan["issues"], [])
        self.assertIn("待补充真实卖点", plan["markdown"])


if __name__ == "__main__":
    unittest.main()
