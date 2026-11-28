"""A throwaway project with its own git repo, harness folder and task data, for testing the machine."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap

LIB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib")
if LIB not in sys.path:
    sys.path.insert(0, LIB)

import machine  # noqa: E402

CONFIG = {
    "unity": "unity.exe", "spacetime": "spacetime.exe", "server_uri": "http://127.0.0.1:1", "cli_server": "x", "database": "x",
    "module": "Server/Game.Server", "server_data": "Server/.data", "bots_dll": "bots.dll",
    "regression": {"platform": "PlayMode", "assembly": "Reg.Tests", "category": None},
    "unity_code": ["Assets/**/*.cs"], "gameplay_code": ["Assets/Game/**"], "server_code": ["Server/**"], "max_attempts": 3,
    "project_name": "Demo", "reviewer": "Bill",
}

DATA = '''
from dsl import T, C, doc, manual, audit_phase
PHASE = {"key": "A", "order": 1, "name": "Phase A", "goal": "goal", "gate": "gate text", "armed": True}
IDEAS = {"I1": {"name": "idea one", "group": "G"}}
TASKS = [
    T("T-A-01", "first", "A", 1, "S", new=["docs/one.md"], ideas=["I1"], work="write one",
      criteria=[C("one exists", doc("docs/one.md", "hello"))]),
    T("T-A-02", "second", "A", 2, "S", deps=["T-A-01"], new=["docs/two.md"], work="write two",
      criteria=[C("two exists", doc("docs/two.md")), C("looks right", manual("look", "open it and look"))]),
    T("T-A-GATE", "gate", "A", 3, "S", gate=True, work="report",
      criteria=[C("phase still green", audit_phase("A")), C("accepted", manual("gate", "Bill accepts phase A"))]),
]
'''


class Project:
    def __init__(self, data=DATA, extra=None):
        self.root = tempfile.mkdtemp(prefix="harness-test-")
        self.harness = os.path.join(self.root, "harness")
        for d in ("tasks", "approvals", "results", "prompts", "baseline"):
            os.makedirs(os.path.join(self.harness, d))
        self.write("harness/config.json", json.dumps(CONFIG))
        self.write("harness/tasks/a.py", textwrap.dedent(data))
        for name, text in (extra or {}).items():
            self.write(name, text)
        self.write("harness/.gitignore", "logs/\n__pycache__/\n")
        self.git("init", "-q", "-b", "main")
        self.git("config", "user.email", "bill@example.com")
        self.git("config", "user.name", "Bill")
        self.commit("init")

    def write(self, rel, text):
        full = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf8") as f:
            f.write(text)

    def git(self, *args):
        return subprocess.run(["git", "-C", self.root] + list(args), capture_output=True, text=True, check=True).stdout

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def harness_obj(self):
        return machine.Harness(root=self.root, harness=self.harness, state_path=os.path.join(self.harness, "state.json"),
                               task_dir=os.path.join(self.harness, "tasks"))

    def run(self, *argv):
        """Runs one command like the CLI would; returns (exit code, printed text)."""
        import contextlib
        import io
        buf = io.StringIO()
        h = self.harness_obj()
        ap_args = _parse(argv)
        with contextlib.redirect_stdout(buf):
            try:
                code = getattr(h, "cmd_" + ap_args.command)(ap_args)
            except SystemExit as e:
                code = e.code if isinstance(e.code, int) else 1
                if not isinstance(e.code, int) and e.code:
                    print(e.code)
        return code, buf.getvalue()

    def status(self, tid):
        return self.harness_obj().status(tid)

    def result_file(self, tid):
        self.write(f"harness/results/{tid}.md", "# r\n## Đã làm\nx\n## Kiểm tra\nx\n## Lệch so với task\nkhông\n## Chưa xong\nkhông\n")

    def approve(self, tid, keys, reviewer="Bill", trailer=None, commit=True):
        self.write(f"harness/approvals/{tid}.json", json.dumps({"reviewer": reviewer, "date": "2026-11-18", "items": {k: {"note": "ok"} for k in keys}}))
        if commit:
            self.commit("approve " + tid + ("\n\n" + trailer if trailer else ""))

    def close(self):
        shutil.rmtree(self.root, ignore_errors=True)


def _parse(argv):
    import argparse
    ns = argparse.Namespace(command=argv[0], id=None, phase=None, scope=None, dry=False, force=False, max=1,
                            commit=None, reason="", status=None, stage="env", action=None)
    rest = list(argv[1:])
    positional = []
    while rest:
        a = rest.pop(0)
        if a.startswith("--"):
            key = a[2:].replace("-", "_")
            if key in ("dry", "force"):
                setattr(ns, key, True)
            else:
                val = rest.pop(0)
                setattr(ns, key, int(val) if key == "max" else val)
        else:
            positional.append(a)
    if ns.command in ("gate",):
        ns.phase = positional[0]
    elif positional:
        ns.id = positional[0]
        if len(positional) > 1:
            ns.status = positional[1]
    return ns
