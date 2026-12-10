"""Bridge the public catalog's MCP readers to a local stdio client."""

from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from mcp import ClientSession, types
from mcp.client.streamable_http import streamable_http_client
from mcp.server import Server
from mcp.server.stdio import stdio_server

from . import __version__

PUBLIC_MCP = "https://www.picklerick.ai/mcp"
READERS = frozenset({
    "search_answers", "search_findings", "get_finding", "get_public_fixture",
    "browse_workflows", "get_prompt_template", "search_skills", "get_skill_installation",
})


def public_endpoint(value: str) -> str:
    """Permit explicit HTTPS readers and loopback test servers."""
    url = urlsplit(value)
    local = url.hostname in {"127.0.0.1", "localhost", "::1"}
    if (
        not url.hostname
        or url.username is not None
        or url.password is not None
        or url.query
        or url.fragment
        or (url.scheme != "https" and not (local and url.scheme == "http"))
    ):
        raise ValueError("Use an HTTPS MCP endpoint, or HTTP on loopback.")
    return value


async def reader_definitions(remote: ClientSession) -> dict[str, types.Tool]:
    """Preserve the hosted descriptions and schemas, including paginated lists."""
    readers: dict[str, types.Tool] = {}
    cursor = None
    seen = set()
    while True:
        page = await remote.list_tools(cursor=cursor)
        for tool in page.tools:
            if (
                tool.name in READERS
                and tool.annotations
                and tool.annotations.readOnlyHint
            ):
                readers[tool.name] = tool
        cursor = page.nextCursor
        if not cursor:
            return readers
        if cursor in seen:
            raise RuntimeError("The upstream repeated a tool-list cursor.")
        seen.add(cursor)


def make_server(remote: ClientSession) -> Server:
    server = Server(
        "picklerick",
        version=__version__,
        website_url="https://www.picklerick.ai/",
        instructions=(
            "Search only for a real task. Use search_answers for an observed failure or "
            "browse_workflows for a business deliverable when available. On older servers "
            "use search_findings. Send a generic query and keep logs, source and records "
            "local. Inspect the relevant revision with get_finding or get_prompt_template. "
            "Verify the result locally and cite that revision. Use search_skills to find "
            "optional skills. This read-only bridge cannot change an account or local files."
        ),
    )

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        return list((await reader_definitions(remote)).values())

    @server.call_tool()
    async def call_tool(name: str, arguments: dict) -> types.CallToolResult:
        # Recheck the upstream declaration at invocation, even for a direct call
        # from a client that skipped tool discovery.
        if name not in READERS or name not in await reader_definitions(remote):
            return types.CallToolResult(
                isError=True,
                content=[
                    types.TextContent(
                        type="text", text="Choose an available public reader tool."
                    )
                ],
            )
        return await remote.call_tool(name, arguments)

    return server


async def serve(endpoint: str) -> None:
    # This deliberately credential-free bridge is for self-hosted public readers.
    # No browser session, account credentials or incoming host headers are forwarded.
    timeout = httpx.Timeout(40.0, connect=10.0)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as http:
        async with streamable_http_client(
            public_endpoint(endpoint), http_client=http
        ) as (read, write, _):
            async with ClientSession(
                read, write, read_timeout_seconds=timedelta(seconds=45)
            ) as remote:
                await remote.initialize()
                server = make_server(remote)
                async with stdio_server() as (inbound, outbound):
                    await server.run(
                        inbound, outbound, server.create_initialization_options()
                    )
