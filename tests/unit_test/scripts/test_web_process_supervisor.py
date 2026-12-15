from scripts import web_process_supervisor as supervisor
from concurrent.futures import ThreadPoolExecutor
from threading import Event


def test_exit_intent_is_consumed_only_for_matching_process(tmp_path):
    path = tmp_path / "intent.json"
    supervisor.write_exit_intent(42, "shutdown", path=path)

    assert supervisor.consume_exit_intent(43, path=path) is None
    assert supervisor.consume_exit_intent(42, path=path) == "shutdown"
    assert not path.exists()


def test_unexpected_exit_restarts_but_manual_shutdown_stops(tmp_path, monkeypatch):
    path = tmp_path / "intent.json"
    launches = []
    sleeps = []

    class Process:
        def __init__(self, pid, action=None):
            self.pid = pid
            self.action = action

        def wait(self):
            if self.action:
                supervisor.write_exit_intent(self.pid, self.action, path=path)
            return 1

    processes = iter((Process(10), Process(11, "shutdown")))

    def spawn(command, *, env):
        launches.append((command, env["INVESTMENT_WEB_SUPERVISED"]))
        return next(processes)

    monkeypatch.setattr(supervisor.subprocess, "Popen", spawn)
    monkeypatch.setattr(supervisor.time, "sleep", sleeps.append)

    assert supervisor.run_supervisor(
        ["python", "main.py"], intent_path=path,
        audit_path=tmp_path / "audit.log", lock_path=tmp_path / "supervisor.lock",
        restart_delay_sec=2,
    ) == 0
    assert launches == [(["python", "main.py"], "1")] * 2
    assert sleeps == [2]


def test_supervised_restart_does_not_use_failure_budget(tmp_path, monkeypatch):
    path = tmp_path / "intent.json"
    launched = []

    class Process:
        def __init__(self, pid, action):
            self.pid = pid
            self.action = action

        def wait(self):
            supervisor.write_exit_intent(self.pid, self.action, path=path)
            return 1

    processes = iter((Process(20, "restart"), Process(21, "shutdown")))
    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda *a, **k: launched.append(1) or next(processes))
    monkeypatch.setattr(supervisor.time, "sleep", lambda _: None)

    assert supervisor.run_supervisor(
        ["python", "main.py"], intent_path=path,
        audit_path=tmp_path / "audit.log", lock_path=tmp_path / "supervisor.lock",
        max_restarts=0,
    ) == 0
    assert len(launched) == 2


def test_unexpected_exit_stops_after_retry_limit(tmp_path, monkeypatch):
    launches = []

    class Process:
        pid = 30

        def wait(self):
            return 1

    monkeypatch.setattr(supervisor.subprocess, "Popen", lambda *a, **k: launches.append(1) or Process())
    monkeypatch.setattr(supervisor.time, "sleep", lambda _: None)

    assert supervisor.run_supervisor(
        ["python", "main.py"], intent_path=tmp_path / "missing.json",
        audit_path=tmp_path / "audit.log", lock_path=tmp_path / "supervisor.lock",
        max_restarts=2,
    ) == 1
    assert len(launches) == 3


def test_second_supervisor_does_not_launch_another_web_child(tmp_path, monkeypatch):
    started = Event()
    release = Event()
    launches = []
    intent_path = tmp_path / "intent.json"
    lock_path = tmp_path / "supervisor.lock"

    class Process:
        pid = 42

        def wait(self):
            started.set()
            assert release.wait(timeout=5)
            supervisor.write_exit_intent(self.pid, "shutdown", path=intent_path)
            return 0

    def spawn(*args, **kwargs):
        launches.append(1)
        return Process()

    monkeypatch.setattr(supervisor.subprocess, "Popen", spawn)
    with ThreadPoolExecutor(max_workers=1) as executor:
        first = executor.submit(
            supervisor.run_supervisor, ["python", "main.py"],
            intent_path=intent_path, audit_path=tmp_path / "first.log", lock_path=lock_path,
        )
        try:
            assert started.wait(timeout=5)
            assert supervisor.run_supervisor(
                ["python", "main.py"], intent_path=intent_path,
                audit_path=tmp_path / "second.log", lock_path=lock_path,
            ) == 1
            assert launches == [1]
        finally:
            release.set()
        assert first.result(timeout=5) == 0
    assert supervisor.run_supervisor(
        ["python", "main.py"], intent_path=intent_path,
        audit_path=tmp_path / "third.log", lock_path=lock_path,
    ) == 0
    assert launches == [1, 1]
