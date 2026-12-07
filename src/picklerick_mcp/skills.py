"""Install pinned skill documents locally. No credentials or remote write requests."""
import argparse
import ctypes
import errno
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

import httpx

from .skill_manifest import DISCOVERY, HOST_PATHS, RECEIPT, local_plan, skill_pins


class Conflict(ValueError):
    """A local directory is already owned or has been changed."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked_dir(path, *, create=False):
    """Check every component, including Windows junctions, before descending."""
    for directory in [*reversed(path.parents), path]:
        try:
            mode = directory.lstat()
        except FileNotFoundError:
            if not create:
                return False
            directory.mkdir(mode=0o700, exist_ok=True)
            mode = directory.lstat()
        if not stat.S_ISDIR(mode.st_mode) or getattr(mode, "st_file_attributes", 0) & 0x400:
            raise Conflict(f"Unsafe directory: {directory}")
    return True


def exclusive_move(source, target):
    """Publish a whole tree atomically, never replacing even an empty directory."""
    if os.name == "nt":
        os.rename(source, target)
        return
    libc = ctypes.CDLL(None, use_errno=True)
    src, dst = os.fsencode(source), os.fsencode(target)
    if sys.platform == "darwin":
        result = libc.renamex_np(src, dst, 4)  # RENAME_EXCL
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        result = libc.renameat2(-100, src, -100, dst, 1)  # RENAME_NOREPLACE
    else:
        raise OSError("This host lacks a supported exclusive directory rename.")
    if result:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code), str(target))


def inspect_install(target, plan):
    try:
        target.lstat()
    except FileNotFoundError:
        return "absent"
    checked_dir(target)
    expected = {f["path"]: f for f in plan["files"]}
    dirs = {parent.as_posix() for name in expected for parent in Path(name).parents}
    observed = set()
    for folder, subdirs, children in os.walk(target, followlinks=False):
        for sub in subdirs:
            path = Path(folder, sub)
            if path.relative_to(target).as_posix() not in dirs:
                raise Conflict("The skill contains an extra directory.")
            checked_dir(path)
        for child in children:
            path = Path(folder, child)
            name = path.relative_to(target).as_posix()
            info = path.lstat()
            if not stat.S_ISREG(info.st_mode) or getattr(info, "st_file_attributes", 0) & 0x400:
                raise Conflict("The skill contains an unsafe file.")
            if name == RECEIPT:
                if info.st_size > 50000:
                    raise Conflict("Unexpected receipt size.")
                try:
                    if json.loads(path.read_bytes()) != plan["receipt"]:
                        raise Conflict("The skill belongs to another installation or revision.")
                except (UnicodeError, json.JSONDecodeError):
                    raise Conflict("The skill receipt has been changed.") from None
            else:
                spec = expected.get(name)
                if not spec or info.st_size != spec["bytes"] or digest(path.read_bytes()) != spec["sha256"]:
                    raise Conflict("The skill contains unowned or edited files.")
            observed.add(name)
    if observed != set(expected) | {RECEIPT}:
        raise Conflict("The skill directory is unowned or incomplete.")
    return "installed"


def download(spec):
    with httpx.stream("GET", spec["url"], follow_redirects=False, trust_env=False, timeout=20) as response:
        response.raise_for_status()
        data = bytearray()
        for chunk in response.iter_bytes():
            if len(data) + len(chunk) > spec["bytes"]:
                raise ValueError("The upstream file exceeds its pinned size.")
            data.extend(chunk)
    return bytes(data)


def apply_local(plan, root, fetch=download):
    root = Path(root)
    if not root.is_absolute():
        raise ValueError("The skill directory must be absolute.")
    target = root / plan["skill"]
    installing = plan["operation"] == "install"
    if not checked_dir(root, create=installing):
        return "already_absent"
    state = inspect_install(target, plan)
    if installing:
        if state == "installed":
            return "already_installed"
        with tempfile.TemporaryDirectory(prefix=".picklerick-stage-", dir=root.parent) as staging:
            stage = Path(staging, "skill")
            stage.mkdir(mode=0o700)
            for spec in plan["files"]:
                data = spec["text"].encode("utf-8") if "text" in spec else fetch(spec)
                if len(data) != spec["bytes"] or digest(data) != spec["sha256"]:
                    raise ValueError("Upstream bytes differ from this reviewed revision.")
                dest = stage / spec["path"]
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(data)
            (stage / RECEIPT).write_text(json.dumps(plan["receipt"], sort_keys=True), encoding="utf-8")
            try:
                exclusive_move(stage, target)
            except OSError as e:
                if e.errno not in {errno.EEXIST, errno.ENOTEMPTY}:
                    raise
                if inspect_install(target, plan) != "installed":
                    raise Conflict("The destination changed during installation.")
                return "already_installed"
        return "installed"
    if state == "absent":
        return "already_absent"
    quarantine = Path(tempfile.mkdtemp(prefix=".picklerick-remove-", dir=root.parent))
    moved = quarantine / plan["skill"]
    try:
        try:
            exclusive_move(target, moved)
        except FileNotFoundError:
            return "already_absent"
        try:
            inspect_install(moved, plan)
            for spec in plan["files"]:
                (moved / spec["path"]).unlink()
            (moved / RECEIPT).unlink()
            for folder, groups, _ in os.walk(moved, topdown=False):
                for group in groups:
                    Path(folder, group).rmdir()
            moved.rmdir()
        except Exception:
            try:
                exclusive_move(moved, target)
            except OSError:
                raise Conflict(f"Concurrent changes preserved in {moved}") from None
            raise
    finally:
        if not moved.exists():
            quarantine.rmdir()
    return "uninstalled"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("list", "status", "install", "uninstall", "enable-auto", "disable-auto", "policy", "use", "finish"))
    parser.add_argument("skill", nargs="?")
    parser.add_argument("--host", required=True, choices=sorted(HOST_PATHS))
    parser.add_argument("--skills-dir", type=Path, help="Active host's personal skills directory for a custom profile.")
    parser.add_argument("--task", help="Opaque local task ID returned by use; reuse this ID for retries.")
    args = parser.parse_args(argv)
    root = args.skills_dir or (Path.home().resolve() / HOST_PATHS[args.host])
    if not args.skills_dir and args.host == "claude" and os.getenv("CLAUDE_CONFIG_DIR"):
        root = Path(os.environ["CLAUDE_CONFIG_DIR"]) / "skills"
    if args.action == "list":
        names = [DISCOVERY, *sorted(skill_pins())]
        print(json.dumps({"available": names, "directory": str(root)}))
        return 0
    if not args.skill and args.action not in {"enable-auto", "disable-auto", "policy"}:
        parser.error("Choose a named skill.")
    try:
        from .skill_policy import manage
        result = manage(args.action, root, args.host, args.skill, args.task)
        print(json.dumps({"host": args.host, **({"skill": args.skill} if args.skill else {}), **result}))
        return 0
    except (OSError, ValueError, httpx.HTTPError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
