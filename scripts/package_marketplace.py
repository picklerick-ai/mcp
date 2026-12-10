"""Build a deterministic plugin ZIP containing only the files used by a host."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
SHARED = ("LICENSE", "assets/picklerick.svg", "skills/picklerick/SKILL.md")


def encode_json(value):
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def openai_manifests(terms_url):
    parsed = urlsplit(terms_url)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "www.picklerick.ai"
        or not parsed.path.strip("/")
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Supply the published HTTPS terms page on www.picklerick.ai.")
    plugin = json.loads((ROOT / ".codex-plugin/plugin.json").read_bytes())
    plugin["interface"]["termsOfServiceURL"] = terms_url
    config = json.loads((ROOT / ".mcp.json").read_bytes())
    # The standard Agent Plugins 1.0.0 MCP schema disallows host-specific fields.
    # Keep the directory's required OAuth hints in the Codex-format ZIP only.
    issuer = "https://www.picklerick.ai/agent/oauth"
    config["mcpServers"]["picklerick"]["extensions"] = {
        "com.openai": {
            "auth": {
                "type": "oauth",
                "authorizationUrl": issuer + "/authorize",
                "tokenUrl": issuer + "/token",
                "registrationUrl": issuer + "/register",
                "client": {"mode": "dcr"},
            }
        }
    }
    return {
        ".codex-plugin/plugin.json": encode_json(plugin),
        ".mcp.json": encode_json(config),
    }


def build(destination, terms_url=None):
    files = {name: (ROOT / name).read_bytes() for name in SHARED}
    if terms_url:
        files.update(openai_manifests(terms_url))
        flavor = "openai"
    else:
        for name in ("plugin.json", "mcp.json"):
            files[name] = (ROOT / name).read_bytes()
        flavor = "plugin"
    version = json.loads((ROOT / "plugin.json").read_bytes())["version"]
    destination.mkdir(parents=True, exist_ok=True)
    output = destination / f"picklerick-{flavor}-{version}.zip"
    with ZipFile(output, "w") as archive:
        for name, content in sorted(files.items()):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, content, compress_type=ZIP_DEFLATED)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--openai-terms-url",
        help="Generate the OpenAI directory package with the verified public terms URL.",
    )
    args = parser.parse_args()
    archive = build(ROOT / "dist", args.openai_terms_url)
    print(f"{sha256(archive.read_bytes()).hexdigest()}  {archive.name}")
