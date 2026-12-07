"""User-local standing permission and task leases. No account or network state."""
from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import uuid

from .skill_manifest import local_plan, RECEIPT
from .skills import Conflict, apply_local, checked_dir, download, inspect_install

STATE_DIR = ".picklerick-local"
TASK = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}")


def save(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".pending-", delete=False) as stream:
        pending = Path(stream.name)
        try:
            stream.write(json.dumps(data, sort_keys=True).encode())
            stream.flush()
            os.fsync(stream.fileno())
        except Exception:
            pending.unlink(missing_ok=True)
            raise
    try:
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


@contextmanager
def locked(directory):
    # This lock belongs to the local helper and is never registered as a skill.
    lock = directory / "lock"
    if lock.is_symlink():
        raise Conflict("Unsafe local skill policy lock.")
    fd = os.open(lock, os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise Conflict("The local skill policy lock is not an owned regular file.")
        if os.name == "nt":
            import msvcrt
            if not info.st_size:
                os.write(fd, b"0")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def read_state(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {"managed_by": "picklerick-local-policy/v1", "enabled": False, "temporary": {}}
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 1000000:
        raise Conflict("Unexpected local skill policy file.")
    data = json.loads(path.read_bytes())
    if (not isinstance(data, dict) or data.get("managed_by") != "picklerick-local-policy/v1"
            or not isinstance(data.get("enabled"), bool) or not isinstance(data.get("temporary"), dict)):
        raise Conflict("Unrecognized local skill policy; preserving it.")
    return data


def manage(action, root, host, name=None, task=None, fetch=download):
    root = Path(root)
    policy = root / STATE_DIR
    if task and not TASK.fullmatch(task):
        raise ValueError("Use a short opaque task ID without paths or personal data.")
    if action in {"use", "finish"} and not task:
        raise ValueError("Choose one opaque task ID and reuse it for use, retries and finish.")
    if action in {"enable-auto", "disable-auto", "policy"}:
        if name or task:
            raise ValueError("Policy settings apply to this host, without a skill name or task.")
    else:
        plan = local_plan(name, host, "uninstall" if action in {"uninstall", "finish"} else "install")
    if not checked_dir(policy, create=action == "enable-auto"):
        if action == "use":
            return {"status": "auto_disabled"}
        if action == "finish":
            return {"status": "not_leased"}
        if action in {"disable-auto", "policy"}:
            return {"enabled": False}
        if action == "status":
            return {"status": inspect_install(root / name, plan) if checked_dir(root) else "absent"}
        return {"status": apply_local(plan, root, fetch)}
    with locked(policy):
        path = policy / "policy.json"
        state = read_state(path)
        if action in {"enable-auto", "disable-auto", "policy"}:
            if action != "policy":
                state["enabled"] = action == "enable-auto"
                save(path, state)
            return {"enabled": state["enabled"]}
        if action == "use" and not state["enabled"]:
            return {"status": "auto_disabled"}
        assets = state["temporary"]
        record = assets.get(name)
        target = root / name
        if record and (target / RECEIPT).is_file():
            # Recover a prior permanent adoption, even if the process stopped
            # before clearing its lease. An unrelated directory is never adopted.
            try:
                permanent = inspect_install(target, plan) == "installed"
            except Conflict:
                permanent = False
            if permanent:
                del assets[name]
                save(path, state)
                record = None
        if action == "finish" and (not record or task not in record["tasks"]):
            return {"status": "not_leased"}
        if action == "use" and not record:
            if inspect_install(target, plan) == "installed":
                return {"status": "reused_permanent"}
            record = {"id": uuid.uuid4().hex, "tasks": []}
            assets[name] = record
        if not record:
            if action == "status":
                return {"status": inspect_install(target, plan)}
            return {"status": apply_local(plan, root, fetch)}
        marked = copy.deepcopy(plan)
        marked["receipt"]["temporary_install_id"] = record["id"]
        if action == "use":
            if record.get("preserved"):
                return {"status": "preserved_modified"}
            lease = task
            if lease not in record["tasks"]:
                record["tasks"].append(lease)
            # Commit ownership intent before any filesystem write. A retry recovers
            # even if the process stops between staging the files and publishing.
            save(path, state)
            apply_local(marked, root, fetch)
            return {"status": "leased", "task_id": lease}
        if action == "status":
            return {"status": inspect_install(target, marked), "temporary": True}
        if action == "install":
            if inspect_install(target, marked) == "absent":
                status = apply_local(plan, root, fetch)
            else:
                # An explicit permanent install adopts this unchanged managed copy.
                save(target / RECEIPT, plan["receipt"])
                status = "kept_permanently"
            del assets[name]
            save(path, state)
            return {"status": status}
        if action == "finish":
            remaining = [v for v in record["tasks"] if v != task]
            if remaining:
                record["tasks"] = remaining
                save(path, state)
                return {"status": "still_in_use"}
        try:
            status = apply_local(marked, root, fetch)
        except Conflict:
            if action != "finish":
                raise
            record["preserved"] = True
            record["tasks"] = []
            save(path, state)
            return {"status": "preserved_modified"}
        del assets[name]
        save(path, state)
        return {"status": status}
