import json
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pypdfium2 as pdfium

from corpus.extract import NativeEvidenceUnavailable, extract_native, read_native_snapshot


class ExtractNativeTest(unittest.TestCase):
    def test_native_snapshot_rejects_a_changed_digest_or_impossible_page(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            snapshot = directory / "sample.json"
            original = json.dumps({"pages": [{"page": 1, "text": "Original"}]}).encode()
            run = {"id": "sample", "sha256": "a" * 64, "page_count": 1,
                   "snapshot_sha256": sha256(original).hexdigest()}
            with patch("corpus.extract.artifact_directory", return_value=directory):
                snapshot.write_bytes(original)
                self.assertEqual(read_native_snapshot(run)[1][0]["text"], "Original")
                snapshot.write_bytes(original.replace(b"Original", b"Altered"))
                with self.assertRaises(NativeEvidenceUnavailable):
                    read_native_snapshot(run)
                wrong_page = original.replace(b'1,', b'150,')
                snapshot.write_bytes(wrong_page)
                with self.assertRaises(NativeEvidenceUnavailable):
                    read_native_snapshot({**run, "snapshot_sha256": sha256(wrong_page).hexdigest()})

    def test_blank_pages_keep_physical_page_order(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "blank.pdf"
            with pdfium.PdfDocument.new() as document:
                for _ in range(2):
                    document.new_page(612, 792).close()
                document.save(path)
            status, detail, result = extract_native(path)
        self.assertEqual(status, "needs_ocr")
        self.assertEqual(detail, "2 page(s) have no native text.")
        self.assertEqual([page["page"] for page in result["pages"]], [1, 2])
        self.assertTrue(all(not page["text"] for page in result["pages"]))

    def test_invalid_structure_is_rejected(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "damaged.pdf"
            path.write_bytes(b"%PDF-1.7\nDamaged content\n%%EOF\n")
            with self.assertRaises(pdfium.PdfiumError):
                extract_native(path)
