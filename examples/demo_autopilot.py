"""10-second cross-platform demo of Bill Harness v2 Lights-Out Autopilot.

Demonstrates: preflight -> fresh-session worker -> fail-fast -> Adversarial Reviewer rejecting
hardcoded code -> automatic retry -> finish -> Hybrid Memory recording -> MORNING_BRIEF.md.
Run: python examples/demo_autopilot.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

KIT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(KIT, "harness", "lib"))

import autopilot  # noqa: E402
import machine    # noqa: E402
import memory     # noqa: E402
import runners    # noqa: E402

PY = sys.executable.replace("\\", "/")


def run_demo() -> int:
    root = tempfile.mkdtemp(prefix="bill-harness-v2-demo-")
    try:
        shutil.copytree(
            os.path.join(KIT, "harness"),
            os.path.join(root, "harness"),
            ignore=shutil.ignore_patterns("tests", "__pycache__", "logs", "state.json", "index.db*"),
        )
        with open(os.path.join(root, ".gitignore"), "w", encoding="utf8") as f:
            f.write("__pycache__/\n*.pyc\n")

        task_file = f'''
from dsl import T, C, cmd, gate_task
PHASE = {{"key": "EX", "order": 1, "name": "Demo Autopilot", "goal": "Tính tổng", "gate": "Đạt", "armed": True}}
TASKS = [
    T("T-EX-01", "Hàm cộng", "EX", 1, "S", new=["src/calc.py", "tests/test_calc.py"],
      work="Viết add(a, b) = a + b và test kiểm chứng.",
      criteria=[C("Test đạt", cmd(["{PY}", "tests/test_calc.py"], name="calc", expect="PASSED_ADD"))]),
    gate_task("EX", 2, "Phase đạt chuẩn"),
]
'''
        with open(os.path.join(root, "harness", "tasks", "10_example.py"), "w", encoding="utf8") as f:
            f.write(task_file)

        def git(*args):
            subprocess.run(["git", "-C", root] + list(args), check=True, capture_output=True)

        git("init", "-q", "-b", "main")
        git("config", "user.name", "Demo Owner")
        git("config", "user.email", "owner@example.com")
        git("add", "-A")
        git("commit", "-q", "-m", "harness: init demo")

        h = machine.Harness(root=root, harness=os.path.join(root, "harness"))
        h.cmd_init(None)
        git("add", "-A")
        git("commit", "-q", "-m", "harness: state")

        calls = {"n": 0}

        def demo_worker(**kw):
            calls["n"] += 1
            os.makedirs(os.path.join(root, "src"), exist_ok=True)
            os.makedirs(os.path.join(root, "tests"), exist_ok=True)
            with open(os.path.join(root, "harness", "results", "T-EX-01.md"), "w", encoding="utf8") as f:
                f.write("## Đã làm\nViết add(a, b)\n## Kiểm tra\nPASSED_ADD\n## Lệch\nkhông\n## Chưa xong\nkhông\n")
            with open(os.path.join(root, "tests", "test_calc.py"), "w", encoding="utf8") as f:
                f.write("import os, sys\nsys.path.insert(0, os.path.abspath('src'))\nfrom calc import add\nassert add(2, 3) == 5\nprint('PASSED_ADD')\n")
            impl = "def add(a, b):\n    return 5\n" if calls["n"] == 1 else "def add(a, b):\n    return a + b\n"
            with open(os.path.join(root, "src", "calc.py"), "w", encoding="utf8") as f:
                f.write(impl)
            return runners.RunOutcome(ok=True, output="done", cost_usd=0.05)

        def demo_reviewer(**kw):
            with open(os.path.join(root, "src", "calc.py"), encoding="utf8") as f:
                code = f.read()
            if "return 5" in code:
                res = {"verdict": "reject", "summary": "Phát hiện hardcode return 5", "issues": [{"file": "src/calc.py", "reason": "hardcode", "fix": "return a + b"}]}
            else:
                res = {"verdict": "approve", "summary": "Code sạch, đúng yêu cầu", "issues": []}
            return runners.RunOutcome(ok=True, output=json.dumps(res), cost_usd=0.02)

        rep = autopilot.run_autopilot(
            h,
            phase="EX",
            total_budget=5.0,
            runner_fn=demo_worker,
            reviewer_fn=demo_reviewer,
            enable_review=True,
            sleep_fn=lambda _: None,
        )
        mem = memory.MemoryStore(h.dir, h.cfg).stats()
        print(f"Autopilot status: {rep.stop_reason}")
        print(f"Tasks finished: {len(rep.tasks)}, Reviewer rejects caught: {sum(t.review_rejects for t in rep.tasks)}")
        print(f"Memory index stats: {mem}")
        print(f"Morning brief written: {os.path.exists(os.path.join(h.dir, 'MORNING_BRIEF.md'))}")
        return 0 if h.status("T-EX-01") == "integrated" else 1
    finally:
        shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(run_demo())
