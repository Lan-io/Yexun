"""Read-only command guard (AGENTS.md Hard Rules: read-only account, no writes).

The device account is read-only, but that is the device's guard, not ours.
This test is the code-side guard: every command the collectors can send must
be one read-only line.

Covered sources:

- every ``basic`` / ``standard`` table any registered vendor plugin returns,
  for each device type in the inventory plus ``None``;
- every registered series command (``profiles/capabilities``);
- the session-local paging commands the SSH client sends after login;
- the ``PROBES`` tables (candidates and extras) of ``scripts/probe_*.py``.

Allowed:

- a single line whose first word is the vendor's read verb
  (``_READ_VERB``: Huawei / H3C ``display``, DPtech ``show``), with no
  pipe, redirect, or command separator;
- exactly the session-local paging commands in ``_PAGING_COMMANDS``. They
  change the current session only and are never saved.

A new vendor, verb, or paging command fails here until this file is updated
on purpose. Do not widen the rule to make a table pass.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from types import ModuleType
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from aion.profiles.capabilities import series_profiles  # noqa: E402
from aion.ssh import client as ssh_client  # noqa: E402
from aion.vendors import REGISTRY  # noqa: E402

# Inventory vendor -> the only verb a collection command may start with.
_READ_VERB: dict[str, str] = {
    "Huawei": "display",
    "H3C": "display",
    "DPtech": "show",
}

# Session-local paging disable. Huawei: ``screen-length 0 temporary``;
# H3C Comware: ``screen-length disable`` (user view, current session only).
_PAGING_COMMANDS = frozenset({"screen-length 0 temporary", "screen-length disable"})

# Characters that could chain, pipe, redirect, or trigger interactive help on a device CLI.
_FORBIDDEN_CHARS = ("\n", "\r", ";", "|", ">", "<", "&", "?")

_PROFILES = ("basic", "standard", "deep")
_BASE_DEVICE_TYPES: tuple[str | None, ...] = (
    None,
    "switch",
    "firewall",
    "loadbalancer",
    "wlc",
)


def readonly_violation(vendor: str, command: str) -> str | None:
    """Return why ``command`` is not allowed for ``vendor``, or None."""
    verb = _READ_VERB.get(vendor)
    if verb is None:
        return f"no read verb registered for vendor {vendor!r}"
    for ch in _FORBIDDEN_CHARS:
        if ch in command:
            return f"forbidden character {ch!r}"
    for ch in command:
        if ord(ch) < 0x20 or ord(ch) == 0x7F:
            return f"forbidden control character {ch!r}"
    if command != command.strip() or "  " in command:
        return "leading, trailing or double spaces"
    words = command.split(" ")
    if words[0] != verb:
        return f"must start with {verb!r}"
    if len(words) < 2:
        return f"bare {verb!r} with no target"
    return None


def _inventory_device_types() -> set[str]:
    # The tracked example mirrors the real (gitignored) inventory's device types.
    data: Any = json.loads(
        (_ROOT / "docs" / "device-inventory.example.json").read_text(encoding="utf-8")
    )
    devices = data["devices"] if isinstance(data, dict) else data
    return {str(d["device_type"]) for d in devices if d.get("device_type")}


def _plugin_commands() -> list[tuple[str, str, str]]:
    """(vendor, origin, command) for every table a registered plugin returns."""
    types: list[str | None] = list(_BASE_DEVICE_TYPES)
    types.extend(sorted(_inventory_device_types() - {t for t in types if t}))
    out: list[tuple[str, str, str]] = []
    for plugin in REGISTRY.all_plugins():
        for profile in _PROFILES:
            for dtype in types:
                if not plugin.supports(profile, dtype):
                    continue
                for cmd in plugin.commands(profile, dtype):
                    origin = f"{profile}/{dtype}/{cmd.name}"
                    out.append((plugin.vendor, origin, cmd.command))
    return out


def _series_commands() -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    for profile in series_profiles():
        for cmd in profile.commands:
            origin = f"series/{'/'.join(profile.series)}/{cmd.name}"
            out.append((profile.vendor, origin, cmd.command))
    return out


_PROBE_VENDORS: dict[str, str] = {
    "probe_huawei_standard.py": "Huawei",
    "probe_h3c_standard.py": "H3C",
    "probe_dptech_standard.py": "DPtech",
    "probe_dptech_adx_standard.py": "DPtech",
}


def _load_script(path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"_probe_{path.stem}", str(path))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Probe scripts define dataclasses, which look their module up here.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _probe_commands() -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    for name, vendor in _PROBE_VENDORS.items():
        module = _load_script(_ROOT / "scripts" / name)
        probes: list[dict[str, Any]] = module.PROBES
        for spec in probes:
            origin = f"{name}/{spec['name']}"
            for cmd in spec.get("candidates") or []:
                out.append((vendor, origin, str(cmd)))
            for extra in spec.get("extras") or []:
                cmd = extra if isinstance(extra, str) else extra["command"]
                out.append((vendor, f"{origin}/extra", str(cmd)))
    return out


def _is_inline_string(node: ast.AST) -> bool:
    """True when ``node`` constructs or evaluates directly to an inline string."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return True
    if isinstance(node, ast.JoinedStr):
        return True
    if isinstance(node, ast.BinOp):
        return _is_inline_string(node.left) or _is_inline_string(node.right)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "format"
    ):
        return _is_inline_string(node.func.value)
    if isinstance(node, ast.IfExp):
        return _is_inline_string(node.body) or _is_inline_string(node.orelse)
    return False


def _call_command_arg(call: ast.Call) -> tuple[str, ast.AST] | None:
    """Return (callee_label, command_arg) for ``_run_command(...)`` or ``client.run(...)``."""
    if isinstance(call.func, ast.Name) and call.func.id == "_run_command":
        if len(call.args) >= 2:
            return "_run_command", call.args[1]
        for kw in call.keywords:
            if kw.arg == "command":
                return "_run_command", kw.value
    if (
        isinstance(call.func, ast.Attribute)
        and call.func.attr == "run"
        and isinstance(call.func.value, ast.Name)
        and call.func.value.id == "client"
    ):
        if call.args:
            return "client.run", call.args[0]
        for kw in call.keywords:
            if kw.arg == "command":
                return "client.run", kw.value
    return None


def _probe_inline_command_violations(source: str, filename: str) -> list[str]:
    """Detect inline command literals passed to ``_run_command`` or ``client.run`` outside ``PROBES``."""
    tree = ast.parse(source, filename=filename)

    inline_string_funcs: set[str] = set()
    module_inline_vars: set[str] = set()
    for stmt in tree.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if any(
                isinstance(n, ast.Return) and n.value is not None and _is_inline_string(n.value)
                for n in ast.walk(stmt)
            ):
                inline_string_funcs.add(stmt.name)
        elif isinstance(stmt, ast.Assign) and _is_inline_string(stmt.value):
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    module_inline_vars.add(target.id)
        elif (
            isinstance(stmt, ast.AnnAssign)
            and stmt.value is not None
            and isinstance(stmt.target, ast.Name)
            and _is_inline_string(stmt.value)
        ):
            module_inline_vars.add(stmt.target.id)

    def _is_inline_expr(expr: ast.AST, local_inline_vars: set[str]) -> bool:
        if _is_inline_string(expr):
            return True
        if (
            isinstance(expr, ast.Call)
            and isinstance(expr.func, ast.Name)
            and expr.func.id in inline_string_funcs
        ):
            return True
        if isinstance(expr, ast.Name) and (
            expr.id in local_inline_vars or expr.id in module_inline_vars
        ):
            return True
        return False

    violations: list[str] = []
    scopes: list[ast.Module | ast.FunctionDef | ast.AsyncFunctionDef] = [
        tree,
        *(n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))),
    ]
    for scope in scopes:
        local_inline_vars: set[str] = set()
        for node in scope.body:
            for sub in ast.walk(node):
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)) and sub is not scope:
                    continue
                if isinstance(sub, ast.Assign) and _is_inline_expr(sub.value, local_inline_vars):
                    for target in sub.targets:
                        if isinstance(target, ast.Name):
                            local_inline_vars.add(target.id)
                elif (
                    isinstance(sub, ast.AnnAssign)
                    and sub.value is not None
                    and isinstance(sub.target, ast.Name)
                    and _is_inline_expr(sub.value, local_inline_vars)
                ):
                    local_inline_vars.add(sub.target.id)
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    found = _call_command_arg(sub)
                    if found is None:
                        continue
                    callee, cmd_arg = found
                    if _is_inline_expr(cmd_arg, local_inline_vars):
                        violations.append(
                            f"{filename}:{sub.lineno}: {callee}() receives inline command outside PROBES"
                        )
    # Deduplicate while preserving order (module walk + function walk can see the same call).
    return list(dict.fromkeys(violations))


class TestReadonlyCommandWhitelist(unittest.TestCase):
    def _assert_all_readonly(self, rows: list[tuple[str, str, str]]) -> None:
        bad = [
            f"{vendor} {origin}: {command!r} ({why})"
            for vendor, origin, command in rows
            if (why := readonly_violation(vendor, command)) is not None
        ]
        self.assertEqual(bad, [], "non-read-only commands:\n" + "\n".join(bad))

    def test_every_registered_vendor_has_a_read_verb(self) -> None:
        missing = [v for v in REGISTRY.names() if v not in _READ_VERB]
        self.assertEqual(missing, [], "add the vendor's read verb to _READ_VERB on purpose")

    def test_plugin_tables_are_readonly(self) -> None:
        rows = _plugin_commands()
        vendors = {vendor for vendor, _, _ in rows}
        self.assertEqual(vendors, set(REGISTRY.names()))
        self._assert_all_readonly(rows)

    def test_series_commands_are_readonly(self) -> None:
        self._assert_all_readonly(_series_commands())

    def test_probe_tables_are_readonly(self) -> None:
        found = sorted(p.name for p in (_ROOT / "scripts").glob("probe_*.py"))
        self.assertEqual(found, sorted(_PROBE_VENDORS), "register new probe scripts here")
        rows = _probe_commands()
        self.assertTrue(rows)
        self._assert_all_readonly(rows)
        inline_violations: list[str] = []
        for name in found:
            path = _ROOT / "scripts" / name
            inline_violations.extend(
                _probe_inline_command_violations(path.read_text(encoding="utf-8"), name)
            )
        self.assertEqual(
            inline_violations,
            [],
            "probe scripts must route all commands through PROBES:\n" + "\n".join(inline_violations),
        )

    def test_paging_commands_are_exactly_the_session_local_ones(self) -> None:
        sent = getattr(ssh_client, "_DISABLE_PAGING_COMMANDS")
        self.assertEqual(frozenset(sent), _PAGING_COMMANDS)
        self.assertEqual(len(sent), len(_PAGING_COMMANDS))


class TestReadonlyViolationRejects(unittest.TestCase):
    """The checker itself must reject write and chained commands."""

    def test_rejects_write_and_mode_commands(self) -> None:
        for vendor, command in (
            ("Huawei", "save"),
            ("Huawei", "system-view"),
            ("Huawei", "undo info-center enable"),
            ("H3C", "reset counters interface"),
            ("H3C", "reboot"),
            ("DPtech", "configure"),
            ("DPtech", "display version"),
            ("Huawei", "show version"),
            ("Huawei", "dis version"),
            ("Huawei", "display"),
            ("Huawei", " display version"),
        ):
            with self.subTest(vendor=vendor, command=command):
                self.assertIsNotNone(readonly_violation(vendor, command))

    def test_rejects_chaining_and_redirects(self) -> None:
        for command in (
            "display version\nsave",
            "display version\rsave",
            "display version; save",
            "display current-configuration | redirect flash:/x.cfg",
            "display current-configuration > flash:/x.cfg",
            "display version?",
            "display\tversion",
            "display version\x00",
            "display version\x03",
            "display version\x1a",
            "display version\x1b",
            "display version\x7f",
        ):
            with self.subTest(command=command):
                self.assertIsNotNone(readonly_violation("Huawei", command))

    def test_ast_guard_rejects_inline_probe_commands(self) -> None:
        samples = (
            'def f(client):\n    _run_command(client, "display version")\n',
            'def f(client):\n    client.run("display version")\n',
            'def f(client):\n    extra = "display logbuffer starttime"\n    _run_command(client, extra)\n',
            'def _cmd():\n    return f"display logbuffer {1}"\ndef f(client):\n    c = _cmd()\n    _run_command(client, c)\n',
        )
        for sample in samples:
            with self.subTest(sample=sample):
                self.assertTrue(_probe_inline_command_violations(sample, "probe_sample.py"))

    def test_rejects_unknown_vendor(self) -> None:
        self.assertIsNotNone(readonly_violation("Cisco", "show version"))

    def test_accepts_plain_read_commands(self) -> None:
        self.assertIsNone(readonly_violation("Huawei", "display logbuffer size 50"))
        self.assertIsNone(readonly_violation("DPtech", "show logging syslog recent 50"))


if __name__ == "__main__":
    unittest.main()
