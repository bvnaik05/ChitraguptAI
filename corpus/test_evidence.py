import unittest

from corpus.evidence import evidence_packet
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
