"""Hybrid Memory Engine: compact Pin memory + SQLite FTS5 + pluggable Vector Embedding + Auto-supersede.

Keeps per-task injected context strictly bounded (~600-900 tokens) regardless of project length,
while allowing on-demand semantic + exact-symbol search via `run mem search`.
"""
import json
import math
import os
import re
import sqlite3
import urllib.request
from typing import Any, Callable

from globs import norm
import rules
from state import now

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    topic TEXT NOT NULL,
    task_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    files_json TEXT NOT NULL DEFAULT '[]',
    tags_json TEXT NOT NULL DEFAULT '[]',
    commit_sha TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    embedding_json TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_status_topic ON items(status, topic);
CREATE INDEX IF NOT EXISTS idx_items_kind_status ON items(kind, status);
CREATE VIRTUAL TABLE IF NOT EXISTS items_fts USING fts5(
    title,
    body,
    tags,
    files,
    content='items',
    content_rowid='id'
);
"""

SYMBOL_RE = re.compile(
    r"^\s*(?:export\s+)?(?:async\s+)?(?:def|class|function|interface|type|public\s+(?:class|struct|interface|enum|static|void|[A-Za-z0-9_<>]+))\s+([A-Za-z_][A-Za-z0-9_]*)",
    re.MULTILINE,
)

FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def estimate_tokens(text: str) -> int:
    return max(0, (len(text) + 3) // 4)


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


# ---------------------------------------------------------------- Pluggable Embedder

def build_embedder(cfg: dict | None = None) -> Callable[[list[str]], list[list[float]]] | None:
    """Returns a callable(texts) -> vectors, or None to use pure FTS5 without external deps."""
    mem_cfg = (cfg or {}).get("memory") or {}
    backend = (mem_cfg.get("embedder") or "auto").lower()
    if backend == "none":
        return None

    if backend in ("auto", "fastembed"):
        try:
            from fastembed import TextEmbedding  # type: ignore

            model_name = mem_cfg.get("model") or "BAAI/bge-small-en-v1.5"
            model = TextEmbedding(model_name=model_name)
            return lambda texts: [list(map(float, vec)) for vec in model.embed(texts)]
        except Exception:
            if backend == "fastembed":
                return None

    if backend == "ollama":
        url = (mem_cfg.get("url") or "http://127.0.0.1:11434").rstrip("/") + "/api/embeddings"
        model_name = mem_cfg.get("model") or "nomic-embed-text"

        def _ollama(texts: list[str]) -> list[list[float]]:
            out: list[list[float]] = []
            for text in texts:
                payload = json.dumps({"model": model_name, "prompt": text}).encode("utf8")
                req = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=15) as resp:
                    data = json.loads(resp.read().decode("utf8"))
                out.append([float(x) for x in data.get("embedding", [])])
            return out

        return _ollama

    if backend == "http":
        url = mem_cfg.get("url", "")
        model_name = mem_cfg.get("model", "text-embedding-3-small")
        api_key = os.environ.get(mem_cfg.get("api_key_env", "OPENAI_API_KEY"), "")
        if not url:
            return None

        def _http(texts: list[str]) -> list[list[float]]:
            payload = json.dumps({"model": model_name, "input": texts}).encode("utf8")
            headers = {"Content-Type": "application/json"}
            if api_key:
                headers["Authorization"] = f"Bearer {api_key}"
            req = urllib.request.Request(url, data=payload, headers=headers)
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf8"))
            return [[float(x) for x in row["embedding"]] for row in data.get("data", [])]

        return _http

    return None


# ---------------------------------------------------------------- Memory Store

class MemoryStore:
    """Local SQLite hybrid store (FTS5 BM25 + optional Vector Embedding + Auto-supersede)."""

    def __init__(
        self,
        harness_dir: str,
        cfg: dict | None = None,
        embedder: Callable[[list[str]], list[list[float]]] | None = None,
    ):
        self.harness_dir = harness_dir
        self.mem_dir = os.path.join(harness_dir, "memory")
        self.db_path = os.path.join(self.mem_dir, "index.db")
        self.core_path = os.path.join(self.mem_dir, "core.md")
        self.cfg = cfg or {}
        self._embedder = embedder if embedder is not None else build_embedder(self.cfg)
        os.makedirs(self.mem_dir, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def _embed_text(self, text: str) -> list[float]:
        if not self._embedder:
            return []
        try:
            vecs = self._embedder([text])
            return vecs[0] if vecs else []
        except Exception:
            return []

    def _sync_fts_row(self, conn: sqlite3.Connection, row_id: int) -> None:
        row = conn.execute("SELECT id, title, body, tags_json, files_json FROM items WHERE id = ?", (row_id,)).fetchone()
        if not row:
            return
        tags = " ".join(json.loads(row["tags_json"]))
        files = " ".join(json.loads(row["files_json"]))
        conn.execute("INSERT INTO items_fts(rowid, title, body, tags, files) VALUES (?, ?, ?, ?, ?)", (row["id"], row["title"], row["body"], tags, files))

    def _rebuild_fts(self, conn: sqlite3.Connection) -> None:
        conn.execute("INSERT INTO items_fts(items_fts) VALUES('delete-all')")
        rows = conn.execute("SELECT id, title, body, tags_json, files_json FROM items WHERE status = 'active'").fetchall()
        for row in rows:
            tags = " ".join(json.loads(row["tags_json"]))
            files = " ".join(json.loads(row["files_json"]))
            conn.execute("INSERT INTO items_fts(rowid, title, body, tags, files) VALUES (?, ?, ?, ?, ?)", (row["id"], row["title"], row["body"], tags, files))

    def add(
        self,
        kind: str,
        topic: str,
        title: str,
        body: str,
        *,
        files: list[str] | tuple[str, ...] = (),
        tags: list[str] | tuple[str, ...] = (),
        task_id: str = "",
        commit_sha: str = "",
    ) -> int:
        """Inserts a memory item and marks any previous active item with the same topic as superseded."""
        clean_files = [norm(f) for f in files if f]
        clean_tags = [str(t).strip().lower() for t in tags if str(t).strip()]
        ts = now()
        embed_input = f"{title}\n{body}\n{' '.join(clean_tags)} {' '.join(clean_files)}"
        vec = self._embed_text(embed_input)

        with self._connect() as conn:
            conn.execute(
                "UPDATE items SET status = 'superseded', updated_at = ? WHERE topic = ? AND status = 'active'",
                (ts, topic),
            )
            cur = conn.execute(
                """
                INSERT INTO items(kind, topic, task_id, title, body, files_json, tags_json, commit_sha, status, embedding_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)
                """,
                (
                    kind,
                    topic,
                    task_id,
                    title.strip(),
                    body.strip(),
                    json.dumps(clean_files, ensure_ascii=False),
                    json.dumps(clean_tags, ensure_ascii=False),
                    commit_sha,
                    json.dumps(vec) if vec else "",
                    ts,
                    ts,
                ),
            )
            row_id = int(cur.lastrowid)
            self._rebuild_fts(conn)
        return row_id

    def invalidate_files(self, changed_files: list[str], *, kinds: tuple[str, ...] = ("summary", "decision"), keep_task_id: str = "") -> int:
        """Marks active items referencing modified files as superseded so stale facts never surface."""
        targets = {norm(f).lower() for f in changed_files if f}
        if not targets:
            return 0
        ts = now()
        changed = 0
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, kind, task_id, files_json FROM items WHERE status = 'active'",
            ).fetchall()
            for row in rows:
                if row["kind"] not in kinds:
                    continue
                if keep_task_id and row["task_id"] == keep_task_id:
                    continue
                row_files = {norm(f).lower() for f in json.loads(row["files_json"])}
                if row_files & targets:
                    conn.execute("UPDATE items SET status = 'superseded', updated_at = ? WHERE id = ?", (ts, row["id"]))
                    changed += 1
            if changed:
                self._rebuild_fts(conn)
        return changed

    def search(
        self,
        query: str,
        *,
        top: int = 5,
        kind: str | None = None,
        focus_files: list[str] | tuple[str, ...] = (),
    ) -> list[dict[str, Any]]:
        """Hybrid search combining SQLite FTS5 BM25 + Vector Cosine Similarity via Reciprocal Rank Fusion."""
        tokens = FTS_TOKEN_RE.findall(query or "")
        fts_ranks: dict[int, int] = {}
        vec_ranks: dict[int, int] = {}
        focus_set = {norm(f).lower() for f in focus_files if f}

        with self._connect() as conn:
            active_rows = conn.execute(
                "SELECT * FROM items WHERE status = 'active'" + (" AND kind = ?" if kind else ""),
                ((kind,) if kind else ()),
            ).fetchall()
            if not active_rows:
                return []
            by_id = {int(r["id"]): dict(r) for r in active_rows}

            if tokens:
                fts_query = " OR ".join(f'"{t}"' for t in tokens[:16])
                try:
                    fts_hits = conn.execute(
                        "SELECT rowid, bm25(items_fts) AS rank FROM items_fts WHERE items_fts MATCH ? ORDER BY rank LIMIT ?",
                        (fts_query, max(20, top * 4)),
                    ).fetchall()
                    rank_pos = 1
                    for hit in fts_hits:
                        rid = int(hit["rowid"])
                        if rid in by_id:
                            fts_ranks[rid] = rank_pos
                            rank_pos += 1
                except sqlite3.OperationalError:
                    pass

        q_vec = self._embed_text(query) if query and self._embedder else []
        if q_vec:
            scored: list[tuple[float, int]] = []
            for rid, row in by_id.items():
                if not row["embedding_json"]:
                    continue
                try:
                    sim = cosine_similarity(q_vec, json.loads(row["embedding_json"]))
                except ValueError:
                    continue
                if sim > 0.05:
                    scored.append((sim, rid))
            scored.sort(reverse=True)
            for pos, (_, rid) in enumerate(scored[: max(20, top * 4)], 1):
                vec_ranks[rid] = pos

        k_rrf = 60.0
        combined: list[tuple[float, int]] = []
        for rid, row in by_id.items():
            score = 0.0
            if rid in fts_ranks:
                score += 1.0 / (k_rrf + fts_ranks[rid])
            if rid in vec_ranks:
                score += 1.0 / (k_rrf + vec_ranks[rid])
            if focus_set:
                row_files = {norm(f).lower() for f in json.loads(row["files_json"])}
                if row_files & focus_set:
                    score += 0.015
            if score > 0.0:
                combined.append((score, rid))

        combined.sort(key=lambda item: (item[0], item[1]), reverse=True)
        results: list[dict[str, Any]] = []
        for score, rid in combined[:top]:
            row = by_id[rid]
            results.append(
                {
                    "id": rid,
                    "kind": row["kind"],
                    "topic": row["topic"],
                    "task_id": row["task_id"],
                    "title": row["title"],
                    "body": row["body"],
                    "files": json.loads(row["files_json"]),
                    "tags": json.loads(row["tags_json"]),
                    "score": round(score, 5),
                }
            )
        return results

    def get_by_topic(self, topic: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM items WHERE topic = ? AND status = 'active' LIMIT 1", (topic,)).fetchone()
        if not row:
            return None
        return {
            "id": int(row["id"]),
            "kind": row["kind"],
            "topic": row["topic"],
            "task_id": row["task_id"],
            "title": row["title"],
            "body": row["body"],
            "files": json.loads(row["files_json"]),
            "tags": json.loads(row["tags_json"]),
        }

    def reindex(self) -> int:
        """Re-computes FTS5 index and embeddings for all active items."""
        with self._connect() as conn:
            rows = conn.execute("SELECT id, title, body, tags_json, files_json FROM items WHERE status = 'active'").fetchall()
            updated = 0
            for row in rows:
                tags = " ".join(json.loads(row["tags_json"]))
                files = " ".join(json.loads(row["files_json"]))
                vec = self._embed_text(f"{row['title']}\n{row['body']}\n{tags} {files}")
                if vec:
                    conn.execute("UPDATE items SET embedding_json = ?, updated_at = ? WHERE id = ?", (json.dumps(vec), now(), row["id"]))
                    updated += 1
            self._rebuild_fts(conn)
        return updated

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            active = conn.execute("SELECT kind, COUNT(*) AS c FROM items WHERE status = 'active' GROUP BY kind").fetchall()
            superseded = conn.execute("SELECT COUNT(*) AS c FROM items WHERE status = 'superseded'").fetchone()["c"]
            embedded = conn.execute("SELECT COUNT(*) AS c FROM items WHERE status = 'active' AND embedding_json != ''").fetchone()["c"]
        by_kind = {r["kind"]: int(r["c"]) for r in active}
        return {
            "active_total": sum(by_kind.values()),
            "by_kind": by_kind,
            "superseded": int(superseded),
            "embedded": int(embedded),
            "vector_enabled": self._embedder is not None,
        }

    def migrate_lessons(self) -> int:
        """Imports active rows from harness/lessons.md into pitfalls in index.db."""
        rows = rules.read(self.harness_dir)
        imported = 0
        for row in rows:
            if row["fix"].startswith("(giải quyết"):
                continue
            self.add(
                kind="pitfall",
                topic=f"lesson:{row['code']}",
                title=f"{row['code']} [{row['check']}] {row['symptom'][:80]}",
                body=f"{row['fix']} (Lý do: {row['cause']})",
                tags=[row["kind"], row["check"]],
                task_id=row["task"],
            )
            imported += 1
        return imported

    def record_task_summary(self, task: dict, result_md_path: str, commit_sha: str = "") -> int:
        """Compresses harness/results/<ID>.md into a tight summary entry in index.db."""
        done_line = task["name"]
        diff_line = ""
        if os.path.isfile(result_md_path):
            with open(result_md_path, encoding="utf8", errors="replace") as f:
                text = f.read()
            done_line = _extract_section_one_line(text, "đã làm") or done_line
            diff_line = _extract_section_one_line(text, "lệch")
        files = list(task.get("owns", [])) + list(task.get("new", []))
        body = done_line[:180]
        if diff_line and diff_line.lower() not in ("không", "none", "-"):
            body += f" | Lệch: {diff_line[:100]}"
        return self.add(
            kind="summary",
            topic=f"task:{task['id']}",
            title=f"{task['id']}: {task['name']}",
            body=body,
            files=files,
            tags=[task["phase"], f"size:{task['size']}"],
            task_id=task["id"],
            commit_sha=commit_sha,
        )


def _extract_section_one_line(markdown: str, keyword: str) -> str:
    capture = False
    collected: list[str] = []
    for raw in markdown.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            capture = keyword in line.lower()
            continue
        if capture and line:
            collected.append(line.lstrip("-* "))
            if len(" ".join(collected)) >= 160:
                break
    return " ".join(collected).strip()


# ---------------------------------------------------------------- Prompt Context Assembly (Token-Bounded)

def read_pin_memory(harness_dir: str, max_lines: int = 30) -> str:
    core_path = os.path.join(harness_dir, "memory", "core.md")
    if not os.path.isfile(core_path):
        return ""
    with open(core_path, encoding="utf8", errors="replace") as f:
        lines = [line.rstrip() for line in f if line.strip()]
    return "\n".join(lines[:max_lines])


def read_scratchpad(harness_dir: str, task_id: str, max_lines: int = 20) -> str:
    path = os.path.join(harness_dir, "logs", task_id, "scratchpad.md")
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf8", errors="replace") as f:
        lines = [line.rstrip() for line in f if line.strip()]
    return "\n".join(lines[-max_lines:])


def scan_repo_map(root: str, focus_files: list[str], max_chars: int = 700) -> str:
    """Extracts real file paths + public symbols in task focus paths to prevent hallucination."""
    lines: list[str] = []
    total = 0
    seen: set[str] = set()
    for rel in focus_files:
        if "*" in rel or "?" in rel:
            continue
        clean = norm(rel)
        if clean in seen:
            continue
        seen.add(clean)
        full = os.path.join(root, clean)
        if not os.path.isfile(full):
            continue
        try:
            with open(full, encoding="utf8", errors="replace") as f:
                text = f.read(16000)
        except OSError:
            continue
        symbols = list(dict.fromkeys(SYMBOL_RE.findall(text)))[:8]
        entry = f"- `{clean}`" + (f": {', '.join(symbols)}" if symbols else "")
        if total + len(entry) + 1 > max_chars:
            break
        lines.append(entry)
        total += len(entry) + 1
    return "\n".join(lines)


def build_task_memory_bundle(
    root: str,
    harness_dir: str,
    cfg: dict,
    task: dict,
    deps: list[str] | None = None,
    store: MemoryStore | None = None,
    max_tokens: int = 850,
) -> str:
    """Assembles bounded (~600-850 token) memory section for a task prompt."""
    mem = store or MemoryStore(harness_dir, cfg)
    budget_chars = max(800, max_tokens * 4)
    sections: list[str] = []

    pin = read_pin_memory(harness_dir, max_lines=30)
    if pin:
        sections.append("### Pin Memory (`harness/memory/core.md`)\n" + pin[:1200])

    dep_lines: list[str] = []
    for dep_id in deps or task.get("deps", []):
        entry = mem.get_by_topic(f"task:{dep_id}")
        if entry:
            dep_lines.append(f"- **{dep_id}**: {entry['body'][:140]}")
    if dep_lines:
        sections.append("### Ngữ cảnh từ task phụ thuộc\n" + "\n".join(dep_lines[:6]))

    focus = list(task.get("owns", [])) + list(task.get("new", []))
    query = f"{task.get('name', '')} {task.get('work', '')} {' '.join(focus)}"
    hits = mem.search(query, top=4, focus_files=focus)
    dep_topics = {f"task:{d}" for d in (deps or task.get("deps", []))}
    hit_lines = [
        f"- [{h['kind']}] **{h['title'][:70]}**: {h['body'][:130]}"
        for h in hits
        if h["topic"] not in dep_topics
    ][:4]
    if hit_lines:
        sections.append("### Bộ nhớ liên quan (Hybrid Search — cần thêm gọi `run mem search \"...\"`)\n" + "\n".join(hit_lines))

    rmap = scan_repo_map(root, focus, max_chars=600)
    if rmap:
        sections.append("### Bản đồ file thật liên quan\n" + rmap)

    scratch = read_scratchpad(harness_dir, task["id"], max_lines=15)
    if scratch:
        sections.append("### Ghi chú lượt trước (scratchpad)\n" + scratch[:600])

    combined = "\n\n".join(sections)
    if len(combined) > budget_chars:
        combined = combined[: budget_chars - 20].rstrip() + "\n...(cắt theo trần token)"
    return combined or "(chưa có — dùng `run mem search` nếu cần tra cứu lịch sử dự án)"
