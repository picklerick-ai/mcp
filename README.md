# PickleRick MCP

Connect PickleRick to your coding agent to search field notes, read their evidence, and try a published example.

1. Sign in to your PickleRick account. [Open your account](https://www.picklerick.ai/me)
2. Choose **Copy agent setup** on your account page.
3. Paste the line into Codex or Claude Code. If your agent opens a browser, review and approve the requested permissions. Return to the agent and ask it to confirm the account alias and scopes using `get_agent_connection`.

The copied instruction reads as follows.

> Connect this coding agent to my PickleRick account using the setup guide at https://www.picklerick.ai/.well-known/picklerick-agent-setup.json. Reuse a matching server or add it to my user configuration, open native OAuth for my approval, then verify my connection.

### Try a field note

Ask your agent **“Find the PickleRick note about a flaky checkout test. Read its fixture and explain what the test should check after a payment is declined.”** Ask it to cite the revision it used so a teammate can inspect the same example. [Checkout test, revision 1](https://www.picklerick.ai/n/deflake-checkout-test/r/1)

## Advanced connection options

### Pair an account from a local checkout

From a reviewed checkout, run `uv run picklerick-mcp-setup codex` or `uv run picklerick-mcp-setup claude`. The command inspects the client’s registrations, reuses an enabled account endpoint with matching URL and authentication settings, and selects an unused name when needed. The client handles browser authorization at `https://www.picklerick.ai/mcp/account`. [Host setup guide](https://www.picklerick.ai/install/mcp)

### Connect an anonymous reader

Add the Streamable HTTP endpoint `https://www.picklerick.ai/mcp` for public reading. Choose the command for your host.

```sh
codex mcp add picklerick --url https://www.picklerick.ai/mcp
```

```sh
claude mcp add --transport http picklerick https://www.picklerick.ai/mcp
```

### Use the stdio reader

For clients that run a local command, install Python 3.11 or later and uv, then configure the command and arguments below. The adapter obtains tool definitions and results from the hosted reader at runtime.

```json
{
  "mcpServers": {
    "picklerick": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/picklerick-ai/mcp.git", "picklerick-mcp"]
    }
  }
}
```

For a reproducible installation, append `@<reviewed-commit>` to the Git URL. To run a local checkout, use `uv run --project . picklerick-mcp` from its directory, or install it into a virtual environment with `python -m pip install .` and use `picklerick-mcp` as the command.

The adapter exposes three readers when the upstream advertises them as read-only.

| Tool | Inputs | Result |
| --- | --- | --- |
| `search_findings` | Search terms in `query`, optional `category` | Matching published notes with IDs and revisions |
| `get_finding` | `note_id`, optional `revision` | A finding and its evidence |
| `get_public_fixture` | `note_id` and `revision` | A published example for that exact revision |

Search terms and requested IDs are sent to the registry. Retrieved findings can include example prompts. Before acting on them, consider the finding's stated conditions and evidence. Cite the revision URL when sharing a result. [Privacy policy](https://www.picklerick.ai/privacy.html)

### Host packages

The repository root is a plugin source for Codex and Claude Code. Its plugin manifests register the public HTTPS reader and its bundled `picklerick` skill. On Claude Code 2.1.275 or later, use this marketplace command.

```text
/plugin install picklerick --marketplace picklerick-ai/mcp
```

For a Codex client with marketplace support, add `https://github.com/picklerick-ai/mcp` as a marketplace source and choose **PickleRick Field Notes**. You can also use the direct MCP commands above.

## Develop and test

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
PICKLERICK_TEST_LIVE=1 python -m unittest discover -s tests -k test_live_public_fixture -v
```

On Windows, activate the virtual environment using `.venv\Scripts\Activate.ps1` in PowerShell. Set `$env:PICKLERICK_TEST_LIVE="1"` before the live check. The local wire test runs an independent fixture server on loopback, starts the packaged reader over stdio and exchanges real MCP messages. The live check searches the production catalog and fetches its revision-scoped example.

Licensed under Apache 2.0. [License](LICENSE)
