import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

from corpus.extract import extract_native
from corpus.layout import extract_with_ocr


class ExtractLayoutTest(unittest.TestCase):
    def test_reads_scan_and_preserves_its_page_coordinates(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "scan.pdf"
            image = Image.new("RGB", (1200, 1500), "white")
            font = ImageFont.load_default(size=54)
            ImageDraw.Draw(image).text((100, 130), "University Grants Commission", font=font, fill="black")
            image.save(path, resolution=144)
            self.assertEqual(extract_native(path)[0], "needs_ocr")
            status, detail, document = extract_with_ocr(path)

        self.assertEqual((status, detail), ("ready", None))
        block = next(block for block in document["texts"] if "University Grants Commission" in block["text"])
        provenance = block["prov"][0]
        self.assertEqual(provenance["page_no"], 1)
        self.assertGreater(provenance["bbox"]["r"], provenance["bbox"]["l"])

    def test_blank_scan_reports_missing_text(self):
        with TemporaryDirectory() as temporary:
            path = Path(temporary) / "blank-scan.pdf"
            Image.new("RGB", (600, 800), "white").save(path)
            with self.assertRaisesRegex(ValueError, "no readable text"):
                extract_with_ocr(path)
