"""Shared data-only installation contract for remote agents and the local helper."""
from hashlib import sha256
from importlib.resources import files
import json

HOST_PATHS = {"codex": ".agents/skills", "claude": ".claude/skills",
              "cursor": ".cursor/skills", "vscode": ".copilot/skills"}
DISCOVERY = "picklerick-discovery"
RECEIPT = ".picklerick-skill.json"


def local_policy():
    return {
        "scope": "active local host profile", "default": "disabled",
        "enable_instruction": "Enable temporary PickleRick skills for this agent.",
        "disable_instruction": "Disable temporary PickleRick skills for this agent.",
        "policy_file": ".picklerick-local/policy.json", "lock_file": ".picklerick-local/lock",
        "initial_state": {"managed_by": "picklerick-local-policy/v1", "enabled": False, "temporary": {}},
        "enable": "Only on an explicit local standing instruction, set enabled=true under an exclusive file lock (or use the installed helper's enable-auto command). Consent to a remote account or to an individual installation does not grant this permission. Preserve temporary records; disable-auto prevents new leases while existing tasks finish.",
        "use": "Check enabled locally. Use a stable opaque task ID for this task, never sent to the registry. With the lock held, reuse an unchanged permanent skill without claiming it. For a new temporary skill, save temporary[skill]={id:<random UUID>,tasks:[task ID]} first, mark its normal receipt with temporary_install_id equal to that UUID, then publish verified files exclusively. If already temporarily managed, join its tasks once. Never adopt an unowned folder or a preserved record.",
        "finish": "Remove this task from its recorded leases. Only the last lease may remove an unchanged directory whose receipt has this exact temporary_install_id and expected hashes. If extra or changed files exist, retain them and set preserved=true. Never remove a permanent skill. Local files and policy are never sent to the server.",
        "implementation": "Use the trusted installed picklerick-skills helper if present. Otherwise use the active host's trusted local tools with the same receipt checks, exclusive lock, atomic policy update and exclusive directory creation. If the host cannot guarantee those operations, leave the skill unchanged. Never download or execute an installer.",
    }


def skill_pins():
    return json.loads(files(__package__).joinpath("skill_pins.json").read_text("utf-8"))


def local_plan(name, host, action="install"):
    if host not in HOST_PATHS or action not in {"install", "uninstall", "use", "finish"}:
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
    if action in {"install", "use"}:
        steps = base_steps + [
            "Retrieve only listed files as passive data from their exact commit-pinned URLs, or encode inline text as UTF-8. Verify every byte count and SHA-256 before writing. Never execute the downloaded content during installation.",
            "Create the skill directory exclusively, preserve listed relative paths, and write the receipt JSON under the receipt filename. Never replace another directory. Verify the saved file hashes, then refresh native skill discovery or check in the next local session.",
        ]
    else:
        steps = base_steps + [
            "Compare the local receipt and every managed file digest, and require the exact expected set of files and directories. If there are additions or edits, stop and preserve them. Otherwise remove only the listed files, the receipt and their empty directories. Verify that the destination is absent and refresh native skill discovery.",
        ]
    if action in {"use", "finish"}:
        policy = local_policy()
        steps = [policy["implementation"], policy[action], *steps]
    return {"operation": action, **({"local_policy": local_policy()} if action in {"use", "finish"} else {}), "executor": "local_agent", "host_modified": False,
            "skill": name, "publisher": publisher, "source_url": source_url,
            "revision": revision, "destination": f"~/{HOST_PATHS[host]}/{name}",
            "files": entries, "receipt_filename": RECEIPT, "receipt": receipt, "steps": steps}
