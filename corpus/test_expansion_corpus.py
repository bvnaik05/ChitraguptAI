import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from corpus.expansion_corpus import ExpansionSource, load_pages, page_coverage


class ExpansionCorpusTest(unittest.TestCase):
    def test_repeat_import_keeps_pinned_bytes_and_physical_page_gaps(self):
        pdf = b"%PDF-1.7\nfixture\n%%EOF\n"
        source = ExpansionSource(id="fixture", family="distance-learning", title="Fixture",
                                 url="https://www.ugc.gov.in/test.pdf", sha256=sha256(pdf).hexdigest())
        pages = [{"page": 1, "text": ""}, {"page": 2, "text": "Evidence"}]
        with (
            TemporaryDirectory() as temporary,
            patch("corpus.catalog.ARTIFACT_ROOT", Path(temporary)),
            patch("corpus.expansion_corpus.fetch_source", return_value=pdf) as fetch,
            patch("corpus.expansion_corpus.extract_native", return_value=("needs_ocr", None, {"pages": pages})) as extract,
        ):
            self.assertEqual(load_pages(source), pages)
            self.assertEqual(page_coverage(source, load_pages(source))["pages_without_text"], [1])
            fetch.assert_called_once_with(source.url)
            self.assertEqual(extract.call_count, 2)

            path = Path(temporary) / source.id / source.sha256 / "source.pdf"
            path.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "checksum"):
                load_pages(source)
            self.assertEqual(extract.call_count, 2)
