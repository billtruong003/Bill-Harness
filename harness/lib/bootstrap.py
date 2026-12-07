"""Environment checks by stage. Red means: say what is broken and how to fix it. Nothing is fixed silently.

  env     git repo, then the items of config "bootstrap.env"
  server  the items of config "bootstrap.server"
  device  the items of config "bootstrap.device"

An item: {"name": "node 20", "run": "node --version", "expect": "^v2[0-9]", "fix": "cài Node 20"}; it passes when the
command exits 0 and (if given) the regex matches its output.
Unity + SpacetimeDB adapter: when config has "unity" / "spacetime" / "server_uri", the built-in items for them
(dotnet 10, spacetime CLI, Unity editor, no Editor holding the project, local server, headset over adb) are added.
"""
import os
import re
import subprocess
import urllib.request


def _run(cmd, timeout=60):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf8", errors="replace", timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return 127, str(e)


def _spacetime(h):
    return os.path.expandvars(h.cfg["spacetime"])


def _ping(h):
    try:
        with urllib.request.urlopen(h.cfg["server_uri"].rstrip("/") + "/v1/ping", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def custom_items(h, stage):
    items = []
    for it in (h.cfg.get("bootstrap") or {}).get(stage, []):
        run = it["run"]
        if isinstance(run, str):
            run = ["cmd", "/c", run] if os.name == "nt" else ["sh", "-c", run]
        code, out = _run(run, it.get("timeout", 60))
        ok = code == 0 and (not it.get("expect") or re.search(it["expect"], out, re.M) is not None)
        items.append((it["name"], ok, it.get("fix", "")))
    return items


def env_items(h):
    items = []
    code, out = _run(["git", "-C", h.root, "rev-parse", "--is-inside-work-tree"])
    items.append(("git repo", code == 0, "git init trong thư mục project"))
    if h.cfg.get("unity") or h.cfg.get("spacetime"):
        items += _unity_env_items(h)
    return items + custom_items(h, "env")


def _unity_env_items(h):
    items = []
    if h.cfg.get("spacetime"):   # .NET + SpacetimeDB only for projects that use them (a Unity-only project crashed here)
        code, out = _run(["dotnet", "--list-sdks"])
        items.append((".NET SDK 10", code == 0 and re.search(r"^10\.", out, re.M) is not None, "cài .NET 10 SDK"))
        code, out = _run([_spacetime(h), "--version"])
        m = re.search(r"tool version (\d+)\.(\d+)", out)
        items.append(("spacetime CLI >= 2.15", bool(m) and (int(m.group(1)), int(m.group(2))) >= (2, 15), "spacetime version upgrade"))
    if not h.cfg.get("unity"):
        return items
    items.append(("Unity editor", os.path.isfile(os.path.expandvars(h.cfg["unity"])), "sửa đường dẫn 'unity' trong harness/config.json"))
    locked = os.path.exists(os.path.join(h.root, "Temp", "UnityLockfile")) and "Unity.exe" in _run(["tasklist", "/FI", "IMAGENAME eq Unity.exe", "/NH"])[1]
    items.append(("không Editor nào đang mở project", not locked, "đóng Unity Editor (check chạy Unity ở chế độ batch)"))
    return items


def server_items(h):
    return (_stdb_server_items(h) if h.cfg.get("server_uri") else []) + custom_items(h, "server")


def _stdb_server_items(h):
    up = _ping(h)
    items = [("server local trả lời", up, "harness/run.ps1 server start")]
    if up:
        code, out = _run([_spacetime(h), "sql", h.cfg["database"], h.cfg.get("server_probe_sql", "SELECT 1"), "--server", h.cfg["cli_server"]])
        items.append((f"database '{h.cfg['database']}' đã có module", code == 0, "harness/run.ps1 server publish"))
    return items


def adb_path(h):
    return os.path.join(os.path.dirname(os.path.expandvars(h.cfg["unity"])), "Data", "PlaybackEngines", "AndroidPlayer", "SDK", "platform-tools", "adb.exe")


def device_items(h):
    return (_adb_device_items(h) if h.cfg.get("unity") else []) + custom_items(h, "device")


def _adb_device_items(h):
    adb = adb_path(h)
    code, out = _run([adb, "devices"])
    connected = any(l.strip().endswith("device") for l in out.splitlines()[1:])
    items = [("thiết bị nối qua adb", connected, "cắm cáp và cho phép USB debugging")]
    if connected:
        code, out = _run([adb, "shell", "dumpsys", "power"])
        items.append(("thiết bị đang thức", "mWakefulness=Awake" in out, "đánh thức thiết bị (đang ngủ thì app không mở được)"))
    return items


def run(h, stage):
    items = {"env": env_items, "server": lambda h: env_items(h) + server_items(h), "device": lambda h: env_items(h) + device_items(h)}[stage](h)
    bad = 0
    for name, ok, fix in items:
        print(f"  {'ĐẠT' if ok else 'ĐỎ '}  {name}" + ("" if ok else f"   -> {fix}"))
        bad += 0 if ok else 1
    print(f"bootstrap {stage}: {len(items) - bad}/{len(items)} đạt")
    return 1 if bad else 0


def server(h, action):
    if not h.cfg.get("server_uri") or not h.cfg.get("spacetime"):
        print("lệnh server chỉ dùng với adapter SpacetimeDB (config server_uri, spacetime, database, module)")
        return 2
    st = _spacetime(h)
    if action == "status":
        print("server local:", "đang chạy" if _ping(h) else "không trả lời", h.cfg["server_uri"])
        return 0 if _ping(h) else 1
    if action == "start":
        if _ping(h):
            print("server local đã chạy")
            return 0
        port = h.cfg["server_uri"].rsplit(":", 1)[1].strip("/")
        log = open(os.path.join(h.root, "Logs", "stdb_server.log"), "ab")
        subprocess.Popen([st, "start", "--listen-addr", f"0.0.0.0:{port}", "--data-dir", os.path.join(h.root, h.cfg["server_data"]), "--non-interactive"],
                         stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "DETACHED_PROCESS", 0))
        import time
        for _ in range(20):
            if _ping(h):
                print("server local đã bật ở", h.cfg["server_uri"])
                return 0
            time.sleep(0.5)
        print("server không lên; xem Logs/stdb_server.log")
        return 1
    if action == "publish":
        module = os.path.join(h.root, h.cfg["module"])
        # Dev data is disposable: publish fresh so Init runs (owner becomes admin) and schema changes never block.
        p = subprocess.run([st, "publish", h.cfg["database"], "--server", h.cfg["cli_server"], "--delete-data", "--yes"], cwd=module,
                           capture_output=True, text=True, encoding="utf8", errors="replace", env={**os.environ, "NO_COLOR": "1"})
        code, out = p.returncode, (p.stdout or "") + (p.stderr or "")
        print("\n".join(l for l in out.splitlines()[-6:] if "new version" not in l))
        if code != 0:
            return 1
        for key, value in h.cfg.get("seed_config", {}).items():
            q = h.cfg.get("seed_sql", "INSERT INTO config_entry (key, value) VALUES ('{key}', '{value}')").format(key=key, value=value)
            subprocess.run([st, "sql", h.cfg["database"], q, "--server", h.cfg["cli_server"]], capture_output=True)
        print(f"seeded {len(h.cfg.get('seed_config', {}))} config values")
        return 0
    return 1
