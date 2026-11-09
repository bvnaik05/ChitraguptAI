import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.mcpserver.exceptions import ToolError

from corpus.api import app
from corpus.local_service import LocalServiceHTTPError
from corpus.mcp_server import server


class McpProtocolTest(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_discovers_typed_read_tools(self):
        params = StdioServerParameters(command=sys.executable, args=["-m", "corpus.mcp_server"])
        async with stdio_client(params) as (read, write), ClientSession(read, write) as client:
            await client.initialize()
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            self.assertEqual(tools.keys(), {
                "search_documents", "get_document_metadata", "get_document_lineage",
                "compare_provisions", "ask_policy_question",
            })
            self.assertTrue(all(tool.annotations.read_only_hint for tool in tools.values()))
            self.assertEqual(tools["search_documents"].input_schema["properties"]["limit"]["maximum"], 20)

    async def test_search_uses_the_same_api_and_enforces_input_limits(self):
        with patch("corpus.mcp_server.request_json", return_value=[]) as request:
            result = await server.call_tool("search_documents", {"query": "rules & audits"})
            self.assertFalse(result.is_error)
            self.assertEqual(result.structured_content["passages"], [])
            request.assert_called_once_with(
                8000, "/search?q=rules+%26+audits&limit=5&stage=bm25", "GET", None, timeout=25,
            )
            with self.assertRaises(ToolError):
                await server.call_tool("search_documents", {"query": "audit", "limit": 21})
            self.assertEqual(request.call_count, 1)

    async def test_lineage_preserves_the_api_evidence_gap(self):
        gap = {
            "status": "evidence_gap", "edition_id": "ugc-odl-online-2024", "source": None,
            "changes": [], "gaps": ["A reviewed source is unavailable."],
        }
        with patch("corpus.mcp_server.request_json", return_value=gap) as request:
            result = await server.call_tool("get_document_lineage", {"edition_id": gap["edition_id"]})
        self.assertEqual(result.structured_content, gap)
        request.assert_called_once_with(
            8000, "/lineage/editions/ugc-odl-online-2024/impact", "GET", None, timeout=25,
        )

    async def test_question_keeps_the_requested_scope_and_answer_status(self):
        with patch("corpus.mcp_server.request_json", return_value={
            "status": "evidence_gap", "detail": "Outside the 2020 edition.", "basis": "scope",
        }) as request:
            result = await server.call_tool("ask_policy_question", {
                "question": "What changed?", "edition_id": "ugc-odl-online-2024", "academic_year": 2024,
            })
        self.assertEqual(result.structured_content["academic_year"], 2024)
        self.assertEqual(result.structured_content["answer"]["status"], "evidence_gap")
        request.assert_called_once_with(8000, "/answer", "POST", {
            "question": "What changed?", "edition_id": "ugc-odl-online-2024", "academic_year": 2024,
        }, timeout=25)

    async def test_private_and_unknown_ids_have_the_same_public_mcp_error(self):
        client = TestClient(app)

        def request(port, path, method, body, **_options):
            response = client.request(method, path, json=body)
            if not response.is_success:
                raise LocalServiceHTTPError(port, response.status_code)
            return response.json()

        with patch("corpus.mcp_server.request_json", side_effect=request):
            for tool in ("get_document_metadata", "get_document_lineage"):
                for edition_id in ("synthetic-admissions-workspace", "missing-edition"):
                    with self.assertRaisesRegex(ToolError, f"^Error executing tool {tool}: Public evidence not found\\.$"):
                        await server.call_tool(tool, {"edition_id": edition_id})
