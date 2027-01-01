"""Program checks on a model answer before anything is kept (LAN-190).

1. ``schema_errors``: a small JSON Schema subset (type, properties, required,
   additionalProperties: false, items, enum, maxLength, maxItems, minimum, maximum), stdlib
   only. Use cases write their answer schema inside this subset.
2. ``fact_errors``:
   - every device id the answer names (``device_ids`` fields) is in the inventory;
   - every number written in the answer's text occurs in the input the model was given
     (the model may restate numbers, never compute new ones);
   - every suggested command (``commands`` items ``{"device_id", "command"}``) passes the
     same read-only rule as ``tests/test_readonly_commands.py`` for that device's vendor;
   - no text field carries a configuration-mode or write verb.
Any error drops the answer; the run is recorded as failed.
"""

from __future__ import annotations

import re
from typing import Any

# Same table and rule as tests/test_readonly_commands.py ``readonly_violation`` (kept in
# step by tests/test_lan190_assist.py). Session paging commands are not offered to models.
_READ_VERB: dict[str, str] = {"Huawei": "display", "H3C": "display", "DPtech": "show"}
_FORBIDDEN_CHARS = ("\n", "\r", ";", "|", ">", "<", "&", "?")

_WRITE_WORDS = re.compile(
    r"(?i)(?<![A-Za-z-])(?:system-view|configure\s+terminal|conf\s+t|undo\s+\S|save(?:\s+force)?\s*$"
    r"|reboot|reset\s+saved|startup\s+saved|commit\b|write\s+memory|delete\s+/?\S+\.(?:cfg|zip|cc|bin))"
)
# ASCII word boundaries: in Python ``\w`` also matches CJK, which would hide "共3处" from the check.
_NUMBER = re.compile(r"(?<![\w.])-?\d+(?:\.\d+)?(?![\w.])", re.ASCII)
# Numbers attached to letters inside device identifiers (e.g. GigabitEthernet4/1/2, Vlanif522, 40GE1/0/1).
# Does not match IPv4 octets because of the adjacent dot.
_EMBEDDED_NUMBER = re.compile(r"(?<=[A-Za-z])\d+(?![\d.])|(?<![\d.])\d+(?=[A-Za-z])", re.ASCII)


def command_violation(vendor: str, command: str) -> str | None:
    """Why ``command`` is not a read-only command for ``vendor``; None when it is."""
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


# ---------------------------------------------------------------- schema subset

_TYPES: dict[str, tuple[type, ...]] = {
    "object": (dict,),
    "array": (list,),
    "string": (str,),
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "null": (type(None),),
}


def schema_errors(value: Any, schema: dict[str, Any], path: str = "$") -> list[str]:
    errors: list[str] = []
    expected = schema.get("type")
    if expected is not None:
        names = expected if isinstance(expected, list) else [expected]
        ok = False
        for name in names:
            kinds = _TYPES.get(str(name), ())
            if isinstance(value, bool) and name in ("integer", "number"):
                continue
            if kinds and isinstance(value, kinds):
                ok = True
        if not ok:
            return [f"{path}: expected {expected}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: not one of the allowed values")
    if isinstance(value, str) and "maxLength" in schema and len(value) > int(schema["maxLength"]):
        errors.append(f"{path}: longer than {schema['maxLength']}")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above maximum")
    if isinstance(value, dict):
        props: dict[str, Any] = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}.{key}: missing")
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append(f"{path}.{key}: not allowed")
        for key, sub in props.items():
            if key in value:
                errors.extend(schema_errors(value[key], sub, f"{path}.{key}"))
    if isinstance(value, list):
        if "maxItems" in schema and len(value) > int(schema["maxItems"]):
            errors.append(f"{path}: more than {schema['maxItems']} items")
        items = schema.get("items")
        if isinstance(items, dict):
            for i, item in enumerate(value):
                errors.extend(schema_errors(item, items, f"{path}[{i}]"))
    return errors


# ------------------------------------------------------------------ fact checks


def _walk(obj: Any, path: str = "$"):  # type: ignore[no-untyped-def]
    """Yield (path, key, value) for every leaf and container."""
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield path, str(key), value
            yield from _walk(value, f"{path}.{key}")
    elif isinstance(obj, list):
        for i, value in enumerate(obj):
            yield from _walk(value, f"{path}[{i}]")


def _strings(obj: Any) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v)]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v)]
    return []


def numbers_in(obj: Any) -> set[str]:
    """Every number written in ``obj`` (strings and numeric leaves), normalized."""
    found: set[str] = set()

    def norm(token: str) -> str:
        try:
            value = float(token)
        except ValueError:
            return token
        return str(int(value)) if value.is_integer() else repr(value)

    def visit(value: Any) -> None:
        if isinstance(value, bool) or value is None:
            return
        if isinstance(value, (int, float)):
            found.add(norm(str(value)))
        elif isinstance(value, str):
            for m in _NUMBER.finditer(value):
                found.add(norm(m.group(0)))
        elif isinstance(value, list):
            for v in value:
                visit(v)
        elif isinstance(value, dict):
            for k, v in value.items():
                visit(str(k))
                visit(v)

    visit(obj)
    return found


def identifier_numbers(obj: Any) -> set[str]:
    """Numbers embedded in identifier tokens of ``obj`` (e.g. ``GigabitEthernet4/1/2`` -> ``4``)."""
    found: set[str] = set()
    for text in _strings(obj):
        for m in _EMBEDDED_NUMBER.finditer(text):
            try:
                value = float(m.group(0))
            except ValueError:
                continue
            found.add(str(int(value)) if value.is_integer() else repr(value))
    return found


def fact_errors(
    answer: dict[str, Any],
    *,
    model_input: Any,
    inventory: list[dict[str, Any]],
) -> list[str]:
    errors: list[str] = []
    vendors = {
        str(row["id"]): str(row.get("vendor") or "")
        for row in inventory
        if isinstance(row, dict) and isinstance(row.get("id"), str)
    }
    allowed_numbers = numbers_in(model_input) | identifier_numbers(model_input)

    for path, key, value in _walk(answer):
        if key in ("device_id", "device_ids"):
            ids = value if isinstance(value, list) else [value]
            for device_id in ids:
                if not isinstance(device_id, str) or device_id not in vendors:
                    errors.append(f"{path}.{key}: device not in inventory")
        if key == "commands" and isinstance(value, list):
            for i, item in enumerate(value):
                if not isinstance(item, dict):
                    errors.append(f"{path}.commands[{i}]: not an object")
                    continue
                device_id = item.get("device_id")
                command = item.get("command")
                if not isinstance(device_id, str) or device_id not in vendors:
                    errors.append(f"{path}.commands[{i}]: device not in inventory")
                    continue
                if not isinstance(command, str):
                    errors.append(f"{path}.commands[{i}]: command is not text")
                    continue
                why = command_violation(vendors[device_id], command)
                if why:
                    errors.append(f"{path}.commands[{i}]: not read-only ({why})")

    for text in _strings(answer):
        if _WRITE_WORDS.search(text):
            errors.append("answer text carries a configuration-mode or write command")
            break
    extra = numbers_in(_strings(answer)) - allowed_numbers
    if extra:
        errors.append(f"answer has numbers not in the input: {sorted(extra)[:5]}")
    return errors
