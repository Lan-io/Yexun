"""Model side-commentary base (LAN-190). No real model, no network beyond 127.0.0.1.

Recorded answers: tests/fixtures/assist/. Inventory: docs/device-inventory.example.json.
"""

from __future__ import annotations

import ast
import http.server
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
_SRC = _ROOT / "src"
for p in (_SRC, _ROOT / "tests"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from aion.assist.check import command_violation, fact_errors, identifier_numbers, numbers_in, schema_errors  # noqa: E402
from aion.assist.client import ChatClient, urllib_transport  # noqa: E402
from aion.assist.pseudonym import Pseudonymizer  # noqa: E402
from aion.assist.run import AssistRefused, UseCase, input_hash, run_use_case, write_result  # noqa: E402
from aion.assist.settings import AssistSettings, DataLevel, parse_assist  # noqa: E402
from aion.config import ConfigError  # noqa: E402
from test_readonly_commands import readonly_violation  # noqa: E402

_FIX = _ROOT / "tests" / "fixtures" / "assist"
_INVENTORY: list[dict[str, Any]] = json.loads(
    (_ROOT / "docs" / "device-inventory.example.json").read_text(encoding="utf-8")
)
_DEV = _INVENTORY[0]  # dev-01, H3C
_SALT = b"lan190-test-salt"

_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "device_ids", "commands"],
    "properties": {
        "summary": {"type": "string", "maxLength": 500},
        "device_ids": {"type": "array", "maxItems": 10, "items": {"type": "string"}},
        "commands": {
            "type": "array",
            "maxItems": 5,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["device_id", "command"],
                "properties": {"device_id": {"type": "string"}, "command": {"type": "string", "maxLength": 200}},
            },
        },
    },
}


def _use_case(level: DataLevel = DataLevel.SUMMARY) -> UseCase:
    return UseCase(
        name="test_case",
        level=level,
        prompt_version="test-v1",
        system_prompt="Summarize. Answer in JSON.",
        answer_schema=_SCHEMA,
    )


def _input() -> dict[str, Any]:
    return {
        "date": "2026-12-14",
        "devices": [
            {
                "device_id": _DEV["id"],
                "hostname": _DEV["hostname"],
                "management_ip": _DEV["management_ip"],
                "serial_number": "210235A1ABCDEF123456",
                "risk_count": 2,
                "cpu_percent": 91,
                "note": f"{_DEV['hostname']} uplink flap from {_DEV['management_ip']}",
            }
        ],
    }


class FakeTransport:
    """Replays one recorded envelope; records every request. ``probe_status`` for /models."""

    def __init__(self, fixture: str | None = "answer_ok.json", probe_status: int = 200) -> None:
        self.fixture = fixture
        self.probe_status = probe_status
        self.requests: list[tuple[str, str, dict[str, str], bytes | None]] = []

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None, timeout: float
    ) -> tuple[int, bytes]:
        self.requests.append((method, url, headers, body))
        if url.endswith("/models"):
            return self.probe_status, b'{"data": []}'
        assert body is not None and self.fixture is not None
        sent = json.loads(body.decode("utf-8"))
        user = json.loads(sent["messages"][1]["content"])
        host = user["devices"][0]["hostname"]
        envelope = (_FIX / self.fixture).read_text(encoding="utf-8").replace("{host}", host)
        return 200, envelope.encode("utf-8")

    @property
    def posts(self) -> list[bytes]:
        return [b for m, _u, _h, b in self.requests if m == "POST" and b is not None]


class _Env:
    def __init__(self, **host: Any) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        token = self.dir / "dev-mac.token"
        token.write_text("sk-test-token\n", encoding="utf-8")
        raw = {
            "base_url": "http://192.0.2.200:1234/v1",
            "model": "ornith-1.5-35b-a3b-uncensored-mlx",
            "token_file": str(token),
            "levels": ["summary", "log"],
            "real_names": False,
            "personal": True,
        }
        raw.update(host)
        self.settings = parse_assist(
            {"enabled": True, "current": "dev-mac", "hosts": {"dev-mac": raw}}, program_root=self.dir
        )

    def close(self) -> None:
        self._tmp.cleanup()


class SettingsTests(unittest.TestCase):
    def _host(self, **over: Any) -> dict[str, Any]:
        raw: dict[str, Any] = {
            "base_url": "http://192.0.2.200:1234/v1",
            "model": "m",
            "token_file": "t.token",
            "levels": ["summary"],
        }
        raw.update(over)
        return raw

    def _parse(self, **over: Any) -> AssistSettings:
        return parse_assist({"enabled": True, "current": "h", "hosts": {"h": self._host(**over)}}, program_root=_ROOT)

    def test_missing_section_is_disabled(self) -> None:
        for raw in (None, {}, {"enabled": False}):
            s = parse_assist(raw, program_root=_ROOT)
            self.assertFalse(s.enabled)
            self.assertIsNone(s.current_host())

    def test_defaults_deny(self) -> None:
        host = self._parse().hosts["h"]
        self.assertFalse(host.real_names)
        self.assertFalse(host.accepts(DataLevel.LOG))
        self.assertFalse(host.accepts(DataLevel.CONFIG))
        self.assertEqual(host.base_url, "http://192.0.2.200:1234/v1")
        self.assertEqual(host.token_file, _ROOT / "t.token")

    def test_personal_device_never_takes_config(self) -> None:
        with self.assertRaisesRegex(ConfigError, "personal"):
            self._parse(personal=True, levels=["summary", "config"])

    def test_cloud_host_summary_only_pseudonymized(self) -> None:
        with self.assertRaises(ConfigError):
            self._parse(cloud=True, levels=["summary", "log"])
        with self.assertRaises(ConfigError):
            self._parse(cloud=True, levels=["summary"], real_names=True)
        self.assertTrue(self._parse(cloud=True, levels=["summary"]).hosts["h"].cloud)

    def test_bad_values(self) -> None:
        for over in (
            {"base_url": "ftp://192.0.2.1/v1"},
            {"base_url": "http://user:pw@192.0.2.1/v1"},
            {"base_url": "http://192.0.2.1/v1?x=1"},
            {"base_url": "http://192.0.2.1/other"},
            {"levels": []},
            {"levels": ["everything"]},
            {"model": ""},
            {"token_file": ""},
            {"timeout_s": 0},
            {"timeout_s": True},
            {"real_names": "yes"},
            {"surprise": 1},
        ):
            with self.subTest(over=over), self.assertRaises(ConfigError):
                self._parse(**over)

    def test_current_must_name_a_host(self) -> None:
        with self.assertRaises(ConfigError):
            parse_assist({"enabled": True, "current": "", "hosts": {}}, program_root=_ROOT)
        with self.assertRaises(ConfigError):
            parse_assist({"enabled": False, "current": "x", "hosts": {}}, program_root=_ROOT)
        with self.assertRaises(ConfigError):
            parse_assist({"enabled": False, "hosts": [], "other": 1}, program_root=_ROOT)

    def test_example_settings_section_parses(self) -> None:
        import yaml

        example = yaml.safe_load((_ROOT / "config" / "settings.example.yaml").read_text(encoding="utf-8"))
        settings = parse_assist(example.get("assist"), program_root=_ROOT)
        self.assertFalse(settings.enabled)


class GateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = _Env()

    def tearDown(self) -> None:
        self.env.close()

    def test_disabled_sends_nothing(self) -> None:
        fake = FakeTransport()
        off = AssistSettings(enabled=False, current="dev-mac", hosts=self.env.settings.hosts)
        with self.assertRaises(AssistRefused) as ctx:
            run_use_case(off, _use_case(), _input(), inventory=_INVENTORY, transport=fake)
        self.assertEqual(ctx.exception.code, "disabled")
        self.assertEqual(fake.requests, [])

    def test_config_level_never_goes_to_a_host_that_does_not_accept_it(self) -> None:
        fake = FakeTransport()
        with self.assertRaises(AssistRefused) as ctx:
            run_use_case(self.env.settings, _use_case(DataLevel.CONFIG), _input(), inventory=_INVENTORY, transport=fake)
        self.assertEqual(ctx.exception.code, "level_refused")
        self.assertEqual(fake.requests, [])

    def test_every_level_host_combination(self) -> None:
        # Exhaustive: a level is sent only when the host lists it.
        for levels in (["summary"], ["log"], ["summary", "log"], ["config"], ["summary", "log", "config"]):
            env = _Env(levels=levels, personal=False)
            try:
                for level in DataLevel:
                    fake = FakeTransport()
                    with self.subTest(levels=levels, level=level.value):
                        if level.value in levels:
                            result = run_use_case(
                                env.settings, _use_case(level), _input(), inventory=_INVENTORY, transport=fake, salt=_SALT
                            )
                            self.assertEqual(result.status, "ok", result.errors)
                            self.assertEqual(len(fake.posts), 1)
                        else:
                            with self.assertRaises(AssistRefused):
                                run_use_case(env.settings, _use_case(level), _input(), inventory=_INVENTORY, transport=fake)
                            self.assertEqual(fake.requests, [])
            finally:
                env.close()

    def test_unmasked_cipher_is_refused(self) -> None:
        fake = FakeTransport()
        data = _input()
        data["devices"][0]["note"] = "snmp-agent community read cipher %^%#AbCdEf%^%#"
        with self.assertRaises(AssistRefused) as ctx:
            run_use_case(self.env.settings, _use_case(), data, inventory=_INVENTORY, transport=fake)
        self.assertEqual(ctx.exception.code, "unmasked_secret")
        self.assertEqual(fake.requests, [])

    def test_missing_token_refused(self) -> None:
        (self.env.dir / "dev-mac.token").unlink()
        fake = FakeTransport()
        with self.assertRaises(AssistRefused) as ctx:
            run_use_case(self.env.settings, _use_case(), _input(), inventory=_INVENTORY, transport=fake)
        self.assertEqual(ctx.exception.code, "no_token")
        self.assertEqual(fake.requests, [])

    def test_offline_host_gets_only_the_probe(self) -> None:
        fake = FakeTransport(probe_status=503)
        with self.assertRaises(AssistRefused) as ctx:
            run_use_case(self.env.settings, _use_case(), _input(), inventory=_INVENTORY, transport=fake)
        self.assertEqual(ctx.exception.code, "offline")
        self.assertEqual([m for m, *_ in fake.requests], ["GET"])
        self.assertIsNone(fake.requests[0][3])


class PseudonymTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = _Env()

    def tearDown(self) -> None:
        self.env.close()

    def test_outgoing_input_has_no_real_name_and_answer_is_restored(self) -> None:
        fake = FakeTransport()
        result = run_use_case(self.env.settings, _use_case(), _input(), inventory=_INVENTORY, transport=fake, salt=_SALT)
        self.assertEqual(result.status, "ok", result.errors)
        sent = fake.posts[0].decode("utf-8")
        for real in (_DEV["hostname"], _DEV["management_ip"], "210235A1ABCDEF123456"):
            self.assertNotIn(real, sent)
        for row in _INVENTORY:
            self.assertNotIn(str(row["hostname"]), sent)
        assert result.answer is not None
        self.assertIn(_DEV["hostname"], result.answer["summary"])
        self.assertTrue(result.provenance["pseudonymized"])

    def test_real_names_host_gets_real_names(self) -> None:
        env = _Env(real_names=True, personal=False)
        try:
            fake = FakeTransport()
            result = run_use_case(env.settings, _use_case(), _input(), inventory=_INVENTORY, transport=fake)
            self.assertEqual(result.status, "ok", result.errors)
            self.assertIn(_DEV["hostname"], fake.posts[0].decode("utf-8"))
            self.assertFalse(result.provenance["pseudonymized"])
        finally:
            env.close()

    def test_leak_scan_finds_originals(self) -> None:
        pseudo = Pseudonymizer(_INVENTORY, _SALT)
        pseudo.learn(_input())
        clean = json.dumps(pseudo.apply(_input()), ensure_ascii=False)
        self.assertEqual(pseudo.leaks(clean), [])
        self.assertIn("hostname", pseudo.leaks(clean + " " + _DEV["hostname"]))
        self.assertIn("ipv4", pseudo.leaks(clean + " 10.20.30.40"))
        self.assertIn("serial", pseudo.leaks(clean + " 210235A1ABCDEF123456"))

    def test_leak_refuses_the_whole_item(self) -> None:
        fake = FakeTransport()
        original = Pseudonymizer.apply
        try:
            Pseudonymizer.apply = lambda self, payload: payload  # type: ignore[method-assign]
            with self.assertRaises(AssistRefused) as ctx:
                run_use_case(self.env.settings, _use_case(), _input(), inventory=_INVENTORY, transport=fake)
        finally:
            Pseudonymizer.apply = original  # type: ignore[method-assign]
        self.assertEqual(ctx.exception.code, "leak")
        self.assertEqual(fake.requests, [])


class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.env = _Env()

    def tearDown(self) -> None:
        self.env.close()

    def _run(self, fixture: str) -> Any:
        return run_use_case(
            self.env.settings, _use_case(), _input(), inventory=_INVENTORY, transport=FakeTransport(fixture), salt=_SALT
        )

    def test_good_answer_and_provenance(self) -> None:
        result = self._run("answer_ok.json")
        self.assertEqual(result.status, "ok")
        prov = result.provenance
        for key in ("host", "model", "level", "prompt_version", "input_sha256", "started_at", "finished_at", "check"):
            self.assertIn(key, prov)
        self.assertEqual(prov["check"], "passed")
        self.assertEqual(prov["input_sha256"], input_hash(_use_case(), _input()))

    def test_rejected_answers_keep_no_text(self) -> None:
        for fixture, needle in (
            ("answer_invented_number.json", "numbers not in the input"),
            ("answer_write_command.json", "not read-only"),
            ("answer_unknown_device.json", "not in inventory"),
            ("answer_bad_schema.json", "not allowed"),
        ):
            with self.subTest(fixture=fixture):
                result = self._run(fixture)
                self.assertEqual(result.status, "failed")
                self.assertIsNone(result.answer)
                self.assertTrue(any(needle in e for e in result.errors), result.errors)
                self.assertEqual(result.provenance["check"], "failed")

    def test_write_words_in_text(self) -> None:
        answer = {"summary": "先 system-view 再看", "device_ids": [], "commands": []}
        self.assertTrue(fact_errors(answer, model_input={}, inventory=_INVENTORY))
        ok = {"summary": "建议查看接口计数", "device_ids": [], "commands": []}
        self.assertEqual(fact_errors(ok, model_input={}, inventory=_INVENTORY), [])

    def test_numbers(self) -> None:
        self.assertEqual(numbers_in("CPU 91% 于 2026-12-14，3.0 倍"), {"91", "2026", "12", "14", "3"})
        self.assertEqual(numbers_in({"a": 2, "b": [1.5, True]}), {"2", "1.5"})
        self.assertEqual(identifier_numbers("GigabitEthernet4/1/2 Vlanif522 Optical4 FAN1 40GE1/0/1"), {"4", "522", "1", "40"})
        self.assertEqual(identifier_numbers("192.0.2.11"), set())
        model_input = {"ports": ["GigabitEthernet4/1/2", "Vlanif522", "40GE1/0/1"], "ip": "192.0.2.11"}
        ok = {"summary": "检查 4 号槽位、Vlanif522 与 40GE1/0/1", "device_ids": [], "commands": []}
        self.assertEqual(fact_errors(ok, model_input=model_input, inventory=_INVENTORY), [])
        bad_port = {"summary": "检查 9 号槽位", "device_ids": [], "commands": []}
        self.assertTrue(fact_errors(bad_port, model_input=model_input, inventory=_INVENTORY))
        bad_ip = {"summary": "检查 192 号节点", "device_ids": [], "commands": []}
        self.assertTrue(fact_errors(bad_ip, model_input=model_input, inventory=_INVENTORY))

    def test_schema_subset(self) -> None:
        self.assertEqual(schema_errors({"summary": "x", "device_ids": [], "commands": []}, _SCHEMA), [])
        self.assertTrue(schema_errors({"summary": 1, "device_ids": [], "commands": []}, _SCHEMA))
        self.assertTrue(schema_errors({"summary": "x" * 501, "device_ids": [], "commands": []}, _SCHEMA))
        self.assertTrue(schema_errors({"summary": "x", "device_ids": ["a"] * 11, "commands": []}, _SCHEMA))
        self.assertTrue(schema_errors([], _SCHEMA))
        self.assertTrue(schema_errors(True, {"type": "integer"}))

    def test_command_rule_matches_the_guard_test(self) -> None:
        corpus = [
            ("Huawei", "display version"),
            ("H3C", "display interface brief"),
            ("DPtech", "show version"),
            ("Huawei", "display"),
            ("Huawei", "show version"),
            ("DPtech", "display version"),
            ("Huawei", "display version | include x"),
            ("Huawei", "display version; reboot"),
            ("Huawei", " display version"),
            ("Huawei", "display  version"),
            ("Huawei", "undo info-center enable"),
            ("Huawei", "system-view"),
            ("Huawei", "screen-length 0 temporary"),
            ("Cisco", "show version"),
            ("H3C", "display current-configuration > flash:/x"),
            ("Huawei", "display version?"),
            ("Huawei", "display\tversion"),
            ("Huawei", "display version\x00"),
            ("Huawei", "display version\x03"),
            ("Huawei", "display version\x1a"),
            ("Huawei", "display version\x1b"),
            ("Huawei", "display version\x7f"),
        ]
        for vendor, command in corpus:
            with self.subTest(vendor=vendor, command=command):
                self.assertEqual(command_violation(vendor, command), readonly_violation(vendor, command))


class ClientTests(unittest.TestCase):
    def test_redirects_are_not_followed_and_proxies_ignored(self) -> None:
        hits: list[str] = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                hits.append(self.path)
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:9/elsewhere")
                self.end_headers()

            def log_message(self, *args: Any) -> None:
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            import os

            old = os.environ.get("HTTP_PROXY")
            os.environ["HTTP_PROXY"] = "http://127.0.0.1:9"  # would fail if honoured
            try:
                status, _ = urllib_transport(
                    "GET", f"http://127.0.0.1:{server.server_port}/v1/models", {}, None, 3.0
                )
            finally:
                if old is None:
                    os.environ.pop("HTTP_PROXY", None)
                else:
                    os.environ["HTTP_PROXY"] = old
        finally:
            server.shutdown()
            server.server_close()
        self.assertEqual(status, 302)
        self.assertEqual(hits, ["/v1/models"])

    def test_request_shape(self) -> None:
        env = _Env()
        try:
            fake = FakeTransport()
            host = env.settings.hosts["dev-mac"]
            client = ChatClient(host, "sk-test-token", fake)
            self.assertTrue(client.probe())
            client.chat_json(
                [{"role": "system", "content": "s"}, {"role": "user", "content": json.dumps(_input())}],
                schema_name="t",
                schema=_SCHEMA,
            )
            method, url, headers, body = fake.requests[-1]
            self.assertEqual((method, url), ("POST", "http://192.0.2.200:1234/v1/chat/completions"))
            self.assertEqual(headers["Authorization"], "Bearer sk-test-token")
            assert body is not None
            sent = json.loads(body)
            self.assertEqual(sent["response_format"]["type"], "json_schema")
            self.assertFalse(sent["stream"])
        finally:
            env.close()


class ResultFileTests(unittest.TestCase):
    def test_write_result(self) -> None:
        env = _Env()
        try:
            result = run_use_case(
                env.settings, _use_case(), _input(), inventory=_INVENTORY, transport=FakeTransport(), salt=_SALT
            )
            path = env.dir / "reports" / "2026-12-14" / "assist" / "test_case.json"
            write_result(path, result)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["label"], "AI 解读 · 仅供参考")
            self.assertEqual(saved["status"], "ok")
            self.assertEqual([p.name for p in path.parent.iterdir()], ["test_case.json"])
            self.assertNotIn("sk-test-token", path.read_text(encoding="utf-8"))
        finally:
            env.close()


class DependencyTests(unittest.TestCase):
    def test_assist_imports_only_stdlib_and_aion(self) -> None:
        stdlib = set(sys.stdlib_module_names)
        for path in sorted((_SRC / "aion" / "assist").glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [a.name for a in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    names = [node.module]
                for name in names:
                    top = name.split(".")[0]
                    with self.subTest(file=path.name, module=name):
                        self.assertTrue(top in stdlib or top in ("aion", "__future__"), name)

    # LAN-237: the one module outside ``aion.assist`` that may use it. It belongs to the cockpit's sign-in
    # service (the administrator's run button), not to collection, the report or registration.
    _OUTSIDE_ALLOWED = frozenset({("auth", "assist_run.py")})

    def test_nothing_in_the_nightly_path_imports_assist(self) -> None:
        for path in (_SRC / "aion").rglob("*.py"):
            if "assist" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            with self.subTest(file=str(path.relative_to(_SRC))):
                if tuple(path.parts[-2:]) in self._OUTSIDE_ALLOWED:
                    continue
                self.assertNotIn("aion.assist", text)

    def test_the_allowed_outsider_is_imported_by_the_sign_in_service_only(self) -> None:
        for path in (_SRC / "aion").rglob("*.py"):
            text = path.read_text(encoding="utf-8")
            if "aion.auth.assist_run" in text:
                with self.subTest(file=str(path.relative_to(_SRC))):
                    self.assertIn(path.name, ("service.py", "assist_run.py"))


if __name__ == "__main__":
    unittest.main()
