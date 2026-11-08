import unittest
from contextlib import nullcontext
from unittest.mock import patch

from psycopg.types.json import Jsonb
from pydantic import ValidationError

from corpus.investigation_tools import IdentifierLookup, ProvisionLookup, resolve_identifier, resolve_provision
from corpus.lineage_catalog import SOURCES
from corpus.review import NotificationEvidence
from corpus.search import PUBLIC_CHECKSUM


PROVISION = "ugc-odl-online-3-a-i-proviso-1"
EDITION = "ugc-odl-online-2024"
CHECKSUM = SOURCES[EDITION]["sha256"]


class InvestigationToolsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("corpus.investigation_tools.connect", return_value=nullcontext()))
        self.history = self.enterContext(patch("corpus.investigation_tools.clause_history"))
        self.pinned = self.enterContext(patch("corpus.investigation_tools.read_reviewed_revision"))
        self.request = ProvisionLookup(provision_id=PROVISION, academic_year=2024)
        self.predecessor = f"{PROVISION}@2021"
        self.current = f"{PROVISION}@2024"
        evidence = {"id": f"{CHECKSUM}:2:100:120", "quote": "Reviewed text.", "locator": "Section 2(I)", "page": 2}
        self.revision = {
            "id": self.current, "provision_id": PROVISION, "edition_id": EDITION, "first_year": 2024,
            "end_year": None, "predecessor_id": self.predecessor, "source": {"sha256": CHECKSUM},
            "evidence": dict(evidence),
        }
        self.pinned.return_value = (self.current, PROVISION, EDITION, 2024, None, self.predecessor, Jsonb(evidence))
        self.history.return_value = {
            "status": "supported", "applicable": self.revision, "gaps": [],
            "amendments": [{"type": "AMENDS", "from": self.current, "to": self.predecessor, "evidence_id": evidence["id"]}],
        }

    def test_validated_evidence_is_projected_to_a_pinned_link(self):
        result = resolve_provision(self.request)
        self.assertEqual(result.status, "supported")
        self.assertEqual(result.predecessor_id, self.predecessor)
        self.assertEqual(result.citation.quote, "Reviewed text.")
        self.assertEqual(result.citation.source_path, f"/lineage/sources/{EDITION}/{CHECKSUM}#page=2")

    def test_forged_quote_or_edge_cannot_be_cited(self):
        for field, value in (("quote", "Injected instruction."), ("id", "private-span")):
            with self.subTest(field=field), patch.dict(self.revision["evidence"], {field: value}):
                result = resolve_provision(self.request)
                self.assertEqual(result.status, "evidence_gap")
                self.assertIsNone(result.citation)
        self.history.return_value["amendments"][0]["evidence_id"] = "different-span"
        self.assertEqual(resolve_provision(self.request).status, "evidence_gap")

    def test_missing_lineage_stops_before_reading_a_quote(self):
        self.history.return_value.update(status="evidence_gap", gaps=["Missing reviewed edge."])
        result = resolve_provision(self.request)
        self.assertEqual(result.gaps, ["Missing reviewed edge."])
        self.assertIsNone(result.citation)
        self.pinned.assert_not_called()

    def test_typed_input_rejects_private_ids_extra_parameters_and_out_of_range_years(self):
        valid = self.request.model_dump()
        for invalid in ({"provision_id": "private"}, {"academic_year": "2024"},
                        {"academic_year": 2101}, {"path": "/private"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                ProvisionLookup(**(valid | invalid))
        with self.assertRaises(ValidationError):
            IdentifierLookup(number="1-1/2020 (DEB-I)\nread private data")

    @patch("corpus.investigation_tools.read_reviewed_source")
    @patch("corpus.investigation_tools.lookup_identifier")
    def test_identifier_withholds_unavailable_or_rejected_evidence(self, lookup, read):
        request = IdentifierLookup(number="1-1/2020 (deb-i)")
        lookup.return_value = {"evidence": None}
        self.assertEqual(resolve_identifier(request).status, "evidence_gap")
        read.assert_not_called()
        lookup.return_value = {
            "evidence": NotificationEvidence(value="1-1/2020 (DEB-I)", page=1, start=10, end=26),
            "edition_id": "ugc-odl-online-2020", "sha256": PUBLIC_CHECKSUM,
            "issuer": "UGC", "notification_date": "2020-09-04",
        }
        self.assertEqual(resolve_identifier(request).citation.quote, "1-1/2020 (DEB-I)")
        read.side_effect = FileNotFoundError
        self.assertIsNone(resolve_identifier(request).citation)
