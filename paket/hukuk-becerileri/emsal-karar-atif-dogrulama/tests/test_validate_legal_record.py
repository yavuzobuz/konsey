import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from validate_legal_record import validate_record


class LegalRecordTests(unittest.TestCase):
    def fixture(self, name):
        return json.loads((ROOT / "tests" / "fixtures" / name).read_text(encoding="utf-8"))

    def test_unverified_precedent_is_not_insertable(self):
        self.assertIn("precedent_not_verified", validate_record(self.fixture("unverified.json")))

    def test_official_record_with_complete_kunye_is_insertable(self):
        self.assertEqual([], validate_record(self.fixture("verified-official.json")))

    def test_secondary_verification_requires_two_sources(self):
        record = self.fixture("verified-official.json")
        record["verification_state"] = "secondary_two_source"
        record["source_urls"] = ["https://example.test/one"]
        self.assertIn("two_independent_sources_required", validate_record(record))

    def test_reports_wrong_input_types_by_field(self):
        self.assertEqual(["invalid_record"], validate_record([]))
        record = {**self.fixture("verified-official.json"), "verification_state": [],
                  "court": 12, "source_urls": "https://example.test"}
        self.assertEqual({"invalid_verification_state", "invalid_court", "invalid_source_urls"},
                         set(validate_record(record)))

    def test_rejects_blank_and_malformed_field_values(self):
        record = {**self.fixture("verified-official.json"), "exact_quote": "  ",
                  "decision_date": "31.02.2026", "accessed_at": "2026-02-28T12:00:00",
                  "merits_no": "2026/ 1", "decision_no": "2026-2",
                  "source_urls": ["https:///path", 3, "https://[broken"]}
        self.assertEqual({"missing_exact_quote", "invalid_decision_date", "invalid_accessed_at",
                          "invalid_merits_no", "invalid_decision_no", "invalid_source_url"},
                         set(validate_record(record)))

    def test_accepts_dotted_date_and_utc_access_time(self):
        record = {**self.fixture("verified-official.json"), "decision_date": "29.02.2024",
                  "accessed_at": " 2024-03-01T10:30:00Z "}
        self.assertEqual([], validate_record(record))

    def test_secondary_record_requires_distinct_normalized_hosts(self):
        record = {**self.fixture("verified-official.json"),
                  "verification_state": "secondary_two_source",
                  "source_urls": ["https://WWW.example.test:443/a", "https://example.test/b"]}
        self.assertIn("two_independent_sources_required", validate_record(record))


if __name__ == "__main__":
    unittest.main()
