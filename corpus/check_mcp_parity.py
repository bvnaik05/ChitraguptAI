import asyncio
import json
import sys
from urllib.parse import urlencode

from anyio import to_thread
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from corpus.local_service import request_json
from corpus.mcp_server import API_PORT


EDITION = "ugc-odl-online-2024"
PROVISION = "ugc-odl-online-3-a-i-proviso-1"
QUESTION = "How often must recognized institutions undergo a third-party academic audit?"


async def check_parity():
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "corpus.mcp_server"],
        env={"CHITRAGUPT_MCP_API_PORT": str(API_PORT)},
    )
    async with asyncio.timeout(180), stdio_client(params) as (read, write), ClientSession(read, write) as client:
        await client.initialize()
        checks = {}

        query = "academic audit"
        search = await _match(
            client, "search_documents", {"query": query},
            f"/search?{urlencode({'q': query})}", field="passages",
        )
        if not search or not all(hit["page_url"].startswith("/artifacts/") for hit in search):
            raise RuntimeError("Search did not return pinned public passages.")
        checks["search_documents"] = len(search)

        metadata = await _match(client, "get_document_metadata", {"edition_id": EDITION}, f"/documents/{EDITION}")
        if metadata["review_status"] != "reviewed":
            raise RuntimeError("The 2024 source is not reviewed.")
        checks["get_document_metadata"] = metadata["review_status"]

        lineage = await _match(
            client, "get_document_lineage", {"edition_id": EDITION}, f"/lineage/editions/{EDITION}/impact",
        )
        if lineage["status"] != "supported" or len(lineage["changes"]) != 3:
            raise RuntimeError("The live graph did not verify the three 2024 replacements.")
        checks["get_document_lineage"] = len(lineage["changes"])

        scopes = {
            "left": {"provision_id": PROVISION, "academic_year": 2021},
            "right": {"provision_id": PROVISION, "academic_year": 2024},
        }
        comparison = await _match(client, "compare_provisions", scopes, "/lineage/compare", method="POST")
        if comparison["disposition"] != "succession" or any(
            not comparison[side]["evidence"]["citation"] for side in ("left", "right")
        ):
            raise RuntimeError("Comparison did not verify both revisions.")
        checks["compare_provisions"] = comparison["disposition"]

        answer = await _match(
            client, "ask_policy_question", {"question": QUESTION}, "/answer", method="POST", field="answer",
        )
        if answer["status"] != "supported" or not answer["citations"]:
            raise RuntimeError("The reviewed audit question did not return its citation.")
        checks["ask_policy_question"] = answer["status"]

        for tool in ("get_document_metadata", "get_document_lineage"):
            results = [
                await client.call_tool(tool, {"edition_id": edition})
                for edition in ("synthetic-admissions-workspace", "missing-edition")
            ]
            if any(not result.is_error for result in results) or results[0].content != results[1].content:
                raise RuntimeError(f"{tool} did not deny restricted and unknown IDs in the same way.")
        checks["denial"] = "restricted and unknown IDs match"
        return checks


async def _match(client, tool, arguments, path, *, method="GET", field=None):
    result = await client.call_tool(tool, arguments)
    if result.is_error or result.structured_content is None:
        raise RuntimeError(f"{tool} did not return a successful result.")
    expected = await to_thread.run_sync(
        request_json, API_PORT, path, method, arguments if method == "POST" else None, 40,
    )
    actual = result.structured_content if field is None else result.structured_content[field]
    if actual != expected:
        raise RuntimeError(f"{tool} did not match the browser API payload.")
    return actual


if __name__ == "__main__":
    print(json.dumps(asyncio.run(check_parity()), indent=2))
