"""Exercise the real CLI, exclusively inside a temporary home."""
import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from .mac_tools import organize as org
else:
    from mac_tools import organize as org


class OrganizerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        mock = patch.object(Path, "home", return_value=self.home)
        mock.start()
        self.addCleanup(mock.stop)
        self.org = org.Organizer(self.home)
        self.downloads, self.desktop = self.org.inboxes
        self.review = self.org.review
        self.receipts = self.org.root / "20-29 Personal/21 Inventory/21.12 Receipts"
        self.papers = self.org.root / "10-19 Cornell/12 Records/12.42 Research Library"
        for p in (self.downloads, self.desktop, self.receipts, self.papers):
            p.mkdir(parents=True)

    def sample(self, filename, body=b"sample"):
        path = self.downloads / filename
        path.write_bytes(body)
        os.utime(path, (1, 1))
        return path

    def cli(self, *args, status=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            result = org.main(list(args))
        self.assertEqual(result, status, out.getvalue())
        return out.getvalue()

    def test_preview_and_candidates(self):
        self.sample("receipt_2025_01_01.pdf")
        self.sample("Smith et al. - 2020 - Augmented reality.pdf")
        self.sample("Screenshot 2025-02-23 at 12.08.05 AM.png")
        self.sample("DSC01234.ARW")
        self.sample("random.png")
        self.sample("hidden.crdownload")
        self.sample(".hidden.png")
        before = sorted(self.home.rglob("*"))
        report = self.cli()
        self.assertIn("21.12 Receipts/21.12 2025-01-01 Receipt.pdf", report)
        self.assertIn("12.42 Research Library/Smith et al.", report)
        self.assertIn("2025-02-23 Screenshot 00-08-05.png", report)
        self.assertIn("DSC 01234.arw", report)
        self.assertIn("4 recognized", report)
        self.assertEqual(before, sorted(self.home.rglob("*")))

    def test_generic_pdf_stays_visible_and_can_be_approved(self):
        self.sample("download.pdf")
        self.cli("--watch")
        self.sample("unclassified_document.pdf", b"unclassified")
        self.cli("--watch")
        self.cli("--watch")
        report = self.cli()
        self.assertIn("[document] Review", report)
        self.assertNotIn("Suggest", report)
        self.assertTrue((self.downloads / "download.pdf").exists())
        self.cli("--file", "Unclassified document.pdf", "12.42")
        self.assertTrue((self.papers / "Unclassified document.pdf").exists())
        self.sample("again.pdf", b"unclassified")
        self.assertIn("DUPLICATE", self.cli())

    def test_text_signals_are_local_and_not_persisted(self):
        path = self.sample("download.pdf")
        with patch.object(org.os.path, "isfile", return_value=True), patch.object(org.subprocess, "run") as local:
            for page, expected in ((b"Keywords only", "document"), (b"Abstract and Keywords", "paper"),
                                   (b"Invoice total", "receipt")):
                local.return_value.stdout = page
                self.assertEqual(org.classify(path), expected)
        self.assertFalse(self.org.store.exists())

    def test_recover_rename_before_log_commit(self):
        source = self.sample("IMG_1234.JPG")
        with patch.object(org.Organizer, "record", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.cli("--apply")
        self.assertTrue((self.review / "IMG 1234.jpg").exists())
        self.cli("--undo")
        self.assertEqual(source.read_bytes(), b"sample")

    def test_standard_names_are_idempotent(self):
        for name in ("21.12 2025-01-10 Receipt.pdf", "Screenshot 2025-02-23 at 2.01.00 PM.png",
                     "IMG_1234.JPG", "CleanShot 2025-03-01.jpg", "Alice et al. 2020.pdf"):
            kind = org.classify(Path(name))
            normalized = Path(org.standard(Path(name), kind))
            self.assertEqual(org.classify(normalized), kind)
            self.assertEqual(org.standard(normalized, kind), normalized.name)

    def test_stable_new_only_undo_and_baseline(self):
        old = self.sample("invoice.pdf")
        self.cli("--init")
        new = self.sample("IMG_1234.JPG")
        self.cli("--watch")
        self.assertTrue(new.exists())
        self.sample("IMG_1234.JPG", b"different")
        self.cli("--watch")
        self.assertTrue(new.exists())
        self.cli("--watch")
        self.assertTrue(old.exists())
        self.assertFalse(new.exists())
        self.assertEqual(org.stats(), {"pending": 1, "camera": 1, "watch": True})
        self.cli("--undo")
        self.cli("--watch")
        self.cli("--watch")
        self.assertEqual(new.read_bytes(), b"different")
        self.assertEqual(org.stats()["camera"], 0)
        self.assertIn("restored", self.cli("--history"))

    def test_stage_file_and_undo(self):
        src = self.sample("example_receipt.PDF")
        self.cli("--apply")
        name = "Example receipt.pdf"
        self.cli("--file", name, "21.12")
        target = self.receipts / "21.12 Example receipt.pdf"
        self.assertEqual(target.read_bytes(), b"sample")
        self.cli("--undo")
        self.assertFalse(target.exists())
        self.assertTrue((self.review / name).exists())
        self.cli("--undo")
        self.assertEqual(src.read_bytes(), b"sample")

    def test_collisions_duplicates_and_changed_undo(self):
        src = self.sample("Receipt.pdf")
        (self.receipts / "old.pdf").write_bytes(b"sample")
        self.assertIn("DUPLICATE", self.cli("--apply"))
        self.assertIn("Duplicate", self.cli("--file", "Receipt.pdf", "21.12", status=1))
        self.sample("Receipt.pdf", b"another")
        self.cli("--apply")
        self.assertEqual(len(list(self.review.iterdir())), 2)
        self.assertEqual((self.review / "Receipt.pdf").read_bytes(), b"sample")
        src.write_bytes(b"third")
        self.cli("--undo", status=1)
        self.assertEqual(src.read_bytes(), b"third")
        src.unlink()
        next(self.review.glob("*]*")).write_bytes(b"edit")
        self.cli("--undo", status=1)
        self.assertFalse(src.exists())

    def test_fail_closed_paths_and_catalog(self):
        self.sample("receipt.pdf")
        self.cli("--apply")
        (self.receipts.parent / "21.13 Shared").symlink_to(self.papers)
        for name in ("21.01 Inbox", "21.20 Header", "22.11 Wrong", "21.11 A", "21.11 B"):
            (self.receipts.parent / name).mkdir()
        index = self.org.root / org.INDEX
        index.parent.mkdir(parents=True)
        index.write_text("## 21.12 Conflicting assignment\n")
        for code in ("21.01", "21.20", "22.11", "21.11", "21.12", "21.13"):
            self.cli("--file", "Receipt.pdf", code, status=1)
        self.cli("--file", "../Receipt.pdf", "12.42", status=1)
        self.assertTrue((self.review / "Receipt.pdf").exists())

    def test_untouched_incomplete_paired_links_and_nested(self):
        self.sample("screenshot.png").touch()
        self.sample("IMG_1234.CR3")
        self.sample("IMG_1234.xmp")
        self.sample("photo.png")
        self.sample("IMG_5678.png", b"")
        folder = self.downloads / "Photos"
        folder.mkdir()
        (folder / "receipt.pdf").write_bytes(b"nested")
        (self.downloads / "receipt.pdf").symlink_to(folder / "receipt.pdf")
        self.cli("--apply")
        self.assertFalse(self.review.exists())

    def test_unavailable_directory_keeps_baseline(self):
        self.sample("receipt.pdf")
        self.cli("--init")
        old = json.loads(self.org.store.read_text())["baseline"]
        self.downloads.rename(self.home / "inaccessible")
        self.assertIn("Downloads", self.cli("--watch", status=1))
        self.assertEqual(old, json.loads(self.org.store.read_text())["baseline"])


if __name__ == "__main__":
    unittest.main()
