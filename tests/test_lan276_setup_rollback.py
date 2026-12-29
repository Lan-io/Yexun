"""LAN-276: setup_aion_web.ps1 stops on a real error and can roll the web stack back.

Windows CI runs the script. A skip on any other system is not a pass for that check.
Stand-ins are .cmd files in a temp directory. Nothing here calls run_*.ps1 or the
production paths (C:\\aion-web, C:\\ai-om-platform, C:\\ProgramData\\aiom-setup,
C:\\ProgramData\\aion-gate, C:\\ProgramData\\aion-auth).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "deploy" / "aiom" / "setup_aion_web.ps1"
HOST = REPO / "deploy" / "aiom" / "aiom-host.example.psd1"
TEMPLATE = REPO / "deploy" / "aiom" / "nginx-aion-aiom.conf"
PREVIOUS = b"PREVIOUS-GOOD-CONFIG\n"
TASKS = ("AION-web-cockpit", "AION-web-gate", "AION-web-auth", "AION-web-nginx")
PRODUCTION = (
    r"C:\aion-web",
    r"C:\ai-om-platform",
    r"C:\ProgramData\aiom-setup",
    r"C:\ProgramData\aion-gate",
    r"C:\ProgramData\aion-auth",
)


def test_script_stops_and_uses_one_task_recovery_path() -> None:
    text = SCRIPT.read_text(encoding="ascii")
    lines = text.splitlines()
    assert lines[lines.index(")") + 1] == "$ErrorActionPreference = 'Stop'"
    for name in ("Get-WebTaskDefinitions", "Invoke-TaskTool", "Register-WebTasks", "Start-WebTasks", "Restore-WebTasks", "Restart-WebServices"):
        assert text.count(f"function {name}") == 1
    assert "if ($Scope -eq 'config') { Restart-WebServices }" in text
    assert "a task stand-in is required" in text
    stop = text.split("function Stop-Upgrade", 1)[1].split("\nfunction ", 1)[0]
    assert "Restore-WebTasks" in stop and "Restart-WebServices" in stop and "Invoke-WebProbe" in stop
    assert "rollback succeeded" in stop and "rollback failed" in stop
    for name in ("AION-web-cockpit", "AION-web-gate", "AION-web-auth"):
        assert text.count(name) == 2
    for index, line in enumerate(lines):
        if "$ErrorActionPreference = 'Continue'" not in line:
            continue
        window = "\n".join(lines[index : index + 8])
        assert "$LASTEXITCODE" in window, line
        assert "$ErrorActionPreference = 'Stop'" in window, line


def _cmd(path: Path, lines: list[str]) -> None:
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("ascii"))


def _nginx(path: Path, live: Path, snap: Path, fail_flag: Path, log: Path) -> None:
    _cmd(
        path,
        [
            "@echo off",
            f'>>"{log}" echo %*',
            f'copy /y "{live}" "{snap}" >nul',
            "if errorlevel 1 exit /b 3",
            f'if exist "{fail_flag}" (',
            "  echo nginx: configuration file test failed 1>&2",
            "  exit /b 1",
            ")",
            "exit /b 0",
        ],
    )


def _restart(path: Path, live: Path, folder: Path, log: Path, fail_flag: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    count = folder / "count.txt"
    _cmd(
        path,
        [
            "@echo off",
            "setlocal EnableExtensions EnableDelayedExpansion",
            f'set "LIVE={live}"',
            f'set "DIR={folder}"',
            f'set "LOG={log}"',
            f'set "FLAG={fail_flag}"',
            f'set "COUNT={count}"',
            'set "N=0"',
            'if exist "!COUNT!" set /p N=<"!COUNT!"',
            "set /a N=N+1",
            '> "!COUNT!" echo !N!',
            'copy /y "!LIVE!" "!DIR!\\reload-!N!.bin" >nul',
            "if errorlevel 1 exit /b 3",
            'if exist "!FLAG!" (',
            '  del /f /q "!FLAG!"',
            '  >>"!LOG!" echo reload !N! fail',
            "  exit /b 1",
            ")",
            '>>"!LOG!" echo reload !N! ok',
            "exit /b 0",
        ],
    )


def _health_ok(path: Path, log: Path) -> None:
    _cmd(path, ["@echo off", f'>>"{log}" echo ok', "exit /b 0"])


def _health_fail_once(path: Path, log: Path, flag: Path) -> None:
    _cmd(
        path,
        [
            "@echo off",
            f'if exist "{flag}" (',
            f'  >>"{log}" echo ok',
            "  exit /b 0",
            ")",
            f'>>"{log}" echo fail',
            f'echo x>"{flag}"',
            "exit /b 1",
        ],
    )


def _health_wipe(path: Path, log: Path, conf: Path) -> None:
    _cmd(
        path,
        [
            "@echo off",
            f'for /d %%D in ("{conf}\\backup-*") do rmdir /s /q "%%D"',
            f'>>"{log}" echo fail',
            "exit /b 1",
        ],
    )


def _task(path: Path, root: Path, log: Path) -> None:
    # Hash the password file. Do not print it: "!" and "^" are batch metacharacters.
    # certutil's first line is "SHA256 hash of <path>:". skip=1 keeps the hash.
    # findstr cannot do this: a space splits patterns, and [0-9] is not a range.
    _cmd(
        path,
        [
            "@echo off",
            "setlocal EnableExtensions EnableDelayedExpansion",
            'set "ACTION=%~1"',
            'set "NAME=%~2"',
            'set "PASSFILE=%~3"',
            f'set "ROOT={root}"',
            f'set "LOG={log}"',
            'set "PHASE=run"',
            'if defined AION_TASK_PHASE set "PHASE=!AION_TASK_PHASE!"',
            'set "FAIL=0"',
            'if exist "!ROOT!\\!PHASE!\\!ACTION!\\!NAME!" set "FAIL=1"',
            'set "HASH=-"',
            'set "GOT="',
            "if exist \"!PASSFILE!\" for /f \"skip=1 delims=\" %%H in ('certutil -hashfile \"!PASSFILE!\" SHA256 2^>nul') do if not defined GOT (",
            '  set "HASH=%%H"',
            '  set "GOT=1"',
            ")",
            'if defined GOT set "HASH=!HASH: =!"',
            'set "STATUS=OK"',
            'if "!FAIL!"=="1" set "STATUS=FAIL"',
            '>>"!LOG!" echo !ACTION! !NAME! !STATUS! !PHASE! !HASH!',
            'if "!FAIL!"=="1" exit /b 1',
            "exit /b 0",
        ],
    )


def _fail_at(root: Path, phase: str, action: str, name: str) -> None:
    flag = root / phase / action / name
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.write_text("x", encoding="ascii")


def _prepare(tmp: Path) -> Path:
    web = tmp / "web"
    conf = web / "nginx" / "conf"
    conf.mkdir(parents=True, exist_ok=True)
    live = conf / "nginx.conf"
    if not live.exists():
        live.write_bytes(PREVIOUS)
    return live


def _run(
    tmp: Path,
    nginx: Path,
    health: Path,
    *,
    scope: str = "config",
    restart: Path | None = None,
    task: Path | None = None,
    stage: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    _prepare(tmp)
    command = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(SCRIPT),
        "-Scope",
        scope,
        "-HostConfig",
        str(HOST),
        "-WebRoot",
        str(tmp / "web"),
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
    if restart is not None:
        command += ["-RestartCommand", str(restart)]
    if task is not None:
        command += ["-TaskCommand", str(task)]
    if stage is not None:
        command += ["-StageCommand", str(stage)]
    for arg in command:
        name = Path(arg).name
        assert not (name.startswith("run_") and name.endswith(".ps1")), command
    joined = " ".join(command)
    for banned in PRODUCTION:
        assert banned.lower() not in joined.lower(), command
    assert command[command.index("-Scope") + 1] == scope
    env = os.environ.copy()
    env.pop("AION_TASK_PHASE", None)
    return subprocess.run(command, capture_output=True, text=True, check=False, timeout=180, env=env)


def _output(done: subprocess.CompletedProcess[str]) -> str:
    return f"{done.stdout}\n{done.stderr}"


def _rows(log: Path) -> list[tuple[str, str, str, str, str]]:
    rows = []
    for line in log.read_text(encoding="ascii").splitlines():
        action, name, status, phase, digest = line.split()
        rows.append((action, name, status, phase, digest))
    return rows


def _digest(rows: list[tuple[str, str, str, str, str]]) -> str:
    digests = {row[4] for row in rows}
    assert digests and len(digests) == 1, rows
    digest = digests.pop()
    assert re.fullmatch(r"[0-9A-Fa-f]{64}", digest), digest
    return digest


def _no_secret(output: str, *paths: Path) -> None:
    assert "Aa1!" not in output
    for path in paths:
        if path.exists():
            assert "Aa1!" not in path.read_text(encoding="ascii", errors="replace")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell 5.1 runs the shipped setup script")
class TestSetupRollback:
    def test_a_good_upgrade_can_be_repeated(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        restart, reload_log = tmp_path / "restart.cmd", tmp_path / "reload.log"
        health_log = tmp_path / "health.log"
        _nginx(nginx, live, snap, tmp_path / "fail-nginx", log)
        _restart(restart, live, tmp_path / "reloads", reload_log, tmp_path / "fail-restart")
        _health_ok(health, health_log)
        first = _run(tmp_path, nginx, health, restart=restart)
        output = _output(first)
        assert first.returncode == 0, output
        assert live.read_bytes() == TEMPLATE.read_bytes()
        assert snap.read_bytes() == PREVIOUS
        nginx_log = log.read_text(encoding="ascii")
        assert "conf/nginx.next.conf" in nginx_log and "-t" in nginx_log
        assert not (conf / "nginx.next.conf").exists()
        saved = list(conf.glob("backup-*/nginx.conf"))
        assert saved and saved[0].read_bytes() == PREVIOUS
        assert (tmp_path / "reloads" / "reload-1.bin").read_bytes() == TEMPLATE.read_bytes()
        assert reload_log.read_text(encoding="ascii").split() == ["reload", "1", "ok"]
        assert health_log.read_text(encoding="ascii").split() == ["ok"]
        assert "nginx template: nginx-aion-aiom.conf" in first.stdout
        assert "[ok] step health-probe: service answered" in first.stdout
        assert "rollback" not in output
        again = _run(tmp_path, nginx, health, restart=restart)
        assert again.returncode == 0, _output(again)
        assert live.read_bytes() == TEMPLATE.read_bytes()
        assert (tmp_path / "reloads" / "reload-2.bin").read_bytes() == TEMPLATE.read_bytes()

    def test_nginx_test_failure_changes_nothing(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        fail = tmp_path / "fail-nginx"
        fail.write_text("x", encoding="ascii")
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        restart, reload_log = tmp_path / "restart.cmd", tmp_path / "reload.log"
        _nginx(nginx, live, snap, fail, log)
        _restart(restart, live, tmp_path / "reloads", reload_log, tmp_path / "fail-restart")
        _health_ok(health, tmp_path / "health.log")
        done = _run(tmp_path, nginx, health, restart=restart)
        output = _output(done)
        assert done.returncode == 1, output
        assert live.read_bytes() == PREVIOUS
        assert snap.read_bytes() == PREVIOUS
        assert "conf/nginx.next.conf" in log.read_text(encoding="ascii")
        assert not (conf / "nginx.next.conf").exists()
        assert not list(conf.glob("backup-*"))
        assert not reload_log.exists()
        assert not (tmp_path / "health.log").exists()
        assert "step nginx-test" in output
        assert "nothing changed" in output
        assert "rollback succeeded" not in output

    def test_health_probe_failure_reloads_the_restored_file(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        restart, reload_log = tmp_path / "restart.cmd", tmp_path / "reload.log"
        health_log, flag = tmp_path / "health.log", tmp_path / "probed"
        _nginx(nginx, live, snap, tmp_path / "fail-nginx", log)
        _restart(restart, live, tmp_path / "reloads", reload_log, tmp_path / "fail-restart")
        _health_fail_once(health, health_log, flag)
        done = _run(tmp_path, nginx, health, restart=restart)
        output = _output(done)
        assert done.returncode == 1, output
        nginx_log = log.read_text(encoding="ascii")
        assert "conf/nginx.next.conf" in nginx_log and "-t" in nginx_log
        assert "step nginx-test" not in output
        saved = list(conf.glob("backup-*/nginx.conf"))
        assert saved and saved[0].read_bytes() == PREVIOUS
        assert (tmp_path / "reloads" / "reload-1.bin").read_bytes() == TEMPLATE.read_bytes()
        assert (tmp_path / "reloads" / "reload-2.bin").read_bytes() == PREVIOUS
        assert reload_log.read_text(encoding="ascii").splitlines() == ["reload 1 ok", "reload 2 ok"]
        assert health_log.read_text(encoding="ascii").splitlines() == ["fail", "ok"]
        assert live.read_bytes() == PREVIOUS
        assert not (conf / "nginx.next.conf").exists()
        assert "step health-probe" in output
        assert "rollback succeeded" in output
        assert "rollback failed" not in output
        assert "[ok] step health-probe" not in output

    def test_restart_failure_restores_and_reloads(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        restart, reload_log = tmp_path / "restart.cmd", tmp_path / "reload.log"
        fail = tmp_path / "fail-restart"
        fail.write_text("x", encoding="ascii")
        _nginx(nginx, live, snap, tmp_path / "fail-nginx", log)
        _restart(restart, live, tmp_path / "reloads", reload_log, fail)
        _health_ok(health, tmp_path / "health.log")
        done = _run(tmp_path, nginx, health, restart=restart)
        output = _output(done)
        assert done.returncode == 1, output
        assert "conf/nginx.next.conf" in log.read_text(encoding="ascii")
        saved = list(conf.glob("backup-*/nginx.conf"))
        assert saved and saved[0].read_bytes() == PREVIOUS
        assert (tmp_path / "reloads" / "reload-1.bin").read_bytes() == TEMPLATE.read_bytes()
        assert (tmp_path / "reloads" / "reload-2.bin").read_bytes() == PREVIOUS
        assert reload_log.read_text(encoding="ascii").splitlines() == ["reload 1 fail", "reload 2 ok"]
        assert (tmp_path / "health.log").read_text(encoding="ascii").split() == ["ok"]
        assert live.read_bytes() == PREVIOUS
        assert "step restart" in output
        assert "rollback succeeded" in output
        assert "rollback failed" not in output

    def test_a_nonterminating_cmdlet_stops_before_any_change(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        restart, reload_log = tmp_path / "restart.cmd", tmp_path / "reload.log"
        marker = tmp_path / "continued.txt"
        stage = tmp_path / "stage.ps1"
        _nginx(nginx, live, snap, tmp_path / "fail-nginx", log)
        _restart(restart, live, tmp_path / "reloads", reload_log, tmp_path / "fail-restart")
        _health_ok(health, tmp_path / "health.log")
        quoted = "'" + str(marker).replace("'", "''") + "'"
        _cmd(
            stage,
            [
                "Write-Error 'step cmdlet: nonterminating failure'",
                f"Set-Content -LiteralPath {quoted} -Value continued -Encoding ascii",
            ],
        )
        done = _run(tmp_path, nginx, health, restart=restart, stage=stage)
        output = _output(done)
        assert done.returncode == 1, output
        assert "nonterminating" in output
        assert not marker.exists()
        assert live.read_bytes() == PREVIOUS
        assert not list(conf.glob("backup-*"))
        assert not (conf / "nginx.next.conf").exists()
        assert not reload_log.exists()
        assert not (tmp_path / "health.log").exists()
        assert "conf/nginx.next.conf" in log.read_text(encoding="ascii")
        assert "nothing changed" in output
        assert "rollback succeeded" not in output

    def test_a_failed_restore_is_not_swallowed(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        restart, reload_log = tmp_path / "restart.cmd", tmp_path / "reload.log"
        _nginx(nginx, live, snap, tmp_path / "fail-nginx", log)
        _restart(restart, live, tmp_path / "reloads", reload_log, tmp_path / "fail-restart")
        _health_wipe(health, tmp_path / "health.log", conf)
        done = _run(tmp_path, nginx, health, restart=restart)
        output = _output(done)
        assert done.returncode == 2, output
        assert (tmp_path / "reloads" / "reload-1.bin").read_bytes() == TEMPLATE.read_bytes()
        assert not (tmp_path / "reloads" / "reload-2.bin").exists()
        assert reload_log.read_text(encoding="ascii").splitlines() == ["reload 1 ok"]
        assert (tmp_path / "health.log").read_text(encoding="ascii").splitlines() == ["fail", "fail"]
        assert "file restore failed" in output
        assert "step health-probe" in output
        assert "rollback failed" in output
        assert "rollback succeeded" not in output

    def test_task_upgrade_can_be_repeated(self, tmp_path: Path) -> None:
        conf = tmp_path / "web" / "nginx" / "conf"
        live, snap, log = conf / "nginx.conf", tmp_path / "snap.txt", tmp_path / "nginx.log"
        nginx, health = tmp_path / "nginx.cmd", tmp_path / "health.cmd"
        task, task_log = tmp_path / "task.cmd", tmp_path / "tasks.log"
        _nginx(nginx, live, snap, tmp_path / "fail-nginx", log)
        _health_ok(health, tmp_path / "health.log")
        _task(task, tmp_path / "fail-tasks", task_log)
        first = _run(tmp_path, nginx, health, scope="tasks", task=task)
        output = _output(first)
        assert first.returncode == 0, output
        assert live.read_bytes() == TEMPLATE.read_bytes()
        assert snap.read_bytes() == PREVIOUS
        saved = list(conf.glob("backup-*/nginx.conf"))
        assert saved and saved[0].read_bytes() == PREVIOUS
        rows = _rows(task_log)
        expected = [("password", "aionweb", "OK", "run")]
        expected += [("register", name, "OK", "run") for name in TASKS]
        expected += [("start", name, "OK", "run") for name in TASKS]
        assert [(row[0], row[1], row[2], row[3]) for row in rows] == expected
        _digest(rows)
        assert (tmp_path / "health.log").read_text(encoding="ascii").split() == ["ok"]
        assert "[ok] step health-probe: service answered" in first.stdout
        assert not (tmp_path / "web" / "task-password.txt").exists()
        _no_secret(output, task_log)
        again = _run(tmp_path, nginx, health, scope="tasks", task=task)
        assert again.returncode == 0, _output(again)
        both = _rows(task_log)
        assert len([row for row in both if row[0] == "password"]) == 2
        assert _digest(both[:9]) != _digest(both[9:])
        assert not (tmp_path / "web" / "task-password.txt").exists()
        _no_secret(_output(again), task_log)

    @pytest.mark.parametrize("task_name", TASKS)
    def test_register_failure_restores_every_task(self, tmp_path: Path, task_name: str) -> None:
        done, output, rows, live = _task_failure(tmp_path, "register", task_name)
        assert done.returncode == 1, output
        index = TASKS.index(task_name)
        run = [row for row in rows if row[3] == "run"]
        assert [(row[0], row[1], row[2]) for row in run] == [
            ("password", "aionweb", "OK"),
            *[("register", name, "OK") for name in TASKS[:index]],
            ("register", task_name, "FAIL"),
        ]
        _assert_restored(rows, output, live)
        _no_secret(output, tmp_path / "tasks.log")

    @pytest.mark.parametrize("task_name", TASKS)
    def test_start_failure_restores_every_task(self, tmp_path: Path, task_name: str) -> None:
        done, output, rows, live = _task_failure(tmp_path, "start", task_name)
        assert done.returncode == 1, output
        index = TASKS.index(task_name)
        run = [row for row in rows if row[3] == "run"]
        assert [(row[0], row[1], row[2]) for row in run] == [
            ("password", "aionweb", "OK"),
            *[("register", name, "OK") for name in TASKS],
            *[("start", name, "OK") for name in TASKS[:index]],
            ("start", task_name, "FAIL"),
        ]
        _assert_restored(rows, output, live)
        _no_secret(output, tmp_path / "tasks.log")

    def test_task_restore_failure_names_the_task(self, tmp_path: Path) -> None:
        root = tmp_path / "fail-tasks"
        _fail_at(root, "run", "register", "AION-web-cockpit")
        _fail_at(root, "restore", "start", "AION-web-auth")
        done, output, rows, live = _task_failure(tmp_path, "register", "AION-web-cockpit", root=root)
        assert done.returncode == 2, output
        restore = [row for row in rows if row[3] == "restore"]
        assert [(row[0], row[1], row[2]) for row in restore] == [
            ("register", "AION-web-cockpit", "OK"),
            ("start", "AION-web-cockpit", "OK"),
            ("register", "AION-web-gate", "OK"),
            ("start", "AION-web-gate", "OK"),
            ("register", "AION-web-auth", "OK"),
            ("start", "AION-web-auth", "FAIL"),
            ("register", "AION-web-nginx", "OK"),
            ("start", "AION-web-nginx", "OK"),
        ]
        assert live.read_bytes() == PREVIOUS
        assert "rollback failed" in output
        assert "rollback succeeded" not in output
        assert "AION-web-auth start:" in output
        assert "step tasks: register AION-web-cockpit exit 1" in output
        assert not (tmp_path / "web" / "task-password.txt").exists()
        _no_secret(output, tmp_path / "tasks.log")


def _task_failure(
    tmp: Path, action: str, task_name: str, *, root: Path | None = None
) -> tuple[subprocess.CompletedProcess[str], str, list[tuple[str, str, str, str, str]], Path]:
    conf = tmp / "web" / "nginx" / "conf"
    live, snap, log = conf / "nginx.conf", tmp / "snap.txt", tmp / "nginx.log"
    nginx, health = tmp / "nginx.cmd", tmp / "health.cmd"
    task, task_log = tmp / "task.cmd", tmp / "tasks.log"
    fail_root = root if root is not None else tmp / "fail-tasks"
    if root is None:
        _fail_at(fail_root, "run", action, task_name)
    _nginx(nginx, live, snap, tmp / "fail-nginx", log)
    _health_ok(health, tmp / "health.log")
    _task(task, fail_root, task_log)
    done = _run(tmp, nginx, health, scope="tasks", task=task)
    return done, _output(done), _rows(task_log), live


def _assert_restored(
    rows: list[tuple[str, str, str, str, str]], output: str, live: Path
) -> None:
    restore = [row for row in rows if row[3] == "restore"]
    assert [(row[0], row[1], row[2]) for row in restore] == [
        (action, name, "OK") for name in TASKS for action in ("register", "start")
    ]
    _digest(rows)
    assert live.read_bytes() == PREVIOUS
    assert "rollback succeeded" in output
    assert "rollback failed" not in output
    assert "[ok] step health-probe" not in output
    assert not (live.parents[2] / "task-password.txt").exists()


def test_full_scope_orders_tls_before_nginx_test_and_isolates_backup_dir() -> None:
    text = SCRIPT.read_text(encoding="ascii")
    full_body = text.split("# 1. account", 1)[1]
    tls_pos = full_body.index("$RenewCert -or -not (Test-Path \"$tls\\server.crt\")")
    cert_copy_pos = full_body.index('Copy-Item "$ca\\server.crt","$ca\\server.key" $tls')
    swapped_pos = full_body.index("$script:Swapped = $true", cert_copy_pos)
    ca_copy_pos = full_body.index('Copy-Item "$ca\\ca.crt" "$web\\aion-local-ca.crt"')
    ca_swapped_pos = full_body.index("$script:Swapped = $true", ca_copy_pos)
    install_pos = full_body.index("\n  Install-NginxConfig\n")
    assert tls_pos < cert_copy_pos < swapped_pos < ca_copy_pos < ca_swapped_pos < install_pos, (
        "full scope must issue/renew TLS certs and mark $script:Swapped before nginx -t"
    )
    assert "Join-Path $setup 'backups'" in text
    assert "icacls $script:BackupDir /inheritance:r /grant:r 'Administrators:(OI)(CI)F' 'SYSTEM:(OI)(CI)F' /Q" in text
    assert "http://127.0.0.1:8766/api/days" in text
    assert "https://127.0.0.1/_gate/" in text
