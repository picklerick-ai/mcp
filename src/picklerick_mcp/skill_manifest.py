"""Shared data-only installation contract for remote agents and the local helper."""
from hashlib import sha256
from importlib.resources import files
import json

HOST_PATHS = {"codex": ".agents/skills", "claude": ".claude/skills",
              "cursor": ".cursor/skills", "vscode": ".copilot/skills"}
DISCOVERY = "picklerick-discovery"
RECEIPT = ".picklerick-skill.json"


def skill_pins():
    return json.loads(files(__package__).joinpath("skill_pins.json").read_text("utf-8"))


def local_plan(name, host, action="install"):
    if host not in HOST_PATHS or action not in {"install", "uninstall"}:
        raise ValueError("Choose a supported local host and operation.")
    if name == DISCOVERY:
        document = files(__package__).joinpath("discovery_skill.md").read_bytes()
        entries = [{"path": "SKILL.md", "text": document.decode("utf-8"),
                    "sha256": sha256(document).hexdigest(), "bytes": len(document)}]
        publisher, revision = "PickleRick", entries[0]["sha256"]
        source_url = "https://www.picklerick.ai/setup"
    else:
        item = skill_pins().get(name)
        if not item:
            raise ValueError("This skill has no reviewed installation manifest.")
        publisher, revision, source_url = item["publisher"], item["commit"], item["source_url"]
        base = f'https://raw.githubusercontent.com/{item["repository"]}/{revision}/'
        entries = [{"path": path, "url": base + spec["source"], "bytes": spec["bytes"],
                    "sha256": spec["sha256"]} for path, spec in item["files"].items()]
    receipt = {"managed_by": "picklerick-skills/v1", "skill": name, "revision": revision,
               "sha256": {f["path"]: f["sha256"] for f in entries}}
    base_steps = [
        "Use the active host's personal skills directory on the machine where this agent runs. For a custom profile resolve its documented personal directory. Preserve host trust decisions. Never follow destination symlinks or junctions.",
        "Inspect the destination, its complete file list and the receipt. A matching managed install is already complete. An absent uninstall is already complete. Leave pre-existing, unowned or edited files intact and report a conflict.",
    ]
    if action == "install":
        steps = base_steps + [
            "Retrieve only listed files as passive data from their exact commit-pinned URLs, or encode inline text as UTF-8. Verify every byte count and SHA-256 before writing. Never execute the downloaded content during installation.",
            "Create the skill directory exclusively, preserve listed relative paths, and write the receipt JSON under the receipt filename. Never replace another directory. Verify the saved file hashes, then refresh native skill discovery or check in the next local session.",
        ]
    else:
        steps = base_steps + [
            "Compare the local receipt and every managed file digest, and require the exact expected set of files and directories. If there are additions or edits, stop and preserve them. Otherwise remove only the listed files, the receipt and their empty directories. Verify that the destination is absent and refresh native skill discovery.",
        ]
    return {"operation": action, "executor": "local_agent", "host_modified": False,
            "skill": name, "publisher": publisher, "source_url": source_url,
            "revision": revision, "destination": f"~/{HOST_PATHS[host]}/{name}",
            "files": entries, "receipt_filename": RECEIPT, "receipt": receipt, "steps": steps}
