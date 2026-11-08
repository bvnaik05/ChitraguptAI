import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from corpus.evidence import evidence_packet, indexed_pages
from corpus.search import PUBLIC_CHECKSUM


class EvidencePacketTest(unittest.TestCase):
    def setUp(self):
        self.text = "First sentence.\r\nSecond sentence."
        self.hit = {
            "sha256": PUBLIC_CHECKSUM, "page": 56, "start": 0,
            "end": len(self.text), "text": self.text,
        }

    def test_citations_keep_source_offsets_and_deduplicate_overlap(self):
        citations = evidence_packet([self.hit, self.hit], {56: self.text})
        self.assertEqual([citation.quote for citation in citations], ["First sentence.", "Second sentence."])
        for citation in citations:
            self.assertEqual(citation.quote, self.text[citation.start:citation.end])
            self.assertTrue(citation.page_url.endswith("?page=56"))

    def test_rejects_a_different_artifact_or_a_stale_passage(self):
        for hit in ({**self.hit, "sha256": "0" * 64}, {**self.hit, "text": "Stale evidence"}):
            with self.subTest(hit=hit), self.assertRaises(OSError):
                evidence_packet([hit], {56: self.text})

    @patch("corpus.evidence.read_source_pdf")
    @patch("corpus.evidence.read_native_snapshot")
    @patch("corpus.evidence.public_native_run")
    def test_indexed_evidence_uses_the_named_run_and_digest(self, get_run, read, _source):
        connection = Mock()
        run_id = uuid4()
        run = {"id": run_id}
        pages = [{"page": 1, "text": self.text}]
        get_run.return_value = run
        read.return_value = (b"snapshot", pages)
        digest = "a" * 64
        self.assertEqual(indexed_pages(connection, {"extraction_id": str(run_id), "extraction_sha256": digest}), pages)
        get_run.assert_called_once_with(connection, run_id)
        read.assert_called_once_with(run, digest)
