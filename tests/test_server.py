import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server import default_store, normalize_case, dashboard  # noqa: E402


class PlatformLogicTests(unittest.TestCase):
    def test_default_cases_are_ready_to_run(self):
        store = default_store()
        self.assertEqual(len(store["cases"]), 3)
        self.assertTrue(all(case["url"].startswith("http") for case in store["cases"]))

    def test_normalize_case_splits_tags_and_preserves_id(self):
        case = normalize_case({"name": "新增用户", "method": "post", "url": "http://example.com/users", "expected_status": "201", "tags": "回归, 用户"})
        self.assertEqual(case["method"], "POST")
        self.assertEqual(case["tags"], ["回归", "用户"])
        updated = normalize_case({**case, "name": "编辑用户"}, case)
        self.assertEqual(updated["id"], case["id"])

    def test_dashboard_uses_latest_result_per_case(self):
        store = {"cases": [{"id": "a"}, {"id": "b"}], "runs": [
            {"case_id": "a", "result": "PASS"},
            {"case_id": "a", "result": "FAIL"},
            {"case_id": "b", "result": "PASS"},
        ]}
        result = dashboard(store)
        self.assertEqual(result["executed_count"], 2)
        self.assertEqual(result["pass_count"], 2)
        self.assertEqual(result["pass_rate"], 100.0)


if __name__ == "__main__":
    unittest.main()
