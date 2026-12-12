"""LAN-184: aiom addresses and host name live in a local host config, not in Git.

- Docs, root Markdown and ``deploy/`` must not name private (RFC 1918) addresses. Test fixtures
  (real device output) and the design mockups (invented data) are out of scope on purpose.
- ``setup_aion_web.ps1`` loads and checks the host config before it changes anything.
- On Windows (CI), ``Get-AiomHost`` really runs under Windows PowerShell 5.1: the tracked
  template loads, and a missing or wrong file stops with a clear message.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_AIOM = _ROOT / "deploy" / "aiom"
_HELPER = _AIOM / "aiom_host.ps1"
_EXAMPLE = _AIOM / "aiom-host.example.psd1"
_SETUP_WEB = _AIOM / "setup_aion_web.ps1"

_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
_PRIVATE = re.compile(
    r"(?<![\d.])(?:10\.(?:" + _OCTET + r")|172\.(?:1[6-9]|2\d|3[01])|192\.168)"
    r"\.(?:" + _OCTET + r")\.(?:" + _OCTET + r")(?!\.?\d)"
)
_HOST_NAME = re.compile(r"\bWIN-[A-Z0-9]{8,}\b")


def _scanned_files() -> list[Path]:
    files = sorted(_ROOT.glob("*.md"))
    files += sorted((_ROOT / "docs").rglob("*.md"))
    files += sorted(p for p in (_ROOT / "deploy").rglob("*") if p.is_file())
    return files


class TestNoInternalAddresses(unittest.TestCase):
    def test_regex_matches_private_and_skips_documentation_addresses(self) -> None:
        for text in ("10.1.2.3", "via 172.16.18.1)", "`192.168.0.10`", "172.31.255.255/16"):
            self.assertRegex(text, _PRIVATE)
        for text in ("192.0.2.10", "198.51.100.0/24", "172.15.0.1", "172.32.0.1", "1.10.2.3.4", "v10.20.30", "10.0.19041.1"):
            self.assertNotRegex(text, _PRIVATE)

    def test_docs_and_deploy_name_no_private_address_or_windows_host_name(self) -> None:
        hits = []
        for path in _scanned_files():
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            for no, line in enumerate(text.splitlines(), 1):
                for match in (*_PRIVATE.finditer(line), *_HOST_NAME.finditer(line)):
                    hits.append(f"{path.relative_to(_ROOT).as_posix()}:{no}: {match.group(0)}")
        self.assertEqual(hits, [], "put host values in aiom's local host config (docs/ops-migrate-gw-to-vm.md)")


class TestSetupWebUsesHostConfig(unittest.TestCase):
    def test_host_config_is_loaded_before_the_first_change(self) -> None:
        lines = _SETUP_WEB.read_text(encoding="utf-8").splitlines()
        load = next(i for i, line in enumerate(lines) if re.match(r"\$hostCfg = Get-AiomHost -Path \$HostConfig$", line))
        changes = re.compile(
            r"^\s*(?:Set-Rights |New-LocalUser|New-Item|Expand-Archive|Copy-Item|icacls|Set-Content|Remove-Item"
            r"|New-NetFirewallRule|Register-ScheduledTask|Stop-Process|Start-ScheduledTask|Get-NetFirewallRule)"
        )
        code = [(i, line) for i, line in enumerate(lines) if not line.lstrip().startswith("#")]
        first_change = next(i for i, line in code if changes.match(line) and not _inside_function(lines, i))
        self.assertLess(load, first_change)

    def test_every_host_value_comes_from_the_config(self) -> None:
        text = _SETUP_WEB.read_text(encoding="utf-8")
        for field in ("OfficeIp", "ZeroTierIp", "HostName", "TrustedCidrs"):
            self.assertIn(f"$hostCfg.{field}", text)
        self.assertIn("-RemoteAddress $hostCfg.TrustedCidrs", text)

    def test_deploy_powershell_files_are_ascii(self) -> None:
        for path in (*_AIOM.glob("*.ps1"), *_AIOM.glob("*.psd1")):
            path.read_bytes().decode("ascii")

    def test_gitignore_covers_host_config_and_key_files(self) -> None:
        git = shutil.which("git")
        if git is None:
            self.skipTest("git not available")
        ignored = ("deploy/aiom/aiom-host.psd1", "aiom-host.psd1", "id_ed25519", "id_rsa.pub", "server.pem",
                   "server.key", "known_hosts", ".claude/settings.local.json")
        for rel in ignored:
            rc = subprocess.run([git, "check-ignore", "-q", "--no-index", rel], cwd=_ROOT, check=False).returncode
            self.assertEqual(rc, 0, f"{rel} should be ignored")
        for rel in ("deploy/aiom/aiom-host.example.psd1", "deploy/aiom/aiom_host.ps1"):
            rc = subprocess.run([git, "check-ignore", "-q", "--no-index", rel], cwd=_ROOT, check=False).returncode
            self.assertEqual(rc, 1, f"{rel} must stay tracked")


def _inside_function(lines: list[str], index: int) -> bool:
    depth = 0
    in_function = False
    for line in lines[:index]:
        if re.match(r"^function\s", line):
            in_function = True
        if in_function:
            depth += line.count("{") - line.count("}")
            if depth <= 0 and "}" in line:
                in_function = False
                depth = 0
    return in_function


def _ps_quote(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def _get_aiom_host(config: Path) -> subprocess.CompletedProcess[str]:
    # Write through [Console] so PowerShell's host formatting cannot wrap long lines.
    script = (
        f"try {{ . {_ps_quote(_HELPER)}; [Console]::Out.WriteLine((Get-AiomHost -Path {_ps_quote(config)} | ConvertTo-Json -Compress)) }} "
        "catch { [Console]::Error.WriteLine($_.Exception.Message); exit 1 }"
    )
    return subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, check=False, timeout=120,
    )


@unittest.skipUnless(sys.platform == "win32", "Windows-only: runs Get-AiomHost under Windows PowerShell 5.1")
class TestGetAiomHostOnWindows(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _write(self, body: str) -> Path:
        path = self.tmp / "aiom-host.psd1"
        path.write_text(body, encoding="ascii")
        return path

    def test_tracked_template_loads(self) -> None:
        proc = _get_aiom_host(_EXAMPLE)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(
            json.loads(proc.stdout),
            {"OfficeIp": "192.0.2.10", "ZeroTierIp": "198.51.100.10",
             "TrustedCidrs": ["198.51.100.0/24", "203.0.113.0/24"], "HostName": "AIOM-EXAMPLE"},
        )

    def test_mask_form_and_single_network_are_accepted(self) -> None:
        path = self._write("@{ OfficeIp = '192.0.2.10'; ZeroTierIp = '198.51.100.10'; "
                           "TrustedCidrs = '192.0.2.0/255.255.255.0'; HostName = 'AIOM-1' }")
        proc = _get_aiom_host(path)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(json.loads(proc.stdout)["TrustedCidrs"], ["192.0.2.0/255.255.255.0"])

    def test_missing_file_stops_with_a_pointer_to_the_template(self) -> None:
        proc = _get_aiom_host(self.tmp / "absent.psd1")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("aiom host config not found", proc.stderr)
        self.assertIn("aiom-host.example.psd1", proc.stderr)

    def test_wrong_values_are_all_reported(self) -> None:
        path = self._write("@{ OfficeIp = '1'; ZeroTierIp = '192.0.2.300'; TrustedCidrs = @('192.0.2.0/33', 'x'); "
                           "HostName = 'bad name'; Extra = 1 }")
        proc = _get_aiom_host(path)
        self.assertNotEqual(proc.returncode, 0)
        err = proc.stderr
        for needle in ("unknown key 'Extra'", "OfficeIp must be", "ZeroTierIp must be",
                       "TrustedCidrs entry '192.0.2.0/33'", "TrustedCidrs entry 'x'", "HostName must be"):
            self.assertIn(needle, err)

    def test_code_in_the_file_is_refused(self) -> None:
        path = self._write("@{ OfficeIp = (Get-Date).ToString(); ZeroTierIp = '198.51.100.10'; "
                           "TrustedCidrs = @('192.0.2.0/24'); HostName = 'A' }")
        proc = _get_aiom_host(path)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("only plain values are allowed", proc.stderr)

    def test_empty_network_list_is_rejected(self) -> None:
        path = self._write("@{ OfficeIp = '192.0.2.10'; ZeroTierIp = '198.51.100.10'; TrustedCidrs = @(); HostName = 'A' }")
        proc = _get_aiom_host(path)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("TrustedCidrs must list at least one network", proc.stderr)


if __name__ == "__main__":
    unittest.main()
