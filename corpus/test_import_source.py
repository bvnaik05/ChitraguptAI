import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from corpus.import_source import save_pdf


class SavePdfTest(unittest.TestCase):
    def test_repeat_import_preserves_version_and_changed_bytes_get_new_version(self):
        pdf = b"%PDF-1.7\nfixture\n%%EOF\n"
        url = "https://example.test/source.pdf"
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            version = save_pdf(pdf, url, directory)
            metadata = (version / "metadata.json").read_bytes()
            self.assertEqual(save_pdf(pdf, url, directory), version)
            self.assertEqual((version / "metadata.json").read_bytes(), metadata)
            self.assertEqual((version / "source.pdf").read_bytes(), pdf)
            self.assertEqual(json.loads(metadata)["sha256"], hashlib.sha256(pdf).hexdigest())
            changed = save_pdf(pdf.replace(b"fixture", b"changed"), url, directory)
            self.assertNotEqual(changed, version)
            self.assertEqual(set(directory.iterdir()), {version, changed})

    def test_truncated_pdf_leaves_no_artifact(self):
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            with self.assertRaisesRegex(ValueError, "end marker"):
                save_pdf(b"%PDF-1.7\ntruncated", "https://example.test/source.pdf", directory)
            self.assertEqual(list(directory.iterdir()), [])
