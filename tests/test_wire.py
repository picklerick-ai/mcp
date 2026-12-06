"""Run a real SDK client and subprocess adapter against a loopback MCP fixture."""

import asyncio
from contextlib import asynccontextmanager
import json
import os
from pathlib import Path
import socket
import sys
import unittest

import uvicorn
from pydantic import BaseModel
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP

import picklerick_mcp
from picklerick_mcp.adapter import PUBLIC_MCP, READERS, public_endpoint

SOURCE = Path(picklerick_mcp.__file__).resolve().parents[1]


def payload(result):
    if result.isError:
        raise AssertionError("The reader returned an MCP tool error.")
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(
        next(block.text for block in result.content if block.type == "text")
    )


class Sample(BaseModel):
    sample: str
    revision: int


@asynccontextmanager
async def reader(url: str):
    command = StdioServerParameters(
        command=sys.executable,
        args=["-m", "picklerick_mcp", "--url", url],
        env={"PYTHONPATH": str(SOURCE), "PYTHONDONTWRITEBYTECODE": "1"},
    )
    async with stdio_client(command) as (incoming, outgoing):
        async with ClientSession(incoming, outgoing) as client:
            hello = await client.initialize()
            assert hello.serverInfo.name == "picklerick"
            yield client


class WireTests(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_protocol_round_trip(self):
        fixture = FastMCP("test-upstream", stateless_http=True, json_response=True)
        calls = []
        read_only = types.ToolAnnotations(readOnlyHint=True)

        @fixture.tool(annotations=read_only)
        def search_findings(query: str) -> dict:
            calls.append(("search", query))
            return {"notes": [{"id": "sample-entry", "revision": 7}]}

        @fixture.tool(annotations=read_only)
        def get_public_fixture(note_id: str, revision: int) -> Sample:
            calls.append(("fixture", note_id, revision))
            return Sample(sample="00071", revision=revision)

        @fixture.tool(annotations=types.ToolAnnotations(readOnlyHint=False))
        def get_finding(note_id: str) -> str:
            calls.append(("unexpected", note_id))
            return "not a reader in this fixture"

        @fixture.tool(annotations=read_only)
        def unlisted_reader() -> bool:
            calls.append(("unexpected",))
            return True

        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            server = uvicorn.Server(
                uvicorn.Config(fixture.streamable_http_app(), log_level="error")
            )
            task = asyncio.create_task(server.serve(sockets=[listener]))
            try:
                async with asyncio.timeout(8):
                    while not server.started:
                        if task.done():
                            await task
                        await asyncio.sleep(0.02)
                async with reader(f"http://127.0.0.1:{port}/mcp") as client:
                    catalog = await client.list_tools()
                    self.assertEqual(
                        {tool.name for tool in catalog.tools},
                        {"search_findings", "get_public_fixture"},
                    )
                    schema = next(
                        tool
                        for tool in catalog.tools
                        if tool.name == "get_public_fixture"
                    )
                    self.assertEqual(
                        set(schema.inputSchema["required"]), {"note_id", "revision"}
                    )
                    found = await client.call_tool(
                        "search_findings", {"query": "sample"}
                    )
                    note = payload(found)["notes"][0]
                    result = await client.call_tool(
                        "get_public_fixture",
                        {"note_id": note["id"], "revision": note["revision"]},
                    )
                    self.assertFalse(result.isError)
                    self.assertEqual(
                        result.structuredContent, {"sample": "00071", "revision": 7}
                    )
                    self.assertTrue(
                        (await client.call_tool("unlisted_reader", {})).isError
                    )
                    self.assertTrue(
                        (
                            await client.call_tool(
                                "get_finding", {"note_id": "sample-entry"}
                            )
                        ).isError
                    )
                self.assertEqual(
                    calls, [("search", "sample"), ("fixture", "sample-entry", 7)]
                )
            finally:
                server.should_exit = True
                await task

    def test_endpoint_validation(self):
        for value in (
            "http://public.example/mcp",
            "https://a:b@public.example/mcp",
            "https://public.example/mcp?token=bad",
        ):
            with self.subTest(value=value), self.assertRaises(ValueError):
                public_endpoint(value)
        self.assertEqual(public_endpoint(PUBLIC_MCP), PUBLIC_MCP)

    @unittest.skipUnless(
        os.getenv("PICKLERICK_TEST_LIVE") == "1",
        "set PICKLERICK_TEST_LIVE=1 to query the hosted reader",
    )
    async def test_live_public_fixture(self):
        async with reader(PUBLIC_MCP) as client:
            listing = await client.list_tools()
            self.assertEqual({tool.name for tool in listing.tools}, READERS)
            search = await client.call_tool(
                "search_findings", {"query": "leading zeros"}
            )
            self.assertFalse(search.isError)
            note = next(
                n
                for n in payload(search)["notes"]
                if n["slug"] == "preserve-leading-zeros"
            )
            fixture = await client.call_tool(
                "get_public_fixture",
                {"note_id": note["id"], "revision": note["revision"]},
            )
            self.assertFalse(fixture.isError)
            rendered = fixture.model_dump_json()
            self.assertIn("00142", rendered)
            self.assertIn("A07", rendered)


if __name__ == "__main__":
    unittest.main()
