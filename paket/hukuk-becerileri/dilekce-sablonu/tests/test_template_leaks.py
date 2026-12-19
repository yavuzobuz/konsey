import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from scan_template_leaks import scan_text


class TemplateLeakTests(unittest.TestCase):
    def test_flags_old_identity_case_number_and_date(self):
        text = "Eski Kişi adına 2024/123 dosyasında 01.02.2024 günü"
        findings = scan_text(text, {"Yeni Kişi", "2026/456", "03.04.2026"})
        self.assertIn("possible_old_identity:1:1:E*** K***", findings)
        self.assertIn("possible_old_case_number:1:17:****/***", findings)
        self.assertTrue(any(item.startswith("possible_old_date:1:") for item in findings))

    def test_allows_current_values(self):
        text = "Yeni Kişi adına 2026/456 dosyasında 03.04.2026 günü"
        self.assertEqual([], scan_text(text, {"Yeni Kişi", "2026/456", "03.04.2026"}))

    def test_finding_10_detects_uppercase_iso_id_and_supplied_old_values(self):
        text = "AYŞE YILMAZ 2026-12-16\n12345678901\nörnek şirket, deneme sokak no 7"
        findings = scan_text(text, set(), old_values=["Örnek Şirket", "Deneme  Sokak No 7"])
        for kind in ("identity", "date", "national_id"):
            self.assertTrue(any(item.startswith(f"possible_old_{kind}:") for item in findings))
        self.assertEqual(2, sum(item.startswith("possible_old_value:") for item in findings))

    def test_finding_15_masks_values_and_reports_line_and_column(self):
        findings = scan_text("önce\nAYŞE YILMAZ 12345678901", set())
        self.assertIn("possible_old_identity:2:1:A*** Y***", findings)
        self.assertIn("possible_old_national_id:2:13:***********", findings)
        self.assertNotIn("12345678901", repr(findings))

    def test_finding_10_finds_multiline_address_from_supplied_list(self):
        findings = scan_text("Adres: deneme sokak\nNo 7", set(), old_values=["Deneme Sokak No 7"])
        self.assertEqual(["possible_old_value:1:8:***"], findings)

    def test_finding_18_normalizes_allowed_values(self):
        text = "AYŞE  YILMAZ 1/2/2026 2026-02-01"
        self.assertEqual([], scan_text(text, {"Ayşe Yılmaz", "01.02.2026"}))


if __name__ == "__main__":
    unittest.main()
