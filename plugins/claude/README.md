# PickleRick for Claude

Three offline debugging guides help you turn a bug report into a repeatable regression check. Each guide explains the likely failure, gives a small counterexample and shows how to tell whether a fix works.

Try one of these requests in Claude.

- “Our payment webhook sometimes adds a credit twice. How do I check rollback and replay?”
- “The next page loses orders that share a timestamp. Give me a failing example.”
- “An old search shows an error after the latest search succeeds. How do I reproduce the race?”

If Claude picks a different guide, name the symptom in your request. The package contains Markdown guides and a local icon. It runs no scripts, calls no services and sends no information to PickleRick. It requires no account. Your normal Claude data controls still apply.

For help, use [GitHub Issues](https://github.com/picklerick-ai/mcp/issues) with a made-up example. Report sensitive concerns through [private reporting](https://github.com/picklerick-ai/mcp/security/advisories/new).
