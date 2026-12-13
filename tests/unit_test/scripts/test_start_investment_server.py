import os
import subprocess
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name != "nt", reason="Windows PowerShell launcher")
def test_startup_launcher_exits_after_supervisor_stops(tmp_path):
    fake_python = tmp_path / "fake_python.cmd"
    fake_python.write_text(
        '@echo off\r\necho %*>>"%INVESTMENT_FAKE_PYTHON_LOG%"\r\nexit /b 0\r\n',
        encoding="ascii",
    )
    calls = tmp_path / "calls.txt"
    launcher = Path(__file__).resolve().parents[3] / "scripts" / "start_investment_server.ps1"

    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-File", str(launcher), "-PythonPath", str(fake_python)],
        env={**os.environ, "INVESTMENT_FAKE_PYTHON_LOG": str(calls)},
        capture_output=True,
        text=True,
        timeout=10,
    )

    assert result.returncode == 0, result.stderr
    assert calls.read_text(encoding="ascii").splitlines() == ["-m scripts.web_process_supervisor"]
