"""SpacetimeDB adapter: server_build, bindings, bots load test, server CLI & bootstrap."""
import glob
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request

from adapters import Adapter
from globs import norm, touches_patterns
from models import CheckError, FAIL, PASS, make_result


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", text)[:60]


def _read_norm(path: str) -> str:
    with open(path, encoding="utf-8-sig", errors="replace") as f:
        return f.read().replace("\r\n", "\n")


def _spacetime_bin(cfg: dict) -> str:
    return os.path.expandvars(cfg["spacetime"])


def _ping_uri(uri: str) -> bool:
    try:
        with urllib.request.urlopen(uri.rstrip("/") + "/v1/ping", timeout=3) as resp:
            return resp.status == 200
    except Exception:
        return False


def server_up(ctx) -> bool:
    return ctx.memo("server_up", lambda: _ping_uri(ctx.cfg["server_uri"]))


def require_server(ctx) -> None:
    if not server_up(ctx):
        raise CheckError(
            f"server local không trả lời ở {ctx.cfg['server_uri']} (chạy: run server start)"
        )


def build_module(ctx, module: str) -> dict:
    def run() -> dict:
        mod_dir = ctx.abs(module)
        code, out = ctx.sh(
            [ctx.tool("spacetime"), "build", "--module-path", mod_dir],
            cwd=mod_dir,
            timeout=1800,
            env={"NO_COLOR": "1"},
        )
        with open(ctx.log(_slug("build_" + module) + ".log"), "w", encoding="utf8") as f:
            f.write(out)
        wasm = sorted(
            glob.glob(os.path.join(mod_dir, "bin", "**", "publish", "*.wasm"), recursive=True),
            key=os.path.getmtime,
        )
        errors = sorted({line.strip() for line in out.splitlines() if ": error " in line})[:20]
        return {"code": code, "errors": errors, "wasm": wasm[-1] if wasm and code == 0 else None}

    return ctx.memo(("module", norm(module)), run)


def check_server_build(ctx, task: dict, chk: dict):
    cid = "C-SERVER-BUILD"
    built = build_module(ctx, chk["module"])
    if built["code"] != 0 or not built["wasm"]:
        return make_result(
            cid,
            FAIL,
            "module server không build được",
            built["errors"] or [f"spacetime build thoát {built['code']}"],
        )
    kb = os.path.getsize(built["wasm"]) // 1024
    return make_result(cid, PASS, f"module server build được ({kb} KB)")


def check_bindings(ctx, task: dict, chk: dict):
    cid = "C-BINDINGS"
    built = build_module(ctx, chk["module"])
    if not built["wasm"]:
        return make_result(cid, FAIL, "không so được bindings vì module không build", built["errors"])

    tmp = tempfile.mkdtemp(prefix="harness-gen-")
    try:
        code, out = ctx.sh(
            [
                ctx.tool("spacetime"),
                "generate",
                "--lang",
                "csharp",
                "--bin-path",
                built["wasm"],
                "--out-dir",
                tmp,
                "--namespace",
                chk["namespace"],
                "--no-config",
                "--yes",
            ],
            cwd=ctx.abs(chk["module"]),
            env={"NO_COLOR": "1"},
        )
        if code != 0:
            raise CheckError("spacetime generate hỏng: " + out[-300:])

        fresh = {
            os.path.relpath(p, tmp).replace("\\", "/"): p
            for p in glob.glob(os.path.join(tmp, "**", "*.cs"), recursive=True)
        }
        have_dir = ctx.abs(chk["out"])
        have = {
            os.path.relpath(p, have_dir).replace("\\", "/"): p
            for p in glob.glob(os.path.join(have_dir, "**", "*.cs"), recursive=True)
        }
        diff = [f"thiếu: {r}" for r in sorted(set(fresh) - set(have))]
        diff += [f"thừa: {r}" for r in sorted(set(have) - set(fresh))]
        diff += [
            f"khác: {r}"
            for r in sorted(set(fresh) & set(have))
            if _read_norm(fresh[r]) != _read_norm(have[r])
        ]
        if diff:
            return make_result(cid, FAIL, f"bindings lệch module ({len(diff)} file); sinh lại bindings", diff[:20])
        return make_result(cid, PASS, f"bindings khớp module ({len(fresh)} file)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def check_bots(ctx, task: dict, chk: dict):
    cid = f"C-BOTS[{chk['threshold']}]"
    require_server(ctx)
    with open(os.path.join(ctx.harness, "thresholds.json"), encoding="utf8") as f:
        limits = json.load(f).get("bots", {}).get(chk["threshold"])
    if not limits:
        raise CheckError(f"thresholds.json thiếu bots.{chk['threshold']}")

    dll = ctx.abs(ctx.cfg["bots_dll"])
    if not os.path.exists(dll):
        raise CheckError("BotSwarm chưa build (cần build trước khi chạy check bots)")

    csv_path = ctx.log(_slug("bots_" + chk["threshold"]) + ".csv")
    cmd = ["dotnet", dll, "--csv", csv_path, "--data", ctx.abs(ctx.cfg["server_data"])]
    for key, val in chk["args"].items():
        cmd += ["--" + key.replace("_", "-"), str(val)]

    code, out = ctx.sh(cmd, timeout=1800)
    if code != 0 or not os.path.exists(csv_path):
        raise CheckError("BotSwarm hỏng: " + out[-300:])

    with open(csv_path, encoding="utf8") as f:
        rows = [line.strip().split(",") for line in f if line.strip()]
    head = rows[0]
    body = [list(map(float, r)) for r in rows[1:]][4:]
    if not body:
        raise CheckError("BotSwarm chạy quá ngắn để đo")

    col = {name: [r[i] for r in body] for i, name in enumerate(head)}
    avg = {name: sum(vals) / len(vals) for name, vals in col.items()}
    disk_rate = 0.0
    if "dataMB" in col:
        disk_rate = (col["dataMB"][-1] - col["dataMB"][0]) / max(1, len(body) - 1) * 60

    measured = {
        "poses_per_bot": avg.get("posesPerBot", 0.0),
        "server_cpu_pct": avg.get("serverCpuPct", 0.0),
        "rtt_ms": avg.get("rttMs", -1.0),
        "alloc_kb_per_bot": avg.get("allocKBPerBot", 0.0),
        "disk_mb_per_min": disk_rate,
    }
    bad: list[str] = []
    for key, limit in limits.items():
        if key.startswith("_"):
            continue
        kind, _, metric = key.partition("_")
        value = measured.get(metric)
        if value is None:
            raise CheckError(f"ngưỡng {key}: không có số đo {metric}")
        if (kind == "min" and value < limit) or (kind == "max" and value > limit):
            bad.append(f"{metric} = {value:.1f}, ngưỡng {kind} {limit}")

    summary = ", ".join(f"{k} {v:.1f}" for k, v in measured.items())
    return make_result(cid, FAIL if bad else PASS, summary, bad)


def _generic_checks(ctx, task: dict, files: list[str]) -> list[tuple[str, object]]:
    patterns = ctx.cfg.get("server_code") or []
    if not patterns or not touches_patterns(files, patterns):
        return []
    import checks

    module = ctx.cfg["module"]
    bindings_cfg = ctx.cfg.get("bindings") or {}
    return [
        ("server_build", lambda: checks.run_one(ctx, task, {"kind": "server_build", "module": module})),
        ("bindings", lambda: checks.run_one(ctx, task, {"kind": "bindings", "module": module, **bindings_cfg})),
    ]


def _run_cmd(cmd: list[str], timeout: int = 60) -> tuple[int, str]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf8", errors="replace", timeout=timeout)
        return proc.returncode, (proc.stdout or "") + (proc.stderr or "")
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return 127, str(exc)


def _bootstrap_items(harness, stage: str) -> list[tuple[str, bool, str]]:
    cfg = harness.cfg
    items: list[tuple[str, bool, str]] = []
    if stage == "env" and cfg.get("spacetime"):
        code, out = _run_cmd(["dotnet", "--list-sdks"])
        items.append((".NET SDK 10", code == 0 and re.search(r"^10\.", out, re.M) is not None, "cài .NET 10 SDK"))
        code, out = _run_cmd([_spacetime_bin(cfg), "--version"])
        match = re.search(r"tool version (\d+)\.(\d+)", out)
        ok = bool(match) and (int(match.group(1)), int(match.group(2))) >= (2, 15)
        items.append(("spacetime CLI >= 2.15", ok, "spacetime version upgrade"))
    elif stage == "server" and cfg.get("server_uri"):
        up = _ping_uri(cfg["server_uri"])
        items.append(("server local trả lời", up, "run server start"))
        if up and cfg.get("spacetime"):
            probe_sql = cfg.get("server_probe_sql", "SELECT 1")
            code, _ = _run_cmd([_spacetime_bin(cfg), "sql", cfg["database"], probe_sql, "--server", cfg["cli_server"]])
            items.append((f"database '{cfg['database']}' đã có module", code == 0, "run server publish"))
    return items


def cmd_server(harness, args) -> int:
    cfg = harness.cfg
    if not cfg.get("server_uri") or not cfg.get("spacetime"):
        print("lệnh server chỉ dùng với adapter SpacetimeDB (config server_uri, spacetime, database, module)")
        return 2

    st = _spacetime_bin(cfg)
    action = args.action
    if action == "status":
        up = _ping_uri(cfg["server_uri"])
        print("server local:", "đang chạy" if up else "không trả lời", cfg["server_uri"])
        return 0 if up else 1

    if action == "start":
        if _ping_uri(cfg["server_uri"]):
            print("server local đã chạy")
            return 0
        port = cfg["server_uri"].rsplit(":", 1)[1].strip("/")
        log_path = os.path.join(harness.root, "Logs", "stdb_server.log")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
        with open(log_path, "ab") as log_file:
            subprocess.Popen(
                [
                    st,
                    "start",
                    "--listen-addr",
                    f"0.0.0.0:{port}",
                    "--data-dir",
                    os.path.join(harness.root, cfg["server_data"]),
                    "--non-interactive",
                ],
                stdout=log_file,
                stderr=log_file,
                creationflags=flags,
            )
        for _ in range(20):
            if _ping_uri(cfg["server_uri"]):
                print("server local đã bật ở", cfg["server_uri"])
                return 0
            time.sleep(0.5)
        print("server không lên; xem Logs/stdb_server.log")
        return 1

    if action == "publish":
        module = os.path.join(harness.root, cfg["module"])
        proc = subprocess.run(
            [st, "publish", cfg["database"], "--server", cfg["cli_server"], "--delete-data", "--yes"],
            cwd=module,
            capture_output=True,
            text=True,
            encoding="utf8",
            errors="replace",
            env={**os.environ, "NO_COLOR": "1"},
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        print("\n".join(line for line in out.splitlines()[-6:] if "new version" not in line))
        if proc.returncode != 0:
            return 1
        seed_sql = cfg.get("seed_sql", "INSERT INTO config_entry (key, value) VALUES ('{key}', '{value}')")
        for key, value in cfg.get("seed_config", {}).items():
            subprocess.run(
                [st, "sql", cfg["database"], seed_sql.format(key=key, value=value), "--server", cfg["cli_server"]],
                capture_output=True,
            )
        print(f"seeded {len(cfg.get('seed_config', {}))} config values")
        return 0

    return 1


ADAPTER = Adapter(
    name="spacetimedb",
    checks={
        "server_build": check_server_build,
        "bindings": check_bindings,
        "bots": check_bots,
    },
    labels={
        "server_build": lambda c: f"module `{c['module']}` build được",
        "bindings": lambda c: "code client sinh ra khớp module",
        "bots": lambda c: f"bot đo tải, ngưỡng `{c['threshold']}`",
    },
    generic_checks=_generic_checks,
    bootstrap_items=_bootstrap_items,
    commands={"server": cmd_server},
)
