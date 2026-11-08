import json
import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from corpus.extract import NativeEvidenceUnavailable
from corpus.review import notification_evidence


class NotificationEvidenceTest(unittest.TestCase):
    def test_proposal_points_to_exact_text_on_physical_page(self):
        run = {"id": uuid4(), "sha256": "a" * 64, "method": "native", "status": "ready"}
        text = "No. F. 1-1/2020(DEB-I). In exercise of the powers"
        document = {"pages": [{"page": page, "text": text if page == 56 else ""} for page in range(1, 57)]}
        snapshot = json.dumps(document).encode()
        run.update(page_count=56, snapshot_sha256=sha256(snapshot).hexdigest())
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / f"{run['id']}.json").write_bytes(snapshot)
            with patch("corpus.extract.artifact_directory", return_value=directory):
                evidence = notification_evidence(run)

        self.assertEqual(evidence.page, 56)
        self.assertEqual(evidence.value, "1-1/2020(DEB-I)")
        self.assertEqual(text[evidence.start:evidence.end], evidence.value)

    def test_failed_run_has_no_proposal(self):
        self.assertIsNone(notification_evidence({"method": "native", "status": "failed"}))

    def test_missing_extraction_has_a_visible_evidence_error(self):
        run = {"id": uuid4(), "sha256": "a" * 64, "method": "native", "status": "ready"}
        with TemporaryDirectory() as temporary:
            with patch("corpus.extract.artifact_directory", return_value=Path(temporary)):
                with self.assertRaises(NativeEvidenceUnavailable):
                    notification_evidence(run)
