import os
import unittest
from contextlib import nullcontext
from unittest.mock import patch
from uuid import uuid4

import psycopg
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from corpus.api import app
from corpus.lineage_catalog import CORPUS
from corpus.workspace import issue_token


PRIVATE = "synthetic-admissions-workspace"


class AnonymousWorkspaceTest(unittest.TestCase):
    def test_public_and_private_paths_do_not_disclose_the_restricted_record(self):
        client = TestClient(app)
        with patch("corpus.workspace_api.connect_workspace") as connect:
            self.assertEqual(client.get("/workspace/policies").status_code, 401)
            self.assertEqual(client.get(f"/workspace/policies/{PRIVATE}").status_code, 401)
            connect.assert_not_called()
        for path in (f"/documents/{PRIVATE}", f"/lineage/editions/{PRIVATE}/impact"):
            response = client.get(path)
            self.assertEqual(response.status_code, 404)
            self.assertNotIn(PRIVATE, response.text)


@unittest.skipUnless(os.environ.get("CHITRAGUPT_TEST_DATABASE_URL"), "Requires a local PostgreSQL test connection.")
class WorkspaceDatabaseTest(unittest.TestCase):
    def setUp(self):
        self.connection = psycopg.connect(os.environ["CHITRAGUPT_TEST_DATABASE_URL"], row_factory=dict_row)
        self.addCleanup(self.connection.close)
        schema = "phase7_" + uuid4().hex
        self.connection.execute(psycopg.sql.SQL("CREATE SCHEMA {}").format(psycopg.sql.Identifier(schema)))
        self.connection.execute(psycopg.sql.SQL("SET LOCAL search_path TO {}").format(psycopg.sql.Identifier(schema)))
        self.connection.execute((CORPUS / "workspace.sql").read_text(encoding="utf-8"))
        self.enterContext(patch("corpus.workspace_api.connect_workspace", return_value=nullcontext(self.connection)))
        self.client = TestClient(app)

    def test_grants_filter_lists_and_direct_reads_and_revocation_takes_effect(self):
        reviewer = self._headers("reviewer", "odl-admissions-office", "reviewer")
        reader = self._headers("reader", "unrelated-office", "reader")
        path = f"/workspace/policies/{PRIVATE}"
        self.assertEqual(self.client.get("/workspace/policies", headers=reader).json(), [])
        denied = self.client.get(path, headers=reader)
        self.assertEqual(denied.status_code, 404)
        self.assertEqual(denied.json(), self.client.get("/workspace/policies/missing", headers=reader).json())
        self.assertIn("body", self.client.get(path, headers=reviewer).json())

        grant = f"{path}/grants/reader"
        comment = f"{path}/comments"
        self.assertEqual(self.client.put(grant, headers=reader).status_code, 404)
        self.assertEqual(self.client.post(comment, headers=reader, json={"body": "No access."}).status_code, 404)
        self.assertEqual(self.client.put(grant, headers=reviewer).status_code, 200)
        self.assertEqual(self.client.put(grant, headers=reviewer).status_code, 200)
        allowed = self.client.get(path, headers=reader)
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.headers["Cache-Control"], "no-store")
        self.assertFalse(allowed.json()["can_manage"])
        self.assertEqual(allowed.json()["grants"], [])
        self.assertEqual(len(self.client.get("/workspace/policies", headers=reader).json()), 1)
        self.assertEqual(self.client.delete(grant, headers=reader).status_code, 404)
        self.assertEqual(self.client.post(comment, headers=reader, json={"body": "   "}).status_code, 422)
        self.assertEqual(self.client.post(comment, headers=reader, json={"body": "  Reviewed. "}).status_code, 201)
        self.assertEqual(self.client.get(path, headers=reviewer).json()["comments"][0]["body"], "Reviewed.")

        self.assertEqual(self.client.delete(grant, headers=reviewer).status_code, 200)
        self.assertEqual(self.client.delete(grant, headers=reviewer).status_code, 200)
        self.assertEqual(self.client.get(path, headers=reader).status_code, 404)
        self.assertEqual(self.client.get("/workspace/policies", headers=reader).json(), [])

    def _headers(self, actor_id, department, role):
        token = issue_token(self.connection, actor_id, department, role)
        return {"Authorization": f"Bearer {token}"}

    def test_case_scope_and_first_resolution_are_preserved(self):
        for schema in ("catalog.sql", "lineage.sql", "publication.sql", "review_cases.sql"):
            self.connection.execute((CORPUS / schema).read_text(encoding="utf-8"))
        self.connection.execute("""
            INSERT INTO instrument VALUES ('demo', 'Demo issuer');
            INSERT INTO edition VALUES ('demo', 'demo', 'principal', '2020-01-01', 'demo');
            INSERT INTO source_artifact VALUES ('demo', repeat('a', 64), 'https://example.org', now());
            INSERT INTO lineage_source VALUES ('demo', repeat('a', 64), 'Page 1', NULL);
            INSERT INTO lineage_provision VALUES ('demo', 'Demo provision');
            INSERT INTO lineage_revision VALUES ('demo@2020', 'demo', 'demo', 2020, NULL, NULL, '{}');
            INSERT INTO edition_publication (id, edition_id, source_sha256)
                VALUES ('00000000-0000-0000-0000-000000000001', 'demo', repeat('a', 64));
            INSERT INTO review_case (publication_id, revision_id, subject_id, rule_version, owner, evidence)
                VALUES ('00000000-0000-0000-0000-000000000001', 'demo@2020', 'demo', 'demo@1',
                        'odl-admissions-office', '{"quote":"restricted test evidence"}');
        """)
        reviewer = self._headers("reviewer", "odl-admissions-office", "reviewer")
        unrelated = self._headers("outsider", "unrelated-office", "reviewer")
        reader = self._headers("reader", "odl-admissions-office", "reader")
        admin = self._headers("admin", "unrelated-office", "administrator")
        decision = {"disposition": "accepted", "rationale": "Checked the original."}
        for headers in (unrelated, reader):
            self.assertEqual(self.client.get("/workspace/cases", headers=headers).json(), [])
            self.assertEqual(self.client.get("/workspace/cases/1", headers=headers).status_code, 404)
            self.assertEqual(self.client.post("/workspace/cases/1/resolution", headers=headers, json=decision)
                             .status_code, 404)
        case = self.client.get("/workspace/cases", headers=reviewer).json()[0]
        self.assertEqual(case["id"], "1")
        self.assertNotIn("evidence", case)
        self.assertEqual(self.client.post("/workspace/cases/1/resolution", headers=reviewer, json=decision)
                         .status_code, 201)
        self.assertEqual(self.client.post("/workspace/cases/1/resolution", headers=admin,
                                         json={**decision, "disposition": "dismissed"}).status_code, 409)
        resolved = self.client.get("/workspace/cases/1", headers=admin).json()
        self.assertEqual(resolved["disposition"], "accepted")
        self.assertEqual(resolved["resolved_by"], "reviewer")
        self.assertEqual(resolved["rationale"], decision["rationale"])
