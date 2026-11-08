import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from corpus.review import notification_evidence


class NotificationEvidenceTest(unittest.TestCase):
    def test_proposal_points_to_exact_text_on_physical_page(self):
        run = {"id": uuid4(), "sha256": "a" * 64, "method": "native", "status": "ready"}
        text = "No. F. 1-1/2020(DEB-I). In exercise of the powers"
        document = {"pages": [{"page": 56, "label": "Gazette", "text": text}]}
        with TemporaryDirectory() as temporary:
            directory = Path(temporary)
            (directory / f"{run['id']}.json").write_text(json.dumps(document), encoding="utf-8")
            with patch("corpus.review.artifact_directory", return_value=directory):
                evidence = notification_evidence(run)

        self.assertEqual(evidence.page, 56)
        self.assertEqual(evidence.value, "1-1/2020(DEB-I)")
        self.assertEqual(text[evidence.start:evidence.end], evidence.value)

    def test_failed_run_has_no_proposal(self):
        self.assertIsNone(notification_evidence({"method": "native", "status": "failed"}))
