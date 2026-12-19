import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from verify_precedent_record import verify_record


BASE = {"court":"Yargıtay", "chamber":"TEST 1. Daire", "decision_date":"2099-01-01", "merits_no":"TEST-1", "decision_no":"TEST-2", "exact_quote":"Deneme alıntısı"}


class VerifyPrecedentTests(unittest.TestCase):
    def test_missing_candidate_fields_prevent_verification(self):
        source = {"url": "https://yargitay.gov.tr/test", "official": True,
                  "metadata": {}, "full_text": "Metin"}
        result = verify_record({}, [source])
        self.assertEqual("unverified", result["verification_state"])
        self.assertIn("missing_candidate.exact_quote", result.get("errors", []))
        self.assertIn("missing_candidate.court", result.get("errors", []))

    def test_incomplete_source_reports_field_errors(self):
        for field, value in (("metadata", {**BASE, "chamber": "  "}), ("full_text", "\n")):
            with self.subTest(field=field):
                source = {"url": "https://yargitay.gov.tr/test", "official": True,
                          "metadata": BASE, "full_text": BASE["exact_quote"], field: value}
                result = verify_record(BASE, [source])
                self.assertEqual("unverified", result["verification_state"])
                path = "metadata.chamber" if field == "metadata" else "full_text"
                self.assertIn(f"missing_sources[0].{path}", result.get("errors", []))

    def test_official_status_requires_boolean_true_and_allowed_https_host(self):
        for flag, url in (("false", "https://yargitay.gov.tr/test"),
                          (1, "https://yargitay.gov.tr/test"),
                          (True, "https://notyargitay.gov.tr/test"),
                          (True, "https://yargitay.gov.tr.example.test/test"),
                          (True, "https://fake..yargitay.gov.tr/test"),
                          (True, "http://yargitay.gov.tr/test")):
            with self.subTest(flag=flag, url=url):
                source = {"url": url, "official": flag, "metadata": BASE,
                          "full_text": BASE["exact_quote"]}
                self.assertEqual("unverified", verify_record(BASE, [source])["verification_state"])

    def test_secondary_host_ignores_port_case_and_www(self):
        sources = [{"url": url, "official": False, "metadata": BASE,
                    "full_text": BASE["exact_quote"]}
                   for url in ("https://WWW.ONE.test:443/a", "https://one.test:8443/b")]
        result = verify_record(BASE, sources)
        self.assertEqual("unverified", result["verification_state"])
        self.assertEqual(1, len(result["source_urls"]))

    def test_matching_preserves_original_quote_and_source_access_time(self):
        candidate = {**BASE, "court": "YARGITAY", "decision_date": "01.01.2099",
                     "merits_no": "2098 / 12", "decision_no": "2099/ 34",
                     "exact_quote": "IŞIK METNİ"}
        source = {"url": "https://karararama.yargitay.gov.tr/test", "official": True,
                  "metadata": {**BASE, "merits_no": "2098/12", "decision_no": "2099/34"},
                  "full_text": "… ışık\n  metni …", "accessed_at": "2099-01-02T10:30:00+03:00"}
        result = verify_record(candidate, [source])
        self.assertEqual("official", result["verification_state"])
        self.assertEqual("ışık\n  metni", result["exact_quote"])
        self.assertEqual("2099-01-02T10:30:00+03:00", result["accessed_at"])

    def test_official_full_text_match(self):
        result = verify_record(BASE, [{"url":"https://karararama.yargitay.gov.tr/test", "official":True, "metadata":BASE, "full_text":"... Deneme   alıntısı ..."}])
        self.assertEqual("official", result["verification_state"])

    def test_quote_or_metadata_mismatch_is_unverified(self):
        source = {"url":"https://karararama.yargitay.gov.tr/test", "official":True, "metadata":{**BASE, "decision_no":"WRONG"}, "full_text":"Deneme alıntısı"}
        self.assertEqual("unverified", verify_record(BASE, [source])["verification_state"])

    def test_two_independent_secondary_sources_are_required(self):
        one = {"url":"https://one.test/a", "official":False, "metadata":BASE, "full_text":"Deneme alıntısı"}
        self.assertEqual("unverified", verify_record(BASE, [one])["verification_state"])
        two = {"url":"https://two.test/b", "official":False, "metadata":BASE, "full_text":"Deneme alıntısı"}
        self.assertEqual("secondary_two_source", verify_record(BASE, [one, two])["verification_state"])


if __name__ == "__main__": unittest.main()
