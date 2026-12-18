"""``assist`` section of ``config/settings.yaml``: model hosts and data levels (LAN-190).

Default deny. Shape::

    assist:
      enabled: false            # nothing is sent while false
      current: dev-mac          # which host use cases go to
      hosts:
        dev-mac:
          base_url: "http://<host>:<port>/v1"   # OpenAI-compatible; never in the repo
          model: "ornith-1.5-35b-a3b-uncensored-mlx"
          token_file: "<path to a file holding only the API token>"
          levels: [summary, log]                 # data levels this host may receive
          real_names: false                      # false = pseudonymize before sending
          personal: true                         # personal device: never the config level
          cloud: false                           # cloud host: summary only, pseudonymized
          timeout_s: 120
          response_format: json_schema           # or "prompt" (LAN-192): schema in the prompt
          display_name: "本地模型"                # LAN-201: what the cockpit shows; never the file name

``response_format: prompt`` is for thinking models whose server cannot constrain the
answer to a schema and still let the model think first (LM Studio MLX with the
ornith / Qwen3.5 family returns the constrained answer in ``reasoning_content`` and
skips the thinking). The schema then goes into the system prompt and the answer is
parsed from ``content``; the program-side schema and fact checks are the same.

Rules enforced here (``ConfigError`` on violation): ``personal`` hosts never list
``config``; ``cloud`` hosts list only ``summary`` and keep ``real_names: false``;
``base_url`` is ``http(s)://host[:port][/v1]`` with no credentials, query or fragment;
``enabled: true`` needs ``current`` to name a host. The token is read from its own file
at call time, never from settings.

``assist.qa`` (cockpit Q&A, LAN-207) is optional::

      qa:
        enabled: false          # also needs assist.enabled
        require_passcode: true  # opening it up is the owner's decision
        embedding_url: "http://127.0.0.1:8768/v1"   # loopback llama-server; omit = character similarity
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from aion.assist.loopback import is_loopback_url
from aion.config import ConfigError


class DataLevel(str, Enum):
    SUMMARY = "summary"  # computed risks, trends, counts from analysis.json
    LOG = "log"  # log lines, secrets masked
    CONFIG = "config"  # masked config diff fragments, baseline hits


_HOST_KEYS = frozenset(
    {
        "base_url", "model", "token_file", "levels", "real_names", "personal", "cloud", "timeout_s",
        "response_format", "eval_only", "display_name",
    }
)
RESPONSE_FORMATS = frozenset({"json_schema", "prompt"})
# LAN-201: the cockpit shows this instead of the model file name (same values as
# aion.cockpit.assist_view, which does not import this package; a test keeps them equal).
DEFAULT_DISPLAY_NAME = "本地模型"
DISPLAY_NAME_MAX = 24
_TOP_KEYS = frozenset({"enabled", "current", "hosts", "qa"})
_QA_KEYS = frozenset({"enabled", "require_passcode", "embedding_url"})


@dataclass(frozen=True)
class ModelHost:
    name: str
    base_url: str  # normalized, ends without "/"; requests go to <base_url>/chat/completions
    model: str
    token_file: Path
    levels: frozenset[DataLevel]
    real_names: bool
    personal: bool
    cloud: bool
    timeout_s: float
    response_format: str = "json_schema"  # "json_schema" | "prompt"
    # LAN-195: an evaluation-only host. Only ``eval_assist.py`` on a sample / demo root
    # may use it (``run_use_case(..., evaluation=True)``); the queue never does. This is
    # how a personal device evaluates config-level use cases on fictional configs.
    eval_only: bool = False
    display_name: str = DEFAULT_DISPLAY_NAME

    def accepts(self, level: DataLevel) -> bool:
        return level in self.levels

    def read_token(self) -> str:
        """Token from ``token_file`` (whole file, stripped). Raises ``ConfigError``."""
        try:
            token = self.token_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            raise ConfigError(f"assist host {self.name}: cannot read token file ({exc.__class__.__name__})") from exc
        if not token or any(ch.isspace() for ch in token):
            raise ConfigError(f"assist host {self.name}: token file must hold one token")
        return token


@dataclass(frozen=True)
class QaSettings:
    """Cockpit Q&A (LAN-207, LAN-208). Off, and behind its own passcode, unless settings say otherwise."""

    enabled: bool = False
    require_passcode: bool = True
    embedding_url: str | None = None


@dataclass(frozen=True)
class AssistSettings:
    enabled: bool
    current: str
    hosts: dict[str, ModelHost]
    qa: QaSettings = QaSettings()

    def current_host(self) -> ModelHost | None:
        return self.hosts.get(self.current)


def _bool(raw: Any, name: str, default: bool) -> bool:
    if raw is None:
        return default
    if not isinstance(raw, bool):
        raise ConfigError(f"settings {name} must be true or false, got {raw!r}")
    return raw


def _base_url(raw: Any, name: str) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise ConfigError(f"settings {name} must be a non-empty string")
    parts = urlsplit(raw.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ConfigError(f"settings {name} must be http(s)://host[:port][/v1]")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ConfigError(f"settings {name} must not carry credentials, a query or a fragment")
    path = parts.path.rstrip("/")
    if path not in ("", "/v1"):
        raise ConfigError(f"settings {name} path must be empty or /v1")
    try:
        port = parts.port
    except ValueError as exc:
        raise ConfigError(f"settings {name} has an invalid port") from exc
    netloc = parts.hostname if port is None else f"{parts.hostname}:{port}"
    if ":" in parts.hostname:  # IPv6 literal
        netloc = f"[{parts.hostname}]" if port is None else f"[{parts.hostname}]:{port}"
    return f"{parts.scheme}://{netloc}/v1"


def _host(name: str, raw: Any, program_root: Path) -> ModelHost:
    prefix = f"assist.hosts.{name}"
    if not isinstance(raw, dict):
        raise ConfigError(f"settings {prefix} must be a mapping")
    unknown = set(map(str, raw)) - _HOST_KEYS
    if unknown:
        raise ConfigError(f"settings {prefix} has unknown keys: {sorted(unknown)}")
    model = raw.get("model")
    if not isinstance(model, str) or not model.strip():
        raise ConfigError(f"settings {prefix}.model must be a non-empty string")
    token_raw = raw.get("token_file")
    if not isinstance(token_raw, str) or not token_raw.strip():
        raise ConfigError(f"settings {prefix}.token_file must be a non-empty path")
    token_file = Path(token_raw.strip()).expanduser()
    if not token_file.is_absolute():
        token_file = program_root / token_file
    levels_raw = raw.get("levels")
    if not isinstance(levels_raw, list) or not levels_raw:
        raise ConfigError(f"settings {prefix}.levels must be a non-empty list")
    levels: set[DataLevel] = set()
    for item in levels_raw:
        try:
            levels.add(DataLevel(item))
        except ValueError as exc:
            raise ConfigError(f"settings {prefix}.levels: unknown level {item!r}") from exc
    real_names = _bool(raw.get("real_names"), f"{prefix}.real_names", False)
    personal = _bool(raw.get("personal"), f"{prefix}.personal", False)
    cloud = _bool(raw.get("cloud"), f"{prefix}.cloud", False)
    eval_only = _bool(raw.get("eval_only"), f"{prefix}.eval_only", False)
    if personal and DataLevel.CONFIG in levels and not eval_only:
        raise ConfigError(
            f"settings {prefix}: a personal device never receives the config level "
            "(only an eval_only host may, and only on sample / demo roots)"
        )
    if eval_only and cloud:
        raise ConfigError(f"settings {prefix}: a cloud host cannot be eval_only")
    if cloud and (levels != {DataLevel.SUMMARY} or real_names):
        raise ConfigError(f"settings {prefix}: a cloud host takes only the summary level, pseudonymized")
    timeout = raw.get("timeout_s", 120)
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 1 <= timeout <= 1800:
        raise ConfigError(f"settings {prefix}.timeout_s must be a number between 1 and 1800")
    response_format = raw.get("response_format", "json_schema")
    if response_format not in RESPONSE_FORMATS:
        raise ConfigError(f"settings {prefix}.response_format must be one of {sorted(RESPONSE_FORMATS)}")
    display_raw = raw.get("display_name", DEFAULT_DISPLAY_NAME)
    if (
        not isinstance(display_raw, str)
        or not display_raw.strip()
        or len(display_raw.strip()) > DISPLAY_NAME_MAX
        or any(not ch.isprintable() for ch in display_raw)
    ):
        raise ConfigError(f"settings {prefix}.display_name must be 1-{DISPLAY_NAME_MAX} printable characters")
    return ModelHost(
        name=name,
        base_url=_base_url(raw.get("base_url"), f"{prefix}.base_url"),
        model=model.strip(),
        token_file=token_file,
        levels=frozenset(levels),
        real_names=real_names,
        personal=personal,
        cloud=cloud,
        timeout_s=float(timeout),
        response_format=str(response_format),
        eval_only=eval_only,
        display_name=display_raw.strip(),
    )


def _qa(raw: Any) -> QaSettings:
    if raw is None:
        return QaSettings()
    if not isinstance(raw, dict):
        raise ConfigError("settings assist.qa must be a mapping")
    unknown = set(map(str, raw)) - _QA_KEYS
    if unknown:
        raise ConfigError(f"settings assist.qa has unknown keys: {sorted(unknown)}")
    flags = {"enabled": False, "require_passcode": True}
    for key in flags:
        value = raw.get(key, flags[key])
        if not isinstance(value, bool):
            raise ConfigError(f"settings assist.qa.{key} must be true or false")
        flags[key] = value
    url = raw.get("embedding_url")
    if url is None:
        return QaSettings(flags["enabled"], flags["require_passcode"])
    normalized = _base_url(url, "assist.qa.embedding_url")
    if not is_loopback_url(normalized):
        raise ConfigError("settings assist.qa.embedding_url must be http on a loopback address")
    return QaSettings(flags["enabled"], flags["require_passcode"], normalized)


def parse_assist(raw: Any, *, program_root: Path) -> AssistSettings:
    """Parse ``settings["assist"]``. Missing or empty = disabled with no hosts."""
    if raw is None:
        return AssistSettings(enabled=False, current="", hosts={})
    if not isinstance(raw, dict):
        raise ConfigError("settings assist must be a mapping")
    unknown = set(map(str, raw)) - _TOP_KEYS
    if unknown:
        raise ConfigError(f"settings assist has unknown keys: {sorted(unknown)}")
    enabled = _bool(raw.get("enabled"), "assist.enabled", False)
    hosts_raw = raw.get("hosts") or {}
    if not isinstance(hosts_raw, dict):
        raise ConfigError("settings assist.hosts must be a mapping")
    hosts = {str(name): _host(str(name), value, program_root) for name, value in hosts_raw.items()}
    current = raw.get("current") or ""
    if not isinstance(current, str):
        raise ConfigError("settings assist.current must be a host name")
    if current and current not in hosts:
        raise ConfigError(f"settings assist.current names an unknown host: {current!r}")
    if enabled and not current:
        raise ConfigError("settings assist.enabled is true but assist.current is empty")
    return AssistSettings(enabled=enabled, current=current, hosts=hosts, qa=_qa(raw.get("qa")))
