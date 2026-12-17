"""离线评测回归。"""
import unittest

import evaluation


class OfflineEvaluationTests(unittest.TestCase):
    def test_offline_evaluation_passes_without_api(self):
        report = evaluation.run_offline_evaluation()
        self.assertTrue(report["offline"])
        self.assertTrue(report["overall_pass"])
        self.assertEqual(report["local"]["compliance_rate"], 1.0)
        self.assertEqual(report["prompt"]["roles_rate"], 1.0)
        self.assertEqual(report["parser"]["structured_rate"], 1.0)


if __name__ == "__main__":
    unittest.main()
