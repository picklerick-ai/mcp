"""Package the two Claude releases without including files outside their manifests."""
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
COMMON = {"connect", "find-fix", "workflows", "find-skill", "community"}
EDITIONS = {"claude": ("Claude", COMMON), "claude-code": ("Claude-Code", COMMON | {"manage-skills"})}


def build(output, edition, *, root=ROOT):
    label, skills = EDITIONS[edition]
    base = root / "plugins" / edition
    members = {"README.md", "LICENSE", ".claude-plugin/plugin.json", ".claude-plugin/icon.png", ".mcp.json"}
    members.update(f"skills/{name}/SKILL.md" for name in skills)
    paths = list(base.rglob("*"))
    if base.is_symlink() or any(p.is_symlink() or not (p.is_file() or p.is_dir()) for p in paths):
        raise ValueError("Claude packages accept regular files and directories only")
    if {p.relative_to(base).as_posix() for p in paths if p.is_file()} != members:
        raise ValueError("Unexpected or missing Claude package files")
    manifest = json.loads((base / ".claude-plugin/plugin.json").read_bytes())
    version = manifest["version"]
    if manifest["name"] != "picklerick" or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Expected a versioned PickleRick manifest")
    config = json.loads((base / ".mcp.json").read_bytes())
    expected = {"mcpServers": {"picklerick": {"type": "http", "url": "https://www.picklerick.ai/mcp/account"}}}
    if config != expected:
        raise ValueError("Expected the single hosted account connector")
    output.mkdir(exist_ok=True, parents=True)
    target = output / f"PickleRick-{label}-{version}.zip"
    with ZipFile(target, "w") as archive:
        for name in sorted(members):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            archive.writestr(entry, (base / name).read_bytes(), compress_type=ZIP_DEFLATED)
    return target


if __name__ == "__main__":
    for edition in EDITIONS:
        result = build(ROOT / "dist", edition)
        print(sha256(result.read_bytes()).hexdigest(), result.name)
