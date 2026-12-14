"""Configuration baseline check on stored backups (LAN-194). Deterministic, read only.

Rules live in ``config/baseline-rules.yaml`` (tracked; first batch chosen by the owner).
This module checks one backup's text against them: no device access, no model, no
file I/O except loading the rules file. Hits are for display in the cockpit only; the
risk engine, health rate and report never read them.

Lines are taken from ``backup_continuity.normalized_lines`` (banners and clock lines
dropped, ciphers masked) and every line shown passes ``redact_snippet``: a line that
may carry a credential (e.g. a plain password hit) is shown as the placeholder, never
as text. Line numbers are those of the stored file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from aion.analysis.backup_continuity import normalized_lines, redact_snippet
from aion.config import PROJECT_ROOT, ConfigError

RULES_REL = Path("config") / "baseline-rules.yaml"
KINDS = frozenset({"present", "absent", "section_present", "section_lacks"})
MAX_LINES_PER_HIT = 3
_LINE_CHARS = 200


@dataclass(frozen=True)
class Check:
    kind: str
    patterns: tuple[re.Pattern[str], ...]
    section: re.Pattern[str] | None = None
    global_ok: tuple[re.Pattern[str], ...] = ()


@dataclass(frozen=True)
class Rule:
    id: str
    title: str
    category: str
    why: str
    checks: dict[str, Check]  # vendor -> check


@dataclass
class Hit:
    rule_id: str
    line_nos: list[int] = field(default_factory=list)
    lines: list[str] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {"rule_id": self.rule_id, "line_nos": self.line_nos, "lines": self.lines}


def _compile(value: Any, where: str) -> tuple[re.Pattern[str], ...]:
    if not isinstance(value, list) or not value or not all(isinstance(v, str) and v for v in value):
        raise ConfigError(f"{where} must be a non-empty list of regex strings")
    try:
        return tuple(re.compile(v, re.IGNORECASE) for v in value)
    except re.error as exc:
        raise ConfigError(f"{where}: bad regex: {exc}") from exc


def _check(raw: Any, where: str) -> Check:
    if not isinstance(raw, dict) or len(raw) != 1:
        raise ConfigError(f"{where} must hold exactly one of {sorted(KINDS)}")
    kind, body = next(iter(raw.items()))
    if kind not in KINDS:
        raise ConfigError(f"{where}: unknown check {kind!r}")
    if kind in ("present", "absent"):
        return Check(kind, _compile(body, f"{where}.{kind}"))
    if not isinstance(body, dict) or set(body) - {"section", "patterns", "global_ok"}:
        raise ConfigError(f"{where}.{kind} takes section, patterns and (section_lacks) global_ok")
    if kind == "section_present" and "global_ok" in body:
        raise ConfigError(f"{where}.section_present takes no global_ok")
    section = _compile([body.get("section")], f"{where}.{kind}.section")[0]
    global_ok = _compile(body["global_ok"], f"{where}.{kind}.global_ok") if "global_ok" in body else ()
    return Check(kind, _compile(body.get("patterns"), f"{where}.{kind}.patterns"), section, global_ok)


def parse_rules(raw: Any) -> list[Rule]:
    if not isinstance(raw, dict) or raw.get("version") != 1 or not isinstance(raw.get("rules"), list):
        raise ConfigError("baseline rules: need version: 1 and a rules list")
    rules: list[Rule] = []
    seen: set[str] = set()
    for i, item in enumerate(raw["rules"]):
        where = f"baseline rules[{i}]"
        if not isinstance(item, dict) or set(item) != {"id", "title", "category", "why", "vendors"}:
            raise ConfigError(f"{where} needs exactly id, title, category, why, vendors")
        rid = item["id"]
        if not isinstance(rid, str) or not re.fullmatch(r"[a-z][a-z0-9_]{1,40}", rid) or rid in seen:
            raise ConfigError(f"{where}: id must be unique snake_case")
        seen.add(rid)
        for key in ("title", "category", "why"):
            if not isinstance(item[key], str) or not item[key].strip():
                raise ConfigError(f"{where}.{key} must be text")
        vendors = item["vendors"]
        if not isinstance(vendors, dict) or not vendors:
            raise ConfigError(f"{where}.vendors must map vendor names to one check")
        checks = {str(v): _check(c, f"{where}.vendors.{v}") for v, c in vendors.items()}
        rules.append(Rule(rid, item["title"].strip(), item["category"].strip(), item["why"].strip(), checks))
    return rules


def load_rules(program_root: Path = PROJECT_ROOT) -> list[Rule]:
    path = Path(program_root) / RULES_REL
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"baseline rules unreadable: {path}: {exc}") from exc
    return parse_rules(raw)


@dataclass
class _Line:
    no: int
    text: str  # indentation removed, ciphers masked
    top: bool  # starts at column 0
    shown: str  # redacted for display


def _lines(config_text: str) -> list[_Line]:
    out: list[_Line] = []
    for _canonical, masked, no in normalized_lines(config_text):
        text = masked.strip()
        if not text:
            continue
        if text == "#":  # VRP / Comware block separator: closes the open section
            out.append(_Line(no, text, True, text))
            continue
        shown = redact_snippet(text)
        out.append(_Line(no, text, not masked[:1].isspace(), shown[:_LINE_CHARS]))
    return out


def _sections(lines: list[_Line], header: re.Pattern[str]) -> list[tuple[_Line, list[_Line]]]:
    out: list[tuple[_Line, list[_Line]]] = []
    current: tuple[_Line, list[_Line]] | None = None
    for line in lines:
        if line.top:
            current = (line, []) if header.search(line.text) else None
            if current is not None:
                out.append(current)
        elif current is not None:
            current[1].append(line)
    return out


def _any(patterns: tuple[re.Pattern[str], ...], text: str) -> bool:
    return any(p.search(text) for p in patterns)


def _add(hit: Hit, line: _Line) -> None:
    if len(hit.line_nos) < MAX_LINES_PER_HIT:
        hit.line_nos.append(line.no)
        hit.lines.append(line.shown)


def check_config(config_text: str, vendor: str, rules: list[Rule]) -> list[Hit]:
    """Hits of ``rules`` for one backup of a ``vendor`` device, in rule order."""
    lines = _lines(config_text)
    hits: list[Hit] = []
    for rule in rules:
        check = rule.checks.get(vendor)
        if check is None:
            continue
        hit = Hit(rule.id)
        if check.kind == "present":
            for line in lines:
                if _any(check.patterns, line.text):
                    _add(hit, line)
            found = bool(hit.line_nos)
        elif check.kind == "absent":
            found = not any(_any(check.patterns, line.text) for line in lines)
        else:
            assert check.section is not None
            found = False
            sections = _sections(lines, check.section)
            if check.kind == "section_present":
                for _head, body in sections:
                    for line in body:
                        if _any(check.patterns, line.text):
                            _add(hit, line)
                            found = True
            else:
                # Global commands are indented one space under "#" in VRP / Comware output.
                ok_globally = any(_any(check.global_ok, line.text) for line in lines)
                if not ok_globally:
                    for head, body in sections:
                        if not any(_any(check.patterns, line.text) for line in body):
                            _add(hit, head)
                            found = True
        if found:
            hits.append(hit)
    return hits


def covered_vendors(rules: list[Rule]) -> set[str]:
    return {v for rule in rules for v in rule.checks}
