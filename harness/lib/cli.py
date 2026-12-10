"""Unified CLI entry point for Bill Harness."""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from machine import Harness  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run", description="Bill Harness CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    json_flag = (("--json",), {"dest": "as_json", "action": "store_true", "help": "output JSON"})
    batch_flag = (("--batch",), {"action": "store_true", "help": "start Unity batch instead of open Editor"})
    id_arg = (("id",), {})

    def add_cmd(name: str, *args):
        sp = sub.add_parser(name)
        for flags, kw in args:
            sp.add_argument(*flags, **kw)
        return sp

    add_cmd("validate", json_flag)
    add_cmd("init")
    add_cmd("report")
    add_cmd("baseline")
    add_cmd("missing", (("--scope",), {"default": None}))
    add_cmd("status", (("--phase",), {"default": None}), json_flag)
    add_cmd(
        "next",
        (("--phase",), {"default": None}),
        (("--max",), {"type": int, "default": 1}),
        (("--dry",), {"action": "store_true"}),
        json_flag,
    )
    add_cmd("sync", (("--dry",), {"action": "store_true"}), (("--force",), {"action": "store_true"}))
    add_cmd("start", id_arg)
    add_cmd(
        "post",
        id_arg,
        (("--dry",), {"action": "store_true"}),
        (("--all",), {"dest": "run_all", "action": "store_true", "help": "disable fail-fast"}),
        (("--no-cache",), {"dest": "no_cache", "action": "store_true", "help": "ignore dry-run cache"}),
        (("--tier",), {"default": None, "choices": ["fast", "group", "full"]}),
        batch_flag,
        json_flag,
    )
    add_cmd("integrate", id_arg)
    add_cmd("finish", id_arg, (("message",), {"nargs": "?", "default": "chốt task"}), (("--coauthor",), {"default": ""}))
    add_cmd("prompt", id_arg)
    add_cmd("adopt", id_arg, (("--commit",), {"required": True}), (("--reason",), {"required": True}))
    add_cmd("mark", id_arg, (("status",), {}), (("--reason",), {"default": ""}))
    add_cmd("reopen", id_arg, (("--reason",), {"default": ""}), (("--base",), {"default": ""}))
    add_cmd("audit", (("--phase",), {"default": None}), batch_flag, json_flag)
    add_cmd("gate", (("phase",), {}))
    add_cmd("server", (("action",), {"choices": ["start", "status", "publish"]}))
    add_cmd("bootstrap", (("--stage",), {"default": "env", "choices": ["env", "server", "device"]}))

    lesson_sp = sub.add_parser("lesson")
    lesson_sub = lesson_sp.add_subparsers(dest="lesson_cmd", required=True)
    lesson_add = lesson_sub.add_parser("add")
    for flag in ("--task", "--check", "--kind", "--symptom", "--cause", "--fix"):
        lesson_add.add_argument(flag, required=True)
    lesson_sub.add_parser("gen")
    lesson_sub.add_parser("lint")

    q_sp = sub.add_parser("quarantine")
    q_sub = q_sp.add_subparsers(dest="q_cmd", required=True)
    q_list = q_sub.add_parser("list")
    q_list.add_argument("--json", dest="as_json", action="store_true")
    q_clear = q_sub.add_parser("clear")
    q_clear.add_argument("name")

    mem_sp = sub.add_parser("mem")
    mem_sub = mem_sp.add_subparsers(dest="mem_cmd", required=True)
    mem_search = mem_sub.add_parser("search")
    mem_search.add_argument("query")
    mem_search.add_argument("--top", type=int, default=5)
    mem_search.add_argument("--kind", default=None)
    mem_search.add_argument("--json", dest="as_json", action="store_true")

    mem_add = mem_sub.add_parser("add")
    mem_add.add_argument("--kind", required=True, choices=["summary", "pitfall", "decision", "diagnosis"])
    mem_add.add_argument("--topic", required=True)
    mem_add.add_argument("--title", required=True)
    mem_add.add_argument("--body", required=True)
    mem_add.add_argument("--files", default="")
    mem_add.add_argument("--tags", default="")
    mem_add.add_argument("--task", default="")

    mem_stats = mem_sub.add_parser("stats")
    mem_stats.add_argument("--json", dest="as_json", action="store_true")
    mem_sub.add_parser("migrate-lessons")
    mem_sub.add_parser("reindex")

    add_cmd("preflight", (("--phase",), {"default": None}), json_flag)
    add_cmd(
        "approve",
        id_arg,
        (("--key",), {"default": ""}),
        (("--note",), {"default": ""}),
    )
    add_cmd(
        "autopilot",
        (("--phase",), {"default": None}),
        (("--budget",), {"type": float, "default": 50.0}),
        (("--task-budget",), {"dest": "task_budget", "type": float, "default": 15.0}),
        (("--min-left",), {"dest": "min_left", "type": float, "default": 2.0}),
        (("--runner",), {"default": "claude", "choices": ["claude", "codex", "gemini", "custom"]}),
        (("--model",), {"default": ""}),
        (("--no-review",), {"dest": "no_review", "action": "store_true"}),
        (("--review-rounds",), {"dest": "review_rounds", "type": int, "default": 2}),
        (("--timeout",), {"type": int, "default": 1800}),
        (("--coauthor",), {"default": ""}),
    )

    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    harness = Harness()
    harness.batch = bool(getattr(args, "batch", False))
    return getattr(harness, "cmd_" + args.command)(args)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8", errors="replace")
    sys.exit(main())
