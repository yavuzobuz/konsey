import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import finalize_download as downloads
from uyap_batch import BatchLedger, normalize_rows


class InputTests(unittest.TestCase):
    def test_finding_4_combined_turkish_headers(self):
        preview = normalize_rows([{" İCRA   DAİRESİ TANIMI ": "İcra 1",
                                   "İcra Dosya Numarası": "2026/12"}])
        self.assertEqual((2026, 12), (preview.valid_rows[0].year, preview.valid_rows[0].number))

    def test_finding_5_missing_unit_and_conflicting_numbers(self):
        rows = [{"Birim": None, "İcra Dosya Numarası": "2026/12", "Yıl": 2026, "Dosya No": 12},
                {"Birim": "İcra 1", "İcra Dosya Numarası": "2026/12", "Yıl": 2026, "Dosya No": 13}]
        preview = normalize_rows(rows)
        self.assertIn("missing_unit", preview.invalid_rows[0].errors)
        self.assertIn("conflicting_case_number", preview.invalid_rows[1].errors)

    def test_finding_6_requests_share_case_but_not_completion_key(self):
        row = {"Birim": "İcra 1", "Yıl": 2026, "Dosya No": 12, "Belge Türü": "A"}
        preview = normalize_rows([row, dict(row, **{"Belge Türü": "B"}), row])
        first, second = preview.valid_rows
        self.assertEqual(first.case_key, second.case_key)
        self.assertNotEqual(first.row_key, second.row_key)
        self.assertEqual((4,), tuple(row.source_row for row in preview.duplicate_rows))

    def test_finding_13_reads_bom_semicolon_csv_with_source_rows(self):
        from uyap_batch import read_csv
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "liste.csv"
            path.write_text('Birim;Yıl;Dosya No\n ; ; \n"İcra\n1";2026;12\n\nİcra 2;2026;13\n', encoding="utf-8-sig")
            self.assertEqual([3, 6], [row.source_row for row in read_csv(path).valid_rows])
            path.write_text("Birim,Birim,Yıl,Dosya No\nA,B,2026,12\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate_header"):
                read_csv(path)

    def test_finding_13_accepts_integral_excel_floats_and_skips_blank_rows(self):
        row = {"Birim": "İcra 1", "Yıl": 2026.0, "Dosya No": 12.0}
        preview = normalize_rows([row.fromkeys(row, " "), row, dict(row, **{"Dosya No": 12.5})])
        self.assertEqual(3, preview.valid_rows[0].source_row)
        self.assertIn("invalid_number", preview.invalid_rows[0].errors)


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.input_hash = "a" * 64

    def test_finding_6_ignores_observations_and_checks_saved_document(self):
        with BatchLedger.open(self.root, self.input_hash) as ledger:
            for status in ("started", "login_required"):
                ledger.record("request", status, {})
            self.assertFalse(ledger.should_skip("request"))
            path = self.root / "belge.pdf"
            path.write_bytes(b"original")
            digest = hashlib.sha256(b"original").hexdigest()
            ledger.record("request", "success", {"relative_path": path.name, "sha256": digest})
            self.assertTrue(ledger.should_skip("request", digest))
            self.assertFalse(ledger.should_skip("request", "b" * 64))
            path.write_bytes(b"changed")
            self.assertFalse(ledger.should_skip("request", digest))

    def test_finding_6_does_not_double_count_same_attempt(self):
        with BatchLedger.open(self.root, self.input_hash) as ledger:
            ledger.record("request", "error", {}, attempt=1)
            ledger.record("request", "attempt_failed", {}, attempt=1)
            self.assertFalse(ledger.should_skip("request"))
            ledger.record("request", "error", {}, attempt=2)
            self.assertTrue(ledger.should_skip("request"))

    def test_finding_6_rejects_success_when_download_does_not_match(self):
        with BatchLedger.open(self.root, self.input_hash) as ledger:
            path = self.root / "belge.pdf"
            path.write_bytes(b"wrong document")
            with self.assertRaisesRegex(ValueError, "document_verification_failed"):
                ledger.record("request", "success", {"relative_path": path.name, "sha256": "b" * 64})
            self.assertFalse(ledger.should_skip("request"))
            self.assertFalse(ledger.path.exists())

    def test_finding_7_exclusive_open_and_failed_write(self):
        with BatchLedger.open(self.root, self.input_hash) as ledger:
            with self.assertRaisesRegex(RuntimeError, "ledger_locked"):
                BatchLedger.open(self.root, self.input_hash)
            with patch("uyap_batch.os.replace", side_effect=OSError("write failed")):
                with self.assertRaises(OSError):
                    ledger.record("request", "success", {})
            self.assertFalse(ledger.should_skip("request"))
            ledger.record("other", "success", {})
        with BatchLedger.open(self.root, self.input_hash) as ledger:
            self.assertTrue(ledger.should_skip("other"))
            self.assertFalse(ledger.should_skip("request"))

    def test_finding_7_corrupt_ledger_fails_explicitly_and_unlocks(self):
        path = self.root / f"uyap-ledger-{self.input_hash}.json"
        for content in ('{', '[{"status":"success"}]'):
            path.write_text(content, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "corrupt_ledger"):
                BatchLedger.open(self.root, self.input_hash)
        path.write_text("[]", encoding="utf-8")
        with BatchLedger.open(self.root, self.input_hash):
            pass

    def test_finding_9_rejects_unsafe_ledger_hash(self):
        for bad_hash in ("../escape", "hash-a", "g" * 64):
            with self.assertRaisesRegex(ValueError, "invalid_input_hash"):
                BatchLedger.open(self.root, bad_hash)
        self.assertEqual([], list(self.root.iterdir()))

    def test_finding_15_does_not_persist_observed_screen_text(self):
        with BatchLedger.open(self.root, self.input_hash) as ledger:
            ledger.record("request", "error", {"screen_text": "AYŞE YILMAZ",
                                                "relative_path": "belge.pdf", "sha256": "b" * 64})
            saved = ledger.path.read_text(encoding="utf-8")
            self.assertNotIn("AYŞE YILMAZ", saved)
            self.assertEqual({}, json.loads(saved)[0]["details"])


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.work = self.root / "work"
        self.inbox = self.root / "inbox"
        self.inbox.mkdir()
        self.source = self.inbox / "download.tmp"
        self.source.write_bytes(b"document")

    def save(self, key="İcra|2026|12", name="evrak.pdf"):
        return downloads.finalize_download(self.source, self.work, key, {"filename": name},
                                           temp_root=self.inbox)

    def test_finding_8_rejects_source_changed_during_copy(self):
        copyfile = downloads.shutil.copyfile

        def growing_copy(source, target):
            source.write_bytes(b"document grew")
            return copyfile(source, target)

        with patch.object(downloads.shutil, "copyfile", side_effect=growing_copy):
            with self.assertRaisesRegex(ValueError, "download_changed"):
                self.save()
        self.assertTrue(self.source.exists())
        self.assertEqual([], [path for path in self.work.rglob("*") if path.is_file()])

    def test_finding_8_does_not_leave_partial_file_after_copy_failure(self):
        def interrupted_copy(source, target):
            Path(target).write_bytes(b"partial")
            raise OSError("interrupted")

        with patch.object(downloads.shutil, "copyfile", side_effect=interrupted_copy):
            with self.assertRaisesRegex(OSError, "interrupted"):
                self.save()
        self.assertTrue(self.source.exists())
        self.assertEqual([], [path for path in self.work.rglob("*") if path.is_file()])

    def test_finding_8_publication_race_preserves_winning_file(self):
        rename = downloads.os.rename

        def competing_publish(source, target):
            if target.name == "evrak.pdf":
                target.write_bytes(b"winner")
            return rename(source, target)

        with patch.object(downloads.os, "rename", side_effect=competing_publish):
            record = self.save()
        published = self.work / record.relative_path
        self.assertEqual(b"document", published.read_bytes())
        self.assertEqual(hashlib.sha256(published.read_bytes()).hexdigest(), record.sha256)
        self.assertEqual(b"winner", published.with_name("evrak.pdf").read_bytes())
        self.assertEqual("evrak (2).pdf", published.name)

    def test_finding_9_rejects_source_outside_authorized_root(self):
        outside = self.root / "outside.tmp"
        outside.write_bytes(b"outside")
        with self.assertRaisesRegex(ValueError, "path_escape"):
            downloads.finalize_download(outside, self.work, "case", {}, temp_root=self.inbox)

    def test_finding_9_rejects_junction_in_destination(self):
        import _winapi

        initial = self.save()
        case_dir = (self.work / initial.relative_path).parent
        outside = self.root / "outside"
        outside.mkdir()
        (outside / "matching.pdf").write_bytes(b"document")
        junction = case_dir / "junction"
        _winapi.CreateJunction(str(outside), str(junction))
        self.source.write_bytes(b"document")
        with self.assertRaisesRegex(ValueError, "path_link"):
            self.save()

    def test_finding_16_reserved_long_names_and_colliding_case_keys(self):
        first = self.save("A/B|2026|12", "CON.pdf")
        self.source.write_bytes(b"document")
        second = self.save("A:B|2026|12", "ü" * 300 + ".pdf")
        self.assertEqual("saved", second.status)
        self.assertNotEqual(Path(first.relative_path).parent, Path(second.relative_path).parent)
        self.assertNotEqual("CON.pdf", Path(first.relative_path).name.upper())
        self.assertLess(len(Path(second.relative_path).name), 255)


class CompactControlsTests(unittest.TestCase):
    def run_cli(self, data):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / "snapshot.json"
            snapshot.write_text(json.dumps(data), encoding="utf-8")
            return subprocess.run([sys.executable, "-B", str(SCRIPTS / "compact_controls.py"),
                                   str(snapshot), "--contains", "2026/12"],
                                  capture_output=True, text=True, encoding="utf-8")

    def test_finding_14_list_support_and_exact_case_id(self):
        result = self.run_cli([{"index": 1, "label": "2026/123", "bounds": [0, 0, 10, 10]},
                               {"index": 2, "label": "2026/12", "bounds": [0, 0, 10, 10]}])
        self.assertEqual(0, result.returncode, result.stderr)
        output = json.loads(result.stdout)
        self.assertEqual([2], [item["index"] for item in output["matches"]])
        self.assertEqual([5, 5], output["matches"][0]["center"])
        self.assertTrue(output["matches"][0]["observation_id"])

    def test_finding_14_invalid_bounds_and_schema_report_explicit_error(self):
        for data in ({"elements": {}}, [{"label": "2026/12", "bounds": [0, 0, "10", 10]}]):
            result = self.run_cli(data)
            self.assertNotEqual(0, result.returncode)
            self.assertIn("invalid_observation", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_finding_15_output_masks_label_and_keeps_coordinates_with_context(self):
        result = self.run_cli({"width": 100, "height": 100, "window_id": "w1",
                               "observation_id": "o1",
                               "elements": [{"index": 2, "role": "button", "label": "AYŞE YILMAZ 2026/12",
                                             "bounds": [0, 0, 10, 10]}]})
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertNotIn("AYŞE YILMAZ", result.stdout)
        self.assertNotIn("2026/12", result.stdout)
        item = json.loads(result.stdout)["matches"][0]
        self.assertEqual(("w1", "o1"), (item["window_id"], item["observation_id"]))
        self.assertTrue(item["in_viewport"])
