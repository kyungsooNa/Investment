"""Keep the web child running after unexpected process exits."""

import json
import os
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path


INTENT_PATH = Path("data/web_process_exit_intent.json")
AUDIT_PATH = Path("logs/common/web_supervisor.log")
LOCK_PATH = Path("data/web_process_supervisor.lock")


def write_exit_intent(pid: int, action: str, path: Path = INTENT_PATH) -> None:
    if action not in ("shutdown", "restart"):
        raise ValueError(action)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps({"pid": pid, "action": action, "timestamp": time.time()}),
        encoding="utf-8",
    )
    temporary.replace(path)


def consume_exit_intent(pid: int, path: Path = INTENT_PATH) -> str | None:
    if not path.exists():
        return None
    try:
        intent = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if intent.get("pid") != pid or abs(time.time() - intent.get("timestamp", 0)) > 60:
        return None
    path.unlink()
    action = intent.get("action")
    return action if action in ("shutdown", "restart") else None


def _audit(path: Path, message: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
    with path.open("a", encoding="utf-8") as stream:
        stream.write(f"{timestamp} {message}\n")


@contextmanager
def _single_instance_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                yield False
                return
            try:
                yield True
            finally:
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            try:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                yield False
                return
            try:
                yield True
            finally:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def run_supervisor(
    command: list[str],
    *,
    intent_path: Path = INTENT_PATH,
    audit_path: Path = AUDIT_PATH,
    lock_path: Path = LOCK_PATH,
    max_restarts: int = 3,
    restart_delay_sec: float = 5,
) -> int:
    with _single_instance_lock(lock_path) as acquired:
        if not acquired:
            _audit(audit_path, "supervisor already running")
            return 1
        return _run_supervisor_loop(
            command, intent_path=intent_path, audit_path=audit_path,
            max_restarts=max_restarts, restart_delay_sec=restart_delay_sec,
        )


def _run_supervisor_loop(
    command: list[str], *, intent_path: Path, audit_path: Path,
    max_restarts: int, restart_delay_sec: float,
) -> int:
    failures = 0
    while True:
        env = {**os.environ, "INVESTMENT_WEB_SUPERVISED": "1"}
        process = subprocess.Popen(command, env=env)
        started_at = time.monotonic()
        _audit(audit_path, f"started pid={process.pid}")
        exit_code = process.wait()
        action = consume_exit_intent(process.pid, path=intent_path)
        if action == "shutdown":
            _audit(audit_path, f"shutdown pid={process.pid} exit={exit_code}")
            return 0
        if action == "restart":
            _audit(audit_path, f"requested restart pid={process.pid} exit={exit_code}")
            failures = 0
            continue
        if time.monotonic() - started_at >= 300:
            failures = 0
        failures += 1
        _audit(audit_path, f"unexpected exit pid={process.pid} exit={exit_code} attempt={failures}/{max_restarts}")
        if failures > max_restarts:
            _audit(audit_path, "restart limit reached")
            return 1
        time.sleep(restart_delay_sec)


if __name__ == "__main__":
    raise SystemExit(run_supervisor([sys.executable, "main.py"]))
