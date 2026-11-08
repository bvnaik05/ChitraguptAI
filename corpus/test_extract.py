import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import pypdfium2 as pdfium

from corpus.extract import extract_native


class ExtractNativeTest(unittest.TestCase):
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
