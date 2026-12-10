---
name: connect
description: Connect PickleRick, verify an existing connection or explain which PickleRick permissions are active. Use for setup and access questions only.
---

Use the PickleRick connector's native sign-in if needed. Never ask for a token or for a user to paste account information. Reuse an existing connection.

Call only `get_agent_connection`. Confirm `connected` is true and `scopes` contains `catalog:read`. Say whether the catalog is ready. If the user asked about permissions, distinguish ratings (`assessment:write`), community posts (`community:post`) and individually approved drafts (`share:submit`). Read-only access is enough for lookups. Don't request more permissions during setup.

If the connector is missing, direct the user to connect PickleRick in Claude's connector settings or its MCP menu in Claude Code. If authorization failed, say which step remains. Never report success from the existence of a plugin alone.

Stop after the check. Connecting generates no searches, votes, posts, memories or local installs.
