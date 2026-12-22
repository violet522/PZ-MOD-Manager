"""把四项 Mock 回归验证接入 pytest。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.models import load_rules
from tests.generate_mock_mods import generate_mock_data
from tests.run_regression_checks import run_all_checks


class MockRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory(prefix="pzmm_regression_")
        cls.sample = Path(cls._tmp.name) / "sample"
        generate_mock_data(cls.sample)
        cls.rules = load_rules(PROJECT_ROOT / "rules.json")
        cls.outcomes = run_all_checks(cls.sample, PROJECT_ROOT / "rules.json")

    @classmethod
    def tearDownClass(cls) -> None:
        cls._tmp.cleanup()

    def test_four_regression_checks_all_pass(self) -> None:
        self.assertEqual(len(self.outcomes), 4)
        for outcome in self.outcomes:
            with self.subTest(check=outcome["key"]):
                self.assertTrue(outcome["passed"], f"{outcome['title']}：{outcome['details']}")
        self.assertEqual(
            [outcome["key"] for outcome in self.outcomes],
            [
                "circular_dependency",
                "missing_prerequisite",
                "high_risk_overwrite_translate",
                "lock_then_smart_sort",
            ],
        )

    def test_regression_details_cover_required_semantics(self) -> None:
        by_key = {outcome["key"]: outcome for outcome in self.outcomes}
        self.assertIn("LoopAlpha", by_key["circular_dependency"]["details"])
        self.assertIn("NeedsMissing", by_key["missing_prerequisite"]["details"])
        self.assertIn("media/lua/server/items/distributions.lua", by_key["high_risk_overwrite_translate"]["details"])
        self.assertIn("翻译类 FILE_OVERWRITE=0", by_key["high_risk_overwrite_translate"]["details"])
        self.assertIn("locked_ids=['ChineseAlt']", by_key["lock_then_smart_sort"]["details"])
        self.assertIn("MapExpansion", by_key["lock_then_smart_sort"]["details"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
