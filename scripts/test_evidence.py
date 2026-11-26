import tempfile
import unittest
from pathlib import Path

from ci_evidence import junit_counts
from export_evaluation_evidence import project


class EvidenceTests(unittest.TestCase):
    def test_projection_drops_raw_and_free_text(self):
        report = {"dataset_sha256": "a"*64, "code_commit": "b"*40,
                  "split": "development", "reviewer": "PRIVATE",
                  "summary": {"cases": 2, "strict_matches": 1, "errors": {"PRIVATE": 1},
                              "critical_cases": ["PRIVATE"], "input_tokens": {"sum": 12, "known_cases": 1,
                              "secret": "PRIVATE"}},
                  "rows": [{"raw": "PRIVATE"}]}
        out = project(report, "c"*64)
        self.assertEqual(out["summary"]["errors"], 1)
        self.assertEqual(out["summary"]["critical_cases_count"], 1)
        self.assertNotIn("PRIVATE", str(out))

    def test_retrieval_only_allowed_modes(self):
        report = {"original": {"summary": {"bm25_char_bigram_positive_only":
            {"hits": 2, "selected": 4, "expected": 3, "text": "PRIVATE"},
            "PRIVATE": {"hits": 1}}}}
        out = project(report, "a"*64)
        self.assertEqual(out["retrieval_summary"]["bm25_char_bigram_positive_only"]["hits"], 2)
        self.assertNotIn("PRIVATE", str(out))

    def test_junit_no_raw_names_or_errors(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.xml"
            path.write_text('<testsuites><testsuite><testcase name="PRIVATE"/><testcase name="PRIVATE"><failure>SECRET</failure></testcase><testcase><skipped/></testcase></testsuite></testsuites>', encoding="utf-8")
            out = junit_counts([path])
        self.assertEqual(out, dict(files=1, invalid_files=0, tests=3, failures=1, errors=0, skipped=1))
        self.assertNotIn("PRIVATE", str(out))


if __name__ == "__main__":
    unittest.main()
