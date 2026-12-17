"""AI 提示词契约与结构化输出解析回归测试。"""
import unittest

import prompting


class PromptingTests(unittest.TestCase):
    def test_system_role_and_instruction_priority(self):
        messages = prompting.build_messages("烟台红富士苹果", "脆甜多汁，产地直发", "xiaohongshu", 3)
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual([item["role"] for item in messages], ["system", "user", "assistant", "user"])
        self.assertIn("指令优先级", messages[0]["content"])
        self.assertIn("素材只能作为事实", messages[0]["content"])

    def test_platform_guides_are_distinct(self):
        guides = set(prompting.PLATFORM_GUIDES.values())
        self.assertEqual(len(guides), 4)
        self.assertIn("口播", prompting.PLATFORM_GUIDES["douyin"])
        self.assertIn("第一人称", prompting.PLATFORM_GUIDES["xiaohongshu"])
        self.assertIn("书面", prompting.PLATFORM_GUIDES["gongzhonghao"])
        self.assertIn("朋友聊天", prompting.PLATFORM_GUIDES["pengyouquan"])

    def test_positive_and_negative_examples_exist(self):
        for platform in prompting.PLATFORM_GUIDES:
            system = prompting.build_system_prompt(platform)
            self.assertIn("正例", system)
            self.assertIn("反例", system)
            self.assertTrue(prompting.POSITIVE_EXAMPLES[platform])
            self.assertTrue(prompting.NEGATIVE_EXAMPLES[platform])

    def test_json_output_parsed(self):
        raw = '{"copies":[{"text":"烟台苹果脆甜多汁，产地直发，坏果包赔。","platform":"xiaohongshu","angle":"产地"}]}'
        result = prompting.parse_ai_response(raw, count=3, platform="xiaohongshu")
        self.assertTrue(result["structured"])
        self.assertEqual(result["copies"], ["烟台苹果脆甜多汁，产地直发，坏果包赔。"])

    def test_fenced_json_and_platform_mismatch(self):
        fenced = '```json\n{"copies":[{"text":"烟台苹果脆甜多汁，产地直发，坏果包赔。","platform":"xiaohongshu"}]}\n```'
        self.assertTrue(prompting.parse_ai_response(fenced, 1, "xiaohongshu")["structured"])
        mismatch = '{"copies":[{"text":"烟台苹果脆甜多汁，产地直发，坏果包赔。","platform":"douyin"}]}'
        parsed = prompting.parse_ai_response(mismatch, 1, "xiaohongshu")
        self.assertFalse(parsed["structured"])
        self.assertTrue(parsed["copies"])


if __name__ == "__main__":
    unittest.main()
