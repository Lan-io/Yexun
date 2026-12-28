"""LAN-276: the shipped setup_aion_web.ps1 rolls back when nginx -t or the health probe fails.

Windows CI runs the script. A skip on any other system is not a pass for that check.
The stand-ins are .cmd files in a temp directory. Nothing here calls run_*.ps1 or the
production paths (C:\\aion-web, C:\\ai-om-platform, C:\\ProgramData\\aiom-setup,
C:\\ProgramData\\aion-gate, C:\\ProgramData\\aion-auth).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "deploy" / "aiom" / "setup_aion_web.ps1"
HOST = REPO / "deploy" / "aiom" / "aiom-host.example.psd1"
TEMPLATE = REPO / "deploy" / "aiom" / "nginx-aion-aiom.conf"
PREVIOUS = b"PREVIOUS-GOOD-CONFIG\n"
PRODUCTION = (
    r"C:\aion-web",
    r"C:\ai-om-platform",
    r"C:\ProgramData\aiom-setup",
    r"C:\ProgramData\aion-gate",
    r"C:\ProgramData\aion-auth",
)


def _cmd(path: Path, lines: list[str]) -> None:
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))


def _nginx(path: Path, live: Path, snap: Path, fail_flag: Path, log: Path) -> None:
    _cmd(
        path,
        [
            "@echo off",
            f'echo %*>"{log}"',
            f'copy /y "{live}" "{snap}" >nul',
            "if errorlevel 1 exit /b 3",
            f'if exist "{fail_flag}" (',
            "  echo nginx: configuration file test failed 1>&2",
            "  exit /b 1",
            ")",
            "exit /b 0",
        ],
    )


def _run(tmp: Path, nginx: Path, health: Path) -> subprocess.CompletedProcess[str]:
    web = tmp / "web"
    conf = web / "nginx" / "conf"
    conf.mkdir(parents=True, exist_ok=True)
    live = conf / "nginx.conf"
    if not live.exists():
        live.write_bytes(PREVIOUS)
    command = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(SCRIPT),
        "-Scope",
        "config",
        "-HostConfig",
        str(HOST),
        "-WebRoot",
        str(web),
        "-RepoRoot",
        str(tmp / "repo"),
        "-SetupRoot",
        str(tmp / "setup"),
        "-GateRoot",
        str(tmp / "gate"),
        "-AuthRoot",
        str(tmp / "auth"),
        "-NginxExe",
        str(nginx),
        "-HealthCommand",
        str(health),
    ]
    for arg in command:
        name = Path(arg).name
        assert not (name.startswith("run_") and name.endswith(".ps1")), command
    joined = " ".join(command)
    for banned in PRODUCTION:
        assert banned.lower() not in joined.lower(), command
    assert command[command.index("-Scope") + 1] == "config"
    return subprocess.run(command, capture_output=True, text=True, check=False, timeout=120)


def _output(done: subprocess.CompletedProcess[str]) -> str:
    return f"{done.stdout}\n{done.stderr}"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell 5.1 runs the shipped setup script")
class TestSetupRollback:
    def test_a_good_upgrade_can_be_repeated(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        fail = tmp_path / "fail-nginx"
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        _nginx(nginx, live, snap, fail, log)
        _cmd(health, ["@echo off", "exit /b 0"])
        first = _run(tmp_path, nginx, health)
        assert first.returncode == 0, _output(first)
        assert live.read_bytes() == TEMPLATE.read_bytes()
        assert snap.read_bytes() == PREVIOUS
        assert "conf/nginx.next.conf" in log.read_text(encoding="ascii")
        assert "-t" in log.read_text(encoding="ascii")
        assert not (conf / "nginx.next.conf").exists()
        saved = list(conf.glob("backup-*/nginx.conf"))
        assert saved and saved[0].read_bytes() == PREVIOUS
        assert "nginx template: nginx-aion-aiom.conf" in first.stdout
        assert "[ok] step health-probe: service answered" in first.stdout
        again = _run(tmp_path, nginx, health)
        assert again.returncode == 0, _output(again)
        assert live.read_bytes() == TEMPLATE.read_bytes()

    def test_nginx_test_failure_changes_nothing(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        fail = tmp_path / "fail-nginx"
        fail.write_text("x", encoding="ascii")
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        _nginx(nginx, live, snap, fail, log)
        _cmd(health, ["@echo off", "exit /b 0"])
        done = _run(tmp_path, nginx, health)
        output = _output(done)
        assert done.returncode == 1, output
        assert live.read_bytes() == PREVIOUS
        assert snap.read_bytes() == PREVIOUS
        assert "conf/nginx.next.conf" in log.read_text(encoding="ascii")
        assert not (conf / "nginx.next.conf").exists()
        assert "step nginx-test" in output
        assert "nothing changed" in output
        assert "rollback succeeded" not in output

    def test_health_probe_failure_restores_the_previous_file(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        flag = tmp_path / "probed"
        _nginx(nginx, live, snap, tmp_path / "fail-nginx", log)
        _cmd(health, ["@echo off", f'if exist "{flag}" exit /b 0', f'echo x>"{flag}"', "exit /b 1"])
        done = _run(tmp_path, nginx, health)
        output = _output(done)
        assert done.returncode == 1, output
        assert live.read_bytes() == PREVIOUS
        assert "step health-probe" in output
        assert "rollback succeeded" in output
        assert "rollback failed" not in output

    def test_a_failed_restore_is_not_swallowed(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        _nginx(nginx, live, snap, tmp_path / "fail-nginx", log)
        _cmd(health, ["@echo off", f'for /d %%D in ("{conf}\\backup-*") do rmdir /s /q "%%D"', "exit /b 1"])
        done = _run(tmp_path, nginx, health)
        output = _output(done)
        assert done.returncode == 2, output
        assert "step health-probe" in output
        assert "rollback failed" in output
        assert "rollback succeeded" not in output
