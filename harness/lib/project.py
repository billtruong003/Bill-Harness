"""Project settings from harness/config.json, with defaults. The core reads names and paths only through here,
so nothing in lib/ is tied to one project."""

DEFAULTS = {
    "project_name": "Project",
    "reviewer": "Owner",                    # the only name accepted in harness/approvals/*.json
    "ai_trailer": "noreply@anthropic.com",  # an approval whose last commit carries this text does not count
    "device_name": "thiết bị",              # what device(...) checks call the hardware (kính, điện thoại...)
    "branch": "main",
    "always_allowed": [],                   # extra paths every task may write (generated code, lock files)
    "test_sources": {"roots": [], "ext": [".cs"], "skip": ["bin", "obj", "Generated", "node_modules", ".git"]},
    "generic_checks": [],                   # [{"name", "when": [globs], "check": {...}}], added to every task that touches "when"
    "max_attempts": 3,
}


def get(cfg, key):
    value = (cfg or {}).get(key)
    return DEFAULTS.get(key) if value is None else value


def test_sources(cfg):
    merged = dict(DEFAULTS["test_sources"])
    merged.update((cfg or {}).get("test_sources") or {})
    return merged
