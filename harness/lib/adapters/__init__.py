"""Minimal Adapter contract and loader.

Each adapter module under harness/lib/adapters/<name>.py exposes ADAPTER: Adapter.
Adding a new stack (Unity, SpacetimeDB, Playwright, Mobile...) requires zero core edits.
"""
import importlib
from dataclasses import dataclass, field
from typing import Any, Callable

import config


@dataclass
class Adapter:
    name: str
    checks: dict[str, Callable] = field(default_factory=dict)
    labels: dict[str, Callable] = field(default_factory=dict)
    generic_checks: Callable | None = None
    scope_companions: Callable | None = None
    bootstrap_items: Callable | None = None
    commands: dict[str, Callable] = field(default_factory=dict)
    teardown: Callable | None = None


_BUILTIN_MODULES = ("unity", "spacetimedb", "playwright")


def load_one(name: str) -> Adapter:
    mod = importlib.import_module(f"adapters.{name}")
    adapter = getattr(mod, "ADAPTER", None)
    if not isinstance(adapter, Adapter):
        raise RuntimeError(f"adapter '{name}' thiếu biến ADAPTER hợp lệ")
    return adapter


def load_for_config(cfg: dict[str, Any] | None) -> list[Adapter]:
    return [load_one(name) for name in config.adapter_names(cfg)]


def all_check_labels(adapters: list[Adapter] | None = None) -> dict[str, Callable]:
    """Collects check label formatters from given adapters (or all built-in ones if None)."""
    labels: dict[str, Callable] = {}
    if adapters is None:
        for name in _BUILTIN_MODULES:
            try:
                labels.update(load_one(name).labels)
            except ImportError:
                continue
        return labels
    for adapter in adapters:
        labels.update(adapter.labels)
    return labels
