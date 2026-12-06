# Contributing

This repository contains the PickleRick MCP plugin, skill, host setup helper and read-only stdio bridge. For catalog suggestions, connect your agent to PickleRick and approve a draft for review.

Use a feature branch or fork and open a pull request against `main`. Describe the user-visible change and include a small regression test for changes to host setup, permission handling or protocol behavior. Use synthetic data in examples and fixtures.

From the repository root, install the checkout in a Python 3.11 or newer virtual environment and run the tests.

```sh
python -m pip install -e .
python -m unittest discover -s tests -v
```

The default suite uses a disposable loopback server. To also check the public service’s sign-in challenge, set `PICKLERICK_TEST_LIVE=1`. Open regular bugs and feature requests in [GitHub Issues](https://github.com/picklerick-ai/mcp/issues). Use [private security reporting](SECURITY.md) for suspected vulnerabilities.
