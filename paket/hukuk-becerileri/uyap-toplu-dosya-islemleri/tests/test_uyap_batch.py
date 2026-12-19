import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from uyap_batch import BatchLedger, normalize_rows
from finalize_download import finalize_download


class UyapBatchTests(unittest.TestCase):
    def test_header_aliases_invalid_and_duplicates(self):
        rows = [
            {"Yargı Türü":"Hukuk", "Mahkeme/Birim":"TEST İcra", "Yıl":2026, "Dosya No":12, "Belge Türü":"Tahsil harcı"},
            {"Yargı Türü":"Hukuk", "Mahkeme/Birim":"TEST İcra", "Yıl":"2026", "Dosya No":"12", "Belge Türü":"Tahsil harcı"},
            {"Yargı Türü":"Hukuk", "Mahkeme/Birim":"TEST İcra", "Yıl":"yanlış", "Dosya No":13, "Belge Türü":"Evrak"},
        ]
        preview = normalize_rows(rows)
        self.assertEqual(1, len(preview.valid_rows))
        self.assertEqual(1, len(preview.duplicate_rows))
        self.assertEqual(1, len(preview.invalid_rows))

    def test_ledger_skips_success_and_caps_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            with BatchLedger.open(Path(tmp), "a" * 64) as ledger:
                ledger.record("TEST|2026|12", "error", {})
                self.assertFalse(ledger.should_skip("TEST|2026|12"))
                ledger.record("TEST|2026|12", "error", {})
                self.assertTrue(ledger.should_skip("TEST|2026|12"))
                ledger.record("TEST|2026|13", "success", {})
                self.assertTrue(ledger.should_skip("TEST|2026|13"))

    def test_download_hash_collision_and_path_safety(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "work"
            root.mkdir()
            first = Path(tmp) / "one.tmp"; first.write_bytes(b"same")
            record = finalize_download(first, root, "TEST|2026|12", {"filename":"harç?.pdf"}, temp_root=Path(tmp))
            self.assertEqual("saved", record.status)
            duplicate = Path(tmp) / "two.tmp"; duplicate.write_bytes(b"same")
            self.assertEqual("already_exists", finalize_download(duplicate, root, "TEST|2026|12", {"filename":"harç?.pdf"}, temp_root=Path(tmp)).status)
            changed = Path(tmp) / "three.tmp"; changed.write_bytes(b"different")
            second = finalize_download(changed, root, "TEST|2026|12", {"filename":"harç?.pdf"}, temp_root=Path(tmp))
            self.assertIn("(2)", second.relative_path)
            self.assertFalse("?" in second.relative_path or ".." in second.relative_path)


if __name__ == "__main__": unittest.main()
