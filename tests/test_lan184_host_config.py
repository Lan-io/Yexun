"""LAN-184: aiom addresses and host name live in a local host config, not in Git.

- Docs, root Markdown, ``deploy/``, and every file under ``tests/fixtures/`` (LAN-278) must not
  name private (RFC 1918) addresses or unapproved real identifiers. Design mockups
  (invented data) stay out of scope.
- ``tests/fixtures/`` uses a narrow, documented allowlist for approved synthetic placeholders
  and protocol pseudo-addresses (e.g. NTP local clock driver ``127.127.1.0``).
- ``setup_aion_web.ps1`` loads and checks the host config before it changes anything.
- On Windows (CI), ``Get-AiomHost`` really runs under Windows PowerShell 5.1: the tracked
  template loads, and a missing or wrong file stops with a clear message.
"""

from __future__ import annotations

import ipaddress
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_AIOM = _ROOT / "deploy" / "aiom"
_HELPER = _AIOM / "aiom_host.ps1"
_EXAMPLE = _AIOM / "aiom-host.example.psd1"
_SETUP_WEB = _AIOM / "setup_aion_web.ps1"
_FIXTURES = _ROOT / "tests" / "fixtures"

_OCTET = r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)"
_IPV4 = re.compile(
    r"(?<![\d.])(" + _OCTET + r"\." + _OCTET + r"\." + _OCTET + r"\." + _OCTET + r")(?!\.?\d)"
)
_PRIVATE = re.compile(
    r"(?<![\d.])(?:10\.(?:" + _OCTET + r")|172\.(?:1[6-9]|2\d|3[01])|192\.168)"
    r"\.(?:" + _OCTET + r")\.(?:" + _OCTET + r")(?!\.?\d)"
)
_IPV6_CANDIDATE = re.compile(
    r"(?<![0-9A-Fa-f:])[0-9A-Fa-f]{0,4}(?::[0-9A-Fa-f]{0,4}){2,7}(?![0-9A-Fa-f:])"
)
_DOC_IPV4_NETS = (
    ipaddress.ip_network("192.0.2.0/24"),
    ipaddress.ip_network("198.51.100.0/24"),
    ipaddress.ip_network("203.0.113.0/24"),
    ipaddress.ip_network("198.18.0.0/15"),
)
_DOC_IPV6_NET = ipaddress.ip_network("2001:db8::/32")
_HOST_NAME = re.compile(r"\bWIN-[A-Z0-9]{8,}\b")
_LEGACY_FLOOR_HOST = re.compile(r"\bSITE-[A-Z]-\d+F-[A-Za-z0-9_-]*", re.IGNORECASE)
_EDU_ISP_HINT = re.compile(r"\bCERNET\b", re.IGNORECASE)
_MAC_COLON_DASH = re.compile(
    r"(?<![0-9A-Fa-f:-])[0-9A-Fa-f]{2}([:-])(?:[0-9A-Fa-f]{2}\1){4}[0-9A-Fa-f]{2}(?![0-9A-Fa-f:-])"
)
_MAC_QUAD = re.compile(
    r"(?<![0-9A-Fa-f.-])[0-9A-Fa-f]{4}([-.])(?:[0-9A-Fa-f]{4}\1)[0-9A-Fa-f]{4}(?![0-9A-Fa-f.-])"
)
_MAC_BARE_KV = re.compile(r"(?i)\b(?:vsm_)?mac(?:[_ ]?addr(?:ess)?)?[ \t]*[:=][ \t]*([0-9A-Fa-f]{12})\b")
_ACCOUNT_PATTERNS = (
    re.compile(r"(?i)\b(?:user(?:name)?|account|login(?:[_ ]?name)?)[ \t]*[=:][ \t]*([A-Za-z0-9_.-]{1,64})(?=[-,;)\s\"']|$)"),
    re.compile(
        r"(?i)\b(?:ssh|sftp|scp|telnet|ftp|https?|web|netconf|console)\s+user\s+([A-Za-z0-9_.-]{1,64})\b"
    ),
    re.compile(r"(?i)\bAccepted\s+\S+\s+for\s+([A-Za-z0-9_.-]{1,64})\b"),
    re.compile(r"(?i)(?<=:\s)([A-Za-z0-9_.-]{1,64})(?=\s+logged\s+in\s+from\b)"),
    re.compile(
        r"(?i)\buser\s+([A-Za-z0-9_.-]{1,64})"
        r"(?=\s+(?:logged|login|logout|log\s+(?:in|out)|from|failed|succeeded|connected|disconnected)\b)"
    ),
    re.compile(r"(?i)\blocal-user\s+([A-Za-z0-9_.-]{1,64})\b"),
    re.compile(r"(?i)\buser-manage\s+user\s+([A-Za-z0-9_.-]{1,64})\b"),
    re.compile(r"(?i)\busm-user\s+v3\s+([A-Za-z0-9_.-]{1,64})\b"),
    re.compile(r"(?i)\bssh_key[ \t]*[:=][ \t]*[\"']?([A-Za-z0-9_.-]+)"),
    re.compile(r"只读账号[ \t]*`?([A-Za-z0-9_.-]+)`?"),
    re.compile(r"私钥[ \t]*`?([A-Za-z0-9_.-]+)`?"),
)
_SERIAL_PATTERNS = (
    re.compile(r"(?i)\bESN(?:[ \t]+of[ \t]+[^:\r\n]+)?[ \t]*:[ \t]*(\S+)"),
    re.compile(
        r"(?i)\b(?:(?:device|manu|product)[_ ]+)?(?:serial[_ ]+number|bar[_ ]?code|sn)"
        r"[ \t]*:[ \t]*(\S+)"
    ),
    re.compile(r"\(SERIAL\)(\S+)"),
)
_SERIAL_EMPTY = frozenset({"N/A", "NONE", "NULL", "-"})
_SERIAL_SYNTHETIC_PREFIXES = ("DEMO",)
_WIN_PATH = re.compile(r"(?<![A-Za-z])[A-Za-z]:\\[^\s\"'<>|,;]+")
_UNC_PATH = re.compile(r"\\\\[A-Za-z0-9._$-]+\\[^\s\"'<>|,;]+")
_POSIX_HOME = re.compile(r"(?:/Users/|/home/)[^\s\"'<>|,;]+")
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_CN_MOBILE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")


@dataclass(frozen=True)
class _FixtureAllowlistEntry:
    path: str
    category: str
    value: str
    reason: str


_NTP_LOCAL_CLOCK_REASON = (
    "Standard NTP undisciplined local-clock reference driver pseudo-IP; not a real host, "
    "required to preserve Huawei NTP failover log sequence."
)
_OPERATOR_LOG_REASON = (
    "Synthetic operator placeholder matching aion.demo.sanitize._ACCOUNT_PLACEHOLDERS; "
    "required to preserve SSH login/command log parsing syntax."
)
_PROBE_ACCOUNT_REASON = (
    "Synthetic read-only account/key name matching docs/device-inventory.example.json; "
    "required to document probe session setup."
)
_BASELINE_USER_REASON = (
    "Hand-written synthetic username in config_baseline fixture; required by "
    "tests/test_lan194_config_baseline.py baseline rule checks."
)
_DIFF_USER_REASON = (
    "Hand-written synthetic username in config_diff fixture; required by "
    "tests/test_lan189_config_diff.py cipher-masking and plaintext-redaction tests."
)

# Narrow per-(file, category, value) allowlist for approved synthetic fixture values.
# Never add whole directories, file types, or fixture families here.
_FIXTURE_ALLOWLIST: tuple[_FixtureAllowlistEntry, ...] = (
    _FixtureAllowlistEntry("huawei_s12700e_standard/logbuffer.txt", "ip", "127.127.1.0", _NTP_LOCAL_CLOCK_REASON),
    _FixtureAllowlistEntry(
        "huawei_s12700e_standard/standard_parse_baseline.json",
        "ip",
        "127.127.1.0",
        "Parsed baseline mirror of huawei_s12700e_standard/logbuffer.txt NTP local-clock driver entry.",
    ),
    _FixtureAllowlistEntry("h3c_s10506_standard/logbuffer.txt", "account", "operator", _OPERATOR_LOG_REASON),
    _FixtureAllowlistEntry(
        "h3c_s10506_standard/standard_parse_baseline.json", "account", "operator", _OPERATOR_LOG_REASON
    ),
    _FixtureAllowlistEntry("huawei_s12700e_standard/logbuffer.txt", "account", "operator", _OPERATOR_LOG_REASON),
    _FixtureAllowlistEntry(
        "huawei_s12700e_standard/standard_parse_baseline.json", "account", "operator", _OPERATOR_LOG_REASON
    ),
    _FixtureAllowlistEntry("dptech_adx3000_standard/PROBE_RESULTS.md", "account", "readonly", _PROBE_ACCOUNT_REASON),
    _FixtureAllowlistEntry("dptech_adx3000_standard/PROBE_RESULTS.md", "account", "readonly_rsa", _PROBE_ACCOUNT_REASON),
    _FixtureAllowlistEntry("dptech_lsw6600_standard/PROBE_RESULTS.md", "account", "readonly", _PROBE_ACCOUNT_REASON),
    _FixtureAllowlistEntry("dptech_lsw6600_standard/PROBE_RESULTS.md", "account", "readonly_rsa", _PROBE_ACCOUNT_REASON),
    _FixtureAllowlistEntry("h3c_s10506_standard/PROBE_RESULTS.md", "account", "readonly", _PROBE_ACCOUNT_REASON),
    _FixtureAllowlistEntry("h3c_s10506_standard/PROBE_RESULTS.md", "account", "readonly_rsa", _PROBE_ACCOUNT_REASON),
    _FixtureAllowlistEntry("huawei_s12700e_standard/PROBE_RESULTS.md", "account", "readonly", _PROBE_ACCOUNT_REASON),
    _FixtureAllowlistEntry(
        "huawei_s12700e_standard/PROBE_RESULTS.md", "account", "readonly_ecdsa", _PROBE_ACCOUNT_REASON
    ),
    _FixtureAllowlistEntry("huawei_s5720_standard/PROBE_RESULTS.md", "account", "readonly", _PROBE_ACCOUNT_REASON),
    _FixtureAllowlistEntry("huawei_s5720_standard/PROBE_RESULTS.md", "account", "readonly_rsa", _PROBE_ACCOUNT_REASON),
    _FixtureAllowlistEntry("config_baseline/h3c_clean.cfg", "account", "admin", _BASELINE_USER_REASON),
    _FixtureAllowlistEntry("config_baseline/h3c_hit.cfg", "account", "admin", _BASELINE_USER_REASON),
    _FixtureAllowlistEntry("config_baseline/h3c_hit.cfg", "account", "oldops", _BASELINE_USER_REASON),
    _FixtureAllowlistEntry("config_baseline/huawei_clean.cfg", "account", "admin", _BASELINE_USER_REASON),
    _FixtureAllowlistEntry("config_baseline/huawei_clean.cfg", "account", "nms-user", _BASELINE_USER_REASON),
    _FixtureAllowlistEntry("config_baseline/huawei_hit.cfg", "account", "admin", _BASELINE_USER_REASON),
    _FixtureAllowlistEntry("config_baseline/huawei_hit.cfg", "account", "oldops", _BASELINE_USER_REASON),
    _FixtureAllowlistEntry("config_diff/dptech_curr.cfg", "account", "ops", _DIFF_USER_REASON),
    _FixtureAllowlistEntry("config_diff/dptech_curr.cfg", "account", "tmp", _DIFF_USER_REASON),
    _FixtureAllowlistEntry("config_diff/dptech_prev.cfg", "account", "ops", _DIFF_USER_REASON),
    _FixtureAllowlistEntry("config_diff/dptech_prev.cfg", "account", "tmp", _DIFF_USER_REASON),
    _FixtureAllowlistEntry("config_diff/h3c_curr.cfg", "account", "admin", _DIFF_USER_REASON),
    _FixtureAllowlistEntry("config_diff/h3c_prev.cfg", "account", "admin", _DIFF_USER_REASON),
    _FixtureAllowlistEntry("config_diff/huawei_curr.cfg", "account", "ops", _DIFF_USER_REASON),
    _FixtureAllowlistEntry("config_diff/huawei_curr.cfg", "account", "tmp", _DIFF_USER_REASON),
    _FixtureAllowlistEntry("config_diff/huawei_prev.cfg", "account", "ops", _DIFF_USER_REASON),
    _FixtureAllowlistEntry("config_diff/huawei_prev.cfg", "account", "tmp", _DIFF_USER_REASON),
)


def _is_mask_or_zero(addr: ipaddress.IPv4Address) -> bool:
    n = int(addr)
    if n == 0:
        return True
    bits = bin(n)[2:].zfill(32)
    return "01" not in bits or "10" not in bits


def _is_locally_administered_unicast(hex_digits: str) -> bool:
    return (int(hex_digits[:2], 16) & 0x03) == 0x02


def _is_synthetic_serial(value: str) -> bool:
    cleaned = value.strip().rstrip(",")
    if not cleaned or cleaned.upper() in _SERIAL_EMPTY:
        return True
    return "00000000" in cleaned or cleaned.upper().startswith(_SERIAL_SYNTHETIC_PREFIXES)


def _fixture_files() -> list[Path]:
    return sorted(p for p in _FIXTURES.rglob("*") if p.is_file())


def scan_fixture_text(
    rel_path: str,
    text: str,
    *,
    allowlist: tuple[_FixtureAllowlistEntry, ...] = _FIXTURE_ALLOWLIST,
) -> list[tuple[int, str, str]]:
    """Return ``(line_no, category, value)`` findings for one fixture file."""
    allowed = {(e.path, e.category, e.value) for e in allowlist}
    findings: list[tuple[int, str, str]] = []

    for no, line in enumerate(text.splitlines(), 1):
        for m in _IPV4.finditer(line):
            ip = m.group(1)
            addr = ipaddress.IPv4Address(ip)
            if _is_mask_or_zero(addr) or any(addr in net for net in _DOC_IPV4_NETS):
                continue
            if addr.is_private and not addr.is_loopback:
                # RFC 1918 addresses are never allowed in public fixtures.
                findings.append((no, "ip", ip))
                continue
            if (rel_path, "ip", ip) not in allowed:
                findings.append((no, "ip", ip))

        for m in _IPV6_CANDIDATE.finditer(line):
            tok = m.group(0)
            if "::" not in tok and tok.count(":") < 7:
                continue
            try:
                addr6 = ipaddress.IPv6Address(tok)
            except ValueError:
                continue
            if addr6.is_loopback or addr6.is_unspecified or addr6 in _DOC_IPV6_NET:
                continue
            if (rel_path, "ipv6", tok) not in allowed:
                findings.append((no, "ipv6", tok))

        for pat in (_MAC_COLON_DASH, _MAC_QUAD):
            for m in pat.finditer(line):
                mac = m.group(0)
                digits = re.sub(r"[^0-9A-Fa-f]", "", mac)
                if not _is_locally_administered_unicast(digits):
                    findings.append((no, "mac", mac))
        for m in _MAC_BARE_KV.finditer(line):
            mac = m.group(1)
            if not _is_locally_administered_unicast(mac):
                findings.append((no, "mac", mac))

        for m in _HOST_NAME.finditer(line):
            findings.append((no, "hostname", m.group(0)))
        for m in _LEGACY_FLOOR_HOST.finditer(line):
            findings.append((no, "hostname", m.group(0)))
        for m in _EDU_ISP_HINT.finditer(line):
            findings.append((no, "org_hint", m.group(0)))

        for pat in _ACCOUNT_PATTERNS:
            for m in pat.finditer(line):
                acct = m.group(1)
                if (rel_path, "account", acct) not in allowed:
                    findings.append((no, "account", acct))

        for pat in _SERIAL_PATTERNS:
            for m in pat.finditer(line):
                serial = m.group(1)
                if not _is_synthetic_serial(serial):
                    findings.append((no, "serial", serial))

        for pat, cat in (
            (_WIN_PATH, "path"),
            (_UNC_PATH, "path"),
            (_POSIX_HOME, "path"),
            (_EMAIL, "email"),
            (_CN_MOBILE, "phone"),
        ):
            for m in pat.finditer(line):
                findings.append((no, cat, m.group(0)))

    return findings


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


class TestFixturePrivacy(unittest.TestCase):
    def test_all_fixtures_pass_privacy_scan(self) -> None:
        files = _fixture_files()
        self.assertGreaterEqual(len(files), 140)
        hits: list[str] = []
        for path in files:
            rel = path.relative_to(_FIXTURES).as_posix()
            text = path.read_text(encoding="utf-8")
            for no, cat, value in scan_fixture_text(rel, text):
                hits.append(f"tests/fixtures/{rel}:{no}: [{cat}] {value}")
        self.assertEqual(
            hits,
            [],
            "sanitize fixture identifiers or add a narrow justified allowlist entry (LAN-278)",
        )

    def test_scanner_catches_prohibited_patterns(self) -> None:
        cases = (
            ("ip", "peer 10.20.30.40"),
            ("ip", "ref 172.20.1.5"),
            ("ip", "mgmt 192.168.10.2"),
            ("ip", "cgnat 100.64.0.9"),
            ("ip", "pub 8.8.8.8"),
            ("ip", "loopback 127.0.0.1"),
            ("ipv6", "addr 2001:4860:4860::8888"),
            ("mac", "Stack MAC: 0011-2233-4455"),
            ("mac", "arp 00:11:22:33:44:55"),
            ("mac", "multicast 03aa-bb01-0001"),
            ("mac", "mac_address:001122334455"),
            ("mac", "mac_addr:001122334455"),
            ("mac", "vsm_mac_address:001122334455"),
            ("serial", "ESN of chassis 1: AB12C3456789"),
            ("serial", "device_serial_number:AB12C3456789"),
            ("serial", "SERIAL_NUMBER: AB12C3456789"),
            ("serial", "Product Serial Number: AB12C3456789"),
            ("serial", "BarCode: AB12C3456789"),
            ("serial", "SN: SYN123456789"),
            ("serial", "(SERIAL)AB12C3456789"),
            ("account", "-User=realop-IPAddr=192.0.2.10"),
            ("account", "UserName=realop,"),
            ("account", "user: realop"),
            ("account", "account=realop"),
            ("account", "login=realop"),
            ("account", "ssh_key: realop_rsa"),
            ("account", "SSH user realop (IP: 192.0.2.10)"),
            ("account", "Accepted publickey for realop from 192.0.2.10"),
            ("account", "SHELL_LOGIN: realop logged in from 192.0.2.10."),
            ("account", "user realop log out"),
            ("account", "local-user alice class manage"),
            ("account", "user-manage user bob password x"),
            ("account", "只读账号 realop，私钥 realop_rsa"),
            ("hostname", "host WIN-ABCDEFGH12"),
            ("hostname", "SITE-A-9F-Core-01"),
            ("hostname", "site-a-9f-core-01"),
            ("org_hint", "vlan-if110 up up 198.51.100.1/30 CERNET"),
            ("path", r"saved to C:\Users\alice\data.txt"),
            ("path", r"\\filesrv\share\dump.cfg"),
            ("path", "opened /Users/alice/notes.md"),
            ("email", "contact ops@example.org"),
            ("phone", "tel 13812345678"),
        )
        for expected_cat, sample in cases:
            with self.subTest(category=expected_cat, sample=sample):
                found = scan_fixture_text("synthetic/sample.txt", sample, allowlist=())
                self.assertIn(expected_cat, [cat for _no, cat, _val in found], found)

    def test_scanner_accepts_approved_synthetic_patterns(self) -> None:
        safe = "\n".join(
            [
                "addr 192.0.2.10 mask 255.255.255.0 gw 198.51.100.1 peer 203.0.113.5 bench 198.18.0.1",
                "default 0.0.0.0 wildcard 0.0.0.255 v6 2001:db8::1234",
                "OID 1.3.6.1.4.1.2011.5.25.134.2.5 version 7.1.070",
                "Stack MAC: 02aa-bb01-0001 peer 02:aa:bb:01:00:02",
                "mac_address:02AABB020001",
                "manu_serial_number:",
                "product_oid:2106108",
                "ESN of device: 21020000000000000008",
                "device_serial_number:21023500000000000011",
                "Serial Number: DEMO00012345",
            ]
        )
        self.assertEqual(scan_fixture_text("synthetic/safe.txt", safe, allowlist=()), [])

    def test_allowlist_entries_are_justified_and_active(self) -> None:
        keys = [(e.path, e.category, e.value) for e in _FIXTURE_ALLOWLIST]
        self.assertEqual(len(keys), len(set(keys)), "duplicate allowlist entry")
        for entry in _FIXTURE_ALLOWLIST:
            with self.subTest(entry=(entry.path, entry.category, entry.value)):
                self.assertTrue(entry.reason.strip(), "allowlist entry must explain safety and necessity")
                path = _FIXTURES / entry.path
                self.assertTrue(path.is_file(), f"stale allowlist path: {entry.path}")
                # Removing this single entry must trigger a finding for the exact (category, value).
                without = tuple(e for e in _FIXTURE_ALLOWLIST if e != entry)
                hits = scan_fixture_text(entry.path, path.read_text(encoding="utf-8"), allowlist=without)
                self.assertIn(
                    (entry.category, entry.value),
                    {(cat, val) for _no, cat, val in hits},
                    f"stale or unnecessary allowlist entry: {entry}",
                )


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
