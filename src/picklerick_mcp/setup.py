"""Register the hosted account endpoint with a native MCP client."""

import argparse
from dataclasses import dataclass
import json
import re
import subprocess
from urllib.parse import urlsplit

ENDPOINT = "https://www.picklerick.ai/mcp/account"
DEFAULT_NAME = "picklerick-account"
SAFE_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.:-]*")


def matches_endpoint(value: str) -> bool:
    """An equivalent HTTPS authority and one optional trailing slash are supported."""
    if not isinstance(value, str) or any(c in value for c in "?#\r\n\t"):
        return False
    try:
        url = urlsplit(value)
        return (
            url.scheme == "https"
            and url.hostname == "www.picklerick.ai"
            and url.port in (None, 443)
            and url.username is None
            and url.password is None
            and url.path.removesuffix("/") == "/mcp/account"
        )
    except ValueError:
        return False


@dataclass(frozen=True)
class Inventory:
    names: set[str]
    # A usable registration maps to whether the client reports successful auth.
    matches: dict[str, bool]


def codex_inventory(raw: str) -> Inventory:
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("Unrecognized Codex inventory.")
    names, matches = set(), {}
    for row in rows:
        name, transport = row["name"], row["transport"]
        if not isinstance(name, str) or not isinstance(transport, dict):
            raise ValueError("Incomplete Codex inventory.")
        names.add(name)
        if (
            SAFE_NAME.fullmatch(name)
            and row.get("enabled") is True
            and row.get("auth_status") != "bearer_token"
            and transport.get("type") == "streamable_http"
            and matches_endpoint(transport.get("url"))
            and not any(
                transport.get(k)
                for k in (
                    "bearer_token_env_var",
                    "http_headers",
                    "env_http_headers",
                    "http_headers_helper",
                    "oauth_client_id",
                )
            )
        ):
            matches[name] = row.get("auth_status") == "o_auth"
    return Inventory(names, matches)


def claude_inventory(raw: str, inspect) -> Inventory:
    names, matches = set(), {}
    if raw.strip().startswith("No MCP servers configured"):
        return Inventory(names, matches)
    for line in raw.splitlines():
        if not line.strip() or line.startswith("Checking MCP server health"):
            continue
        row = re.fullmatch(r"(\S+):\s+(.+)", line.strip())
        if not row:
            raise ValueError("Unrecognized Claude inventory.")
        name, description = row.groups()
        names.add(name)
        http = re.match(r"(\S+) \(HTTP\) - (.*)", description)
        if not SAFE_NAME.fullmatch(name) or not http or not matches_endpoint(http[1]):
            continue
        detail = inspect(name)
        url = re.search(r"^  URL: (\S+)\s*$", detail, re.MULTILINE)
        if not url or not matches_endpoint(url[1]) or "  Type: http\n" not in detail:
            continue
        if re.search(
            r"^  (Headers|Headers helper|Headers Helper|OAuth Client ID):",
            detail,
            re.MULTILINE | re.IGNORECASE,
        ):
            continue
        status = http[2].casefold()
        if "pending approval" in status or "disabled" in status:
            continue
        matches[name] = bool(re.match(r"[^\w]*connected\b", status))
    if not names:
        raise ValueError("Incomplete Claude inventory.")
    return Inventory(names, matches)


def select_registration(inventory: Inventory) -> tuple[str, bool, bool]:
    if inventory.matches:
        name = min(
            inventory.matches,
            key=lambda n: (not inventory.matches[n], n != DEFAULT_NAME, n),
        )
        return name, False, inventory.matches[name]
    name, suffix = DEFAULT_NAME, 2
    while name in inventory.names:
        name = f"{DEFAULT_NAME}-{suffix}"
        suffix += 1
    return name, True, False


def read_command(args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=90)
    if result.returncode:
        raise RuntimeError("The client could not read its MCP registrations.")
    return result.stdout


def pair(host: str, read=read_command, run=subprocess.run) -> str:
    if host == "codex":
        inventory = codex_inventory(read(["codex", "mcp", "list", "--json"]))
    elif host == "claude":
        inventory = claude_inventory(
            read(["claude", "mcp", "list"]),
            lambda name: read(["claude", "mcp", "get", name]),
        )
    else:
        raise ValueError("Choose codex or claude.")
    name, create, connected = select_registration(inventory)
    if create:
        if host == "codex":
            add = [host, "mcp", "add", name, "--url", ENDPOINT]
        else:
            add = [
                host,
                "mcp",
                "add",
                "--scope",
                "user",
                "--transport",
                "http",
                name,
                ENDPOINT,
            ]
        run(add, check=True)
        if host == "codex":
            # Adding an OAuth-capable server can complete browser login immediately.
            after = codex_inventory(read(["codex", "mcp", "list", "--json"]))
            if name not in after.matches:
                raise RuntimeError(
                    "The client did not confirm the new account registration."
                )
            connected = after.matches[name]
    if not connected:
        run([host, "mcp", "login", name], check=True)
    return name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host", choices=["codex", "claude"])
    args = parser.parse_args()
    try:
        name = pair(args.host)
    except (
        OSError,
        subprocess.SubprocessError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
    ):
        parser.exit(
            1,
            "Setup could not finish. Check your client's MCP inventory and login status.\n",
        )
    print(
        f"Ask {args.host} to call get_agent_connection on {name}. "
        "Check for a connected account with catalog:read. "
        "Reload the session if the tool is unavailable."
    )
