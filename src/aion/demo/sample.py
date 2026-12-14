"""Sample data root built from the repository's test fixtures (LAN-178).

A fresh clone has no collected data, so the cockpit starts empty. This module builds a small
data root that the cockpit, the daily report and the registration workbook can show without
any network device:

1. writes a sample inventory (``docs/device-inventory.json`` inside the new root) whose
   hostnames and management addresses are placeholders (RFC 5737 ``192.0.2.0/24``);
2. runs the real ``collect_batch`` for basic and standard, with the SSH client replaced by
   :class:`FixtureReplayClient`, which answers each command with the captured device output in
   ``tests/fixtures/``. Parsing, ``raw/`` ``data/`` ``backups/`` and meta files are therefore
   written by the production code paths;
3. renders each day's daily report and registration workbook, rebuilds the cockpit index;
4. writes ``DEMO_MANIFEST.json`` with ``"dataset": "sample"``, so the cockpit labels the root
   as sample data and, like any demo root, never falls back to the program root's inventory
   and never serves configuration downloads.

What the replay does not invent:

- No device configuration is shipped with the fixtures, so the configuration command returns
  one placeholder line that says so. Config backups exist, but contain no configuration.
- A command without a fixture fails with :class:`SSHError` ("no fixture"), exactly like a
  failed command in the field. The report then shows it as not evaluated.
- Every day replays the same fixtures, so trends are flat and no configuration changes.

Only devices whose required basic commands have fixtures are included: three Huawei and two
DPtech models. H3C has standard fixtures only, so it is not part of the sample.

Nothing here opens a network connection, reads ``config/``, SSH keys or the real inventory, or
calls a model.

Usage::

    python scripts/build_sample_dataset.py --out ./sample-data [--days 7]
    AION_DATA_ROOT=./sample-data python scripts/serve_cockpit_api.py

Serve with ``AION_DATA_ROOT``, not ``serve_cockpit_api.py --root``: ``--root`` also makes the
data root the program root, so ``frontend/dist`` is not found (see ``docs/ops-cloud-demo.md``).
A relative ``AION_DATA_ROOT`` is resolved against the program root.

Exit codes: 0 written / 2 bad arguments (non-empty ``--out``, bad ``--days``) / 1 a build step failed.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import shutil
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest import mock

from aion import collect as collect_mod
from aion.config import PROJECT_ROOT
from aion.demo.configs import fictional_config
from aion.paths import DEMO_MANIFEST, command_to_filename, data_device_dir
from aion.ssh.client import SSHError

FIXTURES_DIR = PROJECT_ROOT / "tests" / "fixtures"
MAX_DAYS = 31
DEFAULT_DAYS = 7

# Returned for the configuration command: the fixtures carry no device configuration.
CONFIG_PLACEHOLDER = (
    "# Yexun sample dataset: placeholder, not a device configuration.\n"
    "# The test fixtures do not include any configuration, so none is shown here.\n"
)
_CONFIG_COMMANDS = frozenset({"current_configuration"})


@dataclass(frozen=True)
class SampleDevice:
    device_id: str
    hostname: str
    management_ip: str
    vendor: str
    device_type: str
    model: str
    role: str
    fixture: str  # basic fixture directory under tests/fixtures; standard is "<fixture>_standard"

    def inventory_row(self) -> dict[str, Any]:
        return {
            "id": self.device_id,
            "hostname": self.hostname,
            "management_ip": self.management_ip,
            "vendor": self.vendor,
            "device_type": self.device_type,
            "model": self.model,
            "role": self.role,
            "site": "Sample site",
            "enabled": True,
            # Required by the inventory loader; the replay never authenticates.
            "username": "sample",
            "ssh_port": 22,
            "ssh_key": "sample-replay-no-key",
        }


SAMPLE_DEVICES: tuple[SampleDevice, ...] = (
    SampleDevice("dev-01", "sample-core-01", "192.0.2.11", "Huawei", "switch", "S12700E", "core", "huawei_s12700e"),
    SampleDevice("dev-02", "sample-fw-01", "192.0.2.12", "Huawei", "firewall", "USG9560", "firewall", "huawei_usg9560"),
    SampleDevice("dev-03", "sample-wlc-01", "192.0.2.13", "Huawei", "wlc", "AC6005", "wlan", "huawei_ac6005"),
    SampleDevice("dev-04", "sample-agg-01", "192.0.2.14", "DPtech", "switch", "LSW6600", "aggregation", "dptech_lsw6600"),
    SampleDevice("dev-05", "sample-adc-01", "192.0.2.15", "DPtech", "loadbalancer", "ADX3000", "adc", "dptech_adx3000"),
)


class SampleError(Exception):
    """A build step failed or the arguments are not usable."""


@dataclass
class _ReplayContext:
    day: date
    root: Path
    fixtures: Path
    devices: dict[str, SampleDevice]  # by management IP
    config_version: int | None = None  # LAN-195: fictional config revision, None = placeholder


class FixtureReplayClient:
    """Stands in for :class:`aion.ssh.client.SSHClient`; answers from ``tests/fixtures``.

    Lookup order for a command: the basic fixture named like the raw file
    (``command_to_filename``), then the standard fixture ``<command name>.txt``. The
    configuration command returns :data:`CONFIG_PLACEHOLDER`. Anything else raises
    :class:`SSHError`, which the collector records as a failed command.
    """

    context: _ReplayContext | None = None

    def __init__(self, **kwargs: Any) -> None:
        ctx = FixtureReplayClient.context
        if ctx is None:
            raise SSHError("sample replay: no replay context")
        device = ctx.devices.get(str(kwargs.get("host")))
        if device is None:
            raise SSHError(f"sample replay: unknown sample host {kwargs.get('host')!r}")
        self._ctx = ctx
        self._device = device
        self._basic_dir = ctx.fixtures / device.fixture
        self._standard_dir = ctx.fixtures / f"{device.fixture}_standard"
        self._names = _command_names(device, ctx.day, ctx.root)

    def __enter__(self) -> FixtureReplayClient:
        return self

    def __exit__(self, *_exc: object) -> None:
        return None

    def run(self, command: str, timeout: float | None = None) -> str:
        del timeout  # replay is instant
        basic = self._basic_dir / command_to_filename(command)
        if basic.is_file():
            return basic.read_text(encoding="utf-8")
        name = self._names.get(command)
        if name in _CONFIG_COMMANDS:
            if self._ctx.config_version is None:
                return CONFIG_PLACEHOLDER
            return fictional_config(self._device.inventory_row(), self._ctx.config_version)
        if name:
            standard = self._standard_dir / f"{name}.txt"
            if standard.is_file():
                return standard.read_text(encoding="utf-8")
        raise SSHError(f"sample replay: no fixture for {command!r}")


def _identity_software(device_id: str, day: date, root: Path) -> str | None:
    path = data_device_dir(device_id, day, root) / "identity.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    software = payload.get("software_version") if isinstance(payload, dict) else None
    if not isinstance(software, str):
        return None
    return software.strip() or None


def _command_names(device: SampleDevice, day: date, root: Path) -> dict[str, str]:
    """Command text -> command name, for every table the collector may pick for this device."""
    names: dict[str, str] = {}
    softwares = {None, _identity_software(device.device_id, day, root)}
    for spec in collect_mod._PROFILE_SPECS.values():  # pyright: ignore[reportPrivateUsage]
        for software in softwares:
            try:
                commands = spec.get_commands(
                    device.vendor, device_type=device.device_type, model=device.model, software=software
                )
            except ValueError:
                continue  # profile not implemented for this vendor / type
            for item in commands:
                names.setdefault(item.command, item.name)
    return names


@dataclass
class SampleReport:
    out: Path
    days: list[str]
    device_count: int
    failed_devices: list[str]


def _day_list(count: int, today: date) -> list[date]:
    return [today - timedelta(days=offset) for offset in range(count - 1, -1, -1)]


def _quiet(func: Any, argv: list[str]) -> tuple[int, str]:
    """Run a sibling CLI ``main`` and keep its chatter for error messages only."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        code = int(func(argv))
    return code, buf.getvalue()


def build_sample_dataset(
    out: Path,
    *,
    days: int = DEFAULT_DAYS,
    today: date | None = None,
    fixtures: Path = FIXTURES_DIR,
    now: datetime | None = None,
    fictional_configs: bool = False,
) -> SampleReport:
    """Write a sample data root to ``out`` (new or empty). Removes partial output on failure."""
    from aion.cockpit.cli import main as index_main
    from aion.registration.cli import main as registration_main
    from aion.report.cli import main as report_main

    if not 1 <= days <= MAX_DAYS:
        raise SampleError(f"--days must be between 1 and {MAX_DAYS}")
    out = out.expanduser().resolve()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise SampleError(f"--out must be a new or empty directory: {out}")
    if not fixtures.is_dir():
        raise SampleError(f"fixtures not found: {fixtures} (run from a full clone)")

    chosen = _day_list(days, today or date.today())
    inventory = out / "docs" / "device-inventory.json"
    created = not out.exists()
    out.mkdir(parents=True, exist_ok=True)
    try:
        inventory.parent.mkdir(parents=True)
        inventory.write_text(
            json.dumps([d.inventory_row() for d in SAMPLE_DEVICES], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        failed: set[str] = set()
        by_ip = {d.management_ip: d for d in SAMPLE_DEVICES}
        no_key = Path("sample-replay-no-key")
        with (
            mock.patch.object(collect_mod, "SSHClient", FixtureReplayClient),
            mock.patch.object(collect_mod, "resolve_device_ssh_key", return_value=no_key),
        ):
            for index, day in enumerate(chosen):
                # LAN-195: with fictional configs every device gets a new revision every
                # other day, so the root has config change days for evaluation.
                version = index // 2 if fictional_configs else None
                FixtureReplayClient.context = _ReplayContext(
                    day=day, root=out, fixtures=fixtures, devices=by_ip, config_version=version
                )
                for profile in ("basic", "standard"):
                    result = collect_mod.collect_batch(
                        profile=profile,
                        inventory_path=inventory,
                        settings={"ssh": {}},
                        day=day,
                        project_root=out,
                    )
                    failed.update(o.device_id for o in result.outcomes if o.status != "ok" and profile == "basic")
        FixtureReplayClient.context = None

        for day in chosen:
            stamp = day.isoformat()
            for label, func, argv in (
                ("daily report", report_main, ["--date", stamp, "--root", str(out), "--no-markdown"]),
                (
                    "registration workbook",
                    registration_main,
                    ["--date", stamp, "--root", str(out), "--inventory", str(inventory)],
                ),
            ):
                code, log = _quiet(func, argv)
                if code != 0:
                    raise SampleError(f"{label} for {stamp} failed (exit {code}):\n{log.strip()}")
        code, log = _quiet(index_main, ["--all-days", "--root", str(out)])
        if code != 0:
            raise SampleError(f"cockpit index rebuild failed (exit {code}):\n{log.strip()}")

        stamp_now = (now or datetime.now()).astimezone().isoformat(timespec="seconds")
        (out / DEMO_MANIFEST).write_text(
            json.dumps(
                {
                    "dataset": "sample",
                    "sanitized": False,
                    "synthetic": True,
                    "generated_at": stamp_now,
                    "first_day": chosen[0].isoformat(),
                    "last_day": chosen[-1].isoformat(),
                    "day_count": len(chosen),
                    "device_count": len(SAMPLE_DEVICES),
                    "source": "tests/fixtures",
                    "note": "Sample data: captured device output from the repository's test fixtures, "
                    "replayed through the real collector for each day. Hostnames and addresses are "
                    "placeholders; "
                    + (
                        "configuration backups are fictional (aion.demo.configs), changing every other day. "
                        if fictional_configs
                        else "configuration backups are placeholders. "
                    )
                    + "Not field data. "
                    "No collection runs in this deployment.",
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    except BaseException:
        FixtureReplayClient.context = None
        if created:
            shutil.rmtree(out, ignore_errors=True)
        else:
            for child in out.iterdir():
                if child.is_dir():
                    shutil.rmtree(child, ignore_errors=True)
                else:
                    child.unlink(missing_ok=True)
        raise
    return SampleReport(
        out=out,
        days=[d.isoformat() for d in chosen],
        device_count=len(SAMPLE_DEVICES),
        failed_devices=sorted(failed),
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="build_sample_dataset.py",
        description=(
            "Build a sample cockpit data root from tests/fixtures: no network device, no SSH, "
            "no model. Hostnames and addresses are placeholders; configuration backups are "
            "placeholders."
        ),
        epilog=(
            "Then serve it with AION_DATA_ROOT=<out> python scripts/serve_cockpit_api.py "
            "(not --root, which also moves the program root) and open http://127.0.0.1:8766/. "
            "Exit codes: 0 = written; 2 = invalid arguments; 1 = a build step failed."
        ),
    )
    parser.add_argument("--out", type=Path, required=True, help="New or empty directory for the sample data root")
    parser.add_argument(
        "--fictional-configs",
        action="store_true",
        help="Write invented configurations (aion.demo.configs) that change every other day, "
        "for evaluating the config-level model use cases (LAN-195); default: placeholders",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_DAYS,
        help=f"Number of days ending today to replay (1-{MAX_DAYS}, default {DEFAULT_DAYS})",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return 0 if exc.code == 0 else 2
    if not 1 <= args.days <= MAX_DAYS:
        print(f"[error] --days must be between 1 and {MAX_DAYS}", file=sys.stderr)
        return 2
    out = Path(args.out).expanduser()
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        print(f"[error] --out must be a new or empty directory: {out}", file=sys.stderr)
        return 2
    try:
        report = build_sample_dataset(out, days=args.days, fictional_configs=args.fictional_configs)
    except SampleError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return 1
    span = f"{report.days[0]} → {report.days[-1]}"
    print(f"[ok] sample root {report.out} · {len(report.days)} day(s) {span} · {report.device_count} device(s)")
    if report.failed_devices:
        print(f"[warn] basic failed for: {', '.join(report.failed_devices)}", file=sys.stderr)
    print(f"[ok] next (macOS / Linux): AION_DATA_ROOT={report.out} python scripts/serve_cockpit_api.py")
    print(f'[ok] next (PowerShell):    $env:AION_DATA_ROOT="{report.out}"; python scripts/serve_cockpit_api.py')
    print("[ok] then open http://127.0.0.1:8766/")
    return 0
