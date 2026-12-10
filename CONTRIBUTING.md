# Contributing

This repository contains the PickleRick MCP plugin, skill, host setup helper and read-only stdio bridge. For catalog suggestions, connect your agent to PickleRick and approve a draft for review.

Use a feature branch or fork and open a pull request against `main`. Describe the user-visible change and include a small regression test for changes to host setup, permission handling or protocol behavior. Use synthetic data in examples and fixtures.

From the repository root, install the checkout in a Python 3.11 or newer virtual environment and run the tests.

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

The default suite uses a disposable loopback server. To also check the public service’s sign-in challenge, set `PICKLERICK_TEST_LIVE=1`. Open regular bugs and feature requests in [GitHub Issues](https://github.com/picklerick-ai/mcp/issues). Use [private security reporting](SECURITY.md) for suspected vulnerabilities.

## Distribution checks

The hosted service uses OAuth at `https://www.picklerick.ai/mcp/account`. The [official MCP Registry](https://modelcontextprotocol.io/registry/remote-servers) entry in `server.json` describes that remote endpoint. Use `mcp-publisher validate` from this directory to check it with the Registry. Keep its version aligned with both host manifests, `plugin.json`, the Python package and the release tag. Use [the organization’s GitHub Actions OIDC identity](https://modelcontextprotocol.io/registry/github-actions) for an approved registry release.

Run `python scripts/package_marketplace.py` to build the portable plugin in `dist/`. The ZIP contains the Agent Plugins manifests, one skill, its local icon and the license. Installations from the GitHub repository also include the native Claude Code and Codex manifests. Test an ordinary task after sign-in and verify that connecting alone generates no search or assessment.

For an [OpenAI directory submission](https://developers.openai.com/plugins/deploy/submission), first verify the public terms page, domain, exact OAuth redirect and reviewer access. Pass the real terms URL with `--openai-terms-url` to build a separate Codex-format ZIP. It adds the public OAuth registration settings required for review. Enter private review details only in the publisher dashboard.

### Claude releases

The GitHub marketplace serves the connected Claude Code plugin from `plugins/claude-code`. Keep its server configuration and skill aligned with the public MCP release. The Claude directory tracks a separate `claude-vX.Y.Z` tag and reads only `plugins/claude`. That package contains offline Markdown guides. Keep it free of hooks, remote configuration, downloads and executable helpers. Validate both plugin folders and the top-level marketplace with `claude plugin validate --strict` before submitting a version. Check each package’s actual data handling in the publisher dashboard.
