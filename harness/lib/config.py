"""Project configuration loader and defaults."""
import json
import os
from typing import Any

DEFAULT_AI_TRAILERS = [
    "noreply@anthropic.com",
    "noreply@openai.com",
    "noreply@google.com",
    "noreply@github.com",
]

DEFAULTS: dict[str, Any] = {
    "project_name": "Project",
    "reviewer": "Owner",
    "reviewer_email": "",
    "ai_trailers": list(DEFAULT_AI_TRAILERS),
    "device_name": "thiết bị",
    "branch": "main",
    "always_allowed": [],
    "scope_ignore": [],
    "generic_checks": [],
    "adapters": [],
    "test_sources": {
        "roots": [],
        "ext": [".cs", ".py", ".ts", ".js"],
        "skip": ["bin", "obj", "Generated", "node_modules", ".git", "__pycache__"],
    },
    "max_attempts": 3,
    "test_budget": {"S": 150, "M": 300, "L": 500},
}

UNITY_TRIGGER_KEYS = ("unity", "unity_cli", "unity_code", "gameplay_code", "regression", "live_tests")
STDB_TRIGGER_KEYS = ("spacetime", "server_uri", "server_code", "bots_dll")


def load(harness_dir: str) -> dict[str, Any]:
    path = os.path.join(harness_dir, "config.json")
    with open(path, encoding="utf8") as f:
        return json.load(f)


def get(cfg: dict[str, Any] | None, key: str) -> Any:
    value = (cfg or {}).get(key)
    if value is not None:
        return value
    default = DEFAULTS.get(key)
    return list(default) if isinstance(default, list) else (dict(default) if isinstance(default, dict) else default)


def ai_trailers(cfg: dict[str, Any] | None) -> list[str]:
    """Returns all AI commit trailers that disqualify a human approval."""
    cfg = cfg or {}
    if "ai_trailers" in cfg and cfg["ai_trailers"] is not None:
        raw = cfg["ai_trailers"]
        return [raw] if isinstance(raw, str) else [str(x) for x in raw if x]
    if "ai_trailer" in cfg and cfg["ai_trailer"] is not None:
        single = str(cfg["ai_trailer"]).strip()
        return [single] if single else []
    return list(DEFAULT_AI_TRAILERS)


def test_sources(cfg: dict[str, Any] | None) -> dict[str, Any]:
    merged = dict(DEFAULTS["test_sources"])
    merged.update((cfg or {}).get("test_sources") or {})
    return merged


def adapter_names(cfg: dict[str, Any] | None) -> list[str]:
    """Explicit adapters from config plus auto-detected Unity / SpacetimeDB adapters."""
    cfg = cfg or {}
    names = list(cfg.get("adapters") or [])
    disabled = set(cfg.get("disabled_adapters") or [])

    if "unity" not in names and "unity" not in disabled:
        if any(cfg.get(k) for k in UNITY_TRIGGER_KEYS):
            names.append("unity")
    if "spacetimedb" not in names and "spacetimedb" not in disabled:
        if any(cfg.get(k) for k in STDB_TRIGGER_KEYS):
            names.append("spacetimedb")

    seen: set[str] = set()
    ordered: list[str] = []
    for name in names:
        if name not in seen and name not in disabled:
            seen.add(name)
            ordered.append(name)
    return ordered
