"""Phase 2 tests: Hybrid FTS5 + Vector Memory, auto-supersede, repo_map, and strict token budget."""
import json
import os
import unittest

from tests.support import Project
from dsl import T as Task
import memory
import rules


def _mock_semantic_embedder(texts):
    """Deterministic toy embedder mapping concepts to 3D unit vectors with zero keyword overlap."""
    out = []
    for text in texts:
        low = text.lower()
        v_net = 1.0 if any(w in low for w in ("photon", "scene", "kết nối", "disconnect", "room")) else 0.0
        v_auth = 1.0 if any(w in low for w in ("jwt", "token", "login", "đăng nhập", "session")) else 0.0
        v_db = 1.0 if any(w in low for w in ("sqlite", "migration", "schema", "bảng")) else 0.0
        out.append([v_net, v_auth, v_db])
    return out


class HybridMemoryTests(unittest.TestCase):
    def setUp(self):
        self.p = Project(cfg={"project_name": "MemTest", "reviewer": "Bill", "memory": {"embedder": "none"}})
        self.p.run("init")
        self.p.commit("state")

    def tearDown(self):
        self.p.close()

    def test_fts5_finds_exact_symbol_without_vector_backend(self):
        store = memory.MemoryStore(self.p.harness, {"memory": {"embedder": "none"}})
        store.add("decision", "hp-player", "UpdatePlayerHP clamps to 0..max", "Always clamp HP in UpdatePlayerHP", files=["src/player.py"])
        store.add("decision", "hp-enemy", "UpdateEnemyHP drops loot", "Enemy death drops loot in UpdateEnemyHP", files=["src/enemy.py"])

        hits = store.search("UpdatePlayerHP", top=2)
        self.assertTrue(hits)
        self.assertEqual("hp-player", hits[0]["topic"])

    def test_hybrid_vector_finds_semantic_match_with_zero_shared_keywords(self):
        store = memory.MemoryStore(self.p.harness, embedder=_mock_semantic_embedder)
        store.add("pitfall", "net-1", "Photon room drop on scene load", "Disconnects if DontDestroyOnLoad missing", tags=["network"])
        store.add("pitfall", "auth-1", "JWT expiry mismatch", "Use UTC timestamps for login tokens", tags=["auth"])

        hits = store.search("sửa lỗi mất kết nối khi đổi cảnh", top=2)
        self.assertTrue(hits)
        self.assertEqual("net-1", hits[0]["topic"])

    def test_auto_supersede_by_topic_and_file_invalidation(self):
        store = memory.MemoryStore(self.p.harness, embedder=_mock_semantic_embedder)
        store.add("decision", "api:foo", "foo(a) v1", "Old signature foo(a) takes 1 arg", files=["src/foo.py"])
        store.add("decision", "api:foo", "foo(a, b) v2", "New signature foo(a, b) takes 2 args", files=["src/foo.py"])

        hits = store.search("foo signature", top=5)
        titles = [h["title"] for h in hits]
        self.assertIn("foo(a, b) v2", titles)
        self.assertNotIn("foo(a) v1", titles)
        self.assertEqual(1, store.stats()["superseded"])

        # File invalidation marks stale summaries/decisions on modified files
        invalidated = store.invalidate_files(["src/foo.py"])
        self.assertEqual(1, invalidated)
        self.assertEqual([], store.search("foo signature", top=5))

    def test_token_budget_stays_strictly_bounded_at_100_tasks_and_100_pitfalls(self):
        store = memory.MemoryStore(self.p.harness, {"memory": {"embedder": "none"}})
        self.p.write("harness/memory/core.md", "\n".join(f"- Core invariant line {i} with extra text" for i in range(60)))
        for i in range(100):
            store.add("summary", f"task:T-A-{i:03d}", f"T-A-{i:03d}: module {i}", f"Implemented feature {i} in src/mod_{i}.py with full validation", files=[f"src/mod_{i}.py"])
            store.add("pitfall", f"pit:{i}", f"Pitfall {i}", f"Avoid bug pattern {i} when editing src/mod_{i}.py", files=[f"src/mod_{i}.py"])

        self.p.write("src/mod_50.py", "class AuthService:\n    def verify_token(self, tok):\n        return True\n")
        task = Task("T-A-101", "Update mod 50", "A", 2, "S", deps=["T-A-050"], owns=["src/mod_50.py"], work="Update verify_token", criteria=[])
        bundle = memory.build_task_memory_bundle(self.p.root, self.p.harness, {}, task, store=store, max_tokens=850)

        self.assertLessEqual(memory.estimate_tokens(bundle), 900)
        self.assertIn("T-A-050", bundle)
        self.assertIn("AuthService", bundle)
        self.assertIn("verify_token", bundle)

    def test_migrate_lessons_and_cli_mem_commands(self):
        rules.add(self.p.harness, "T-A-01", "C-SCOPE", "scope", "edited stray file", "forgot owns", "check owns first")
        rules.add(self.p.harness, "T-A-01", "C-CMD", "compile", "old issue", "fixed", "(giải quyết ở T-A-01)")

        code, out = self.p.run("mem", "migrate-lessons")
        self.assertEqual(0, code, out)
        self.assertIn("đã nhập 1 bài học", out)

        code, out = self.p.run("mem", "search", "stray file", "--json")
        self.assertEqual(0, code, out)
        hits = json.loads(out)
        self.assertEqual(1, len(hits))
        self.assertIn("check owns first", hits[0]["body"])

        code, out = self.p.run("mem", "add", "--kind", "decision", "--topic", "db:engine", "--title", "Use SQLite", "--body", "Local SQLite only")
        self.assertEqual(0, code, out)
        code, out = self.p.run("mem", "stats", "--json")
        self.assertEqual(0, code, out)
        self.assertEqual(2, json.loads(out)["active_total"])

    def test_finish_automatically_records_task_summary_in_memory(self):
        self.assertEqual(0, self.p.run("start", "T-A-01")[0])
        self.p.write("docs/one.md", "hello\n")
        self.p.write("harness/results/T-A-01.md", "## Đã làm\nViết tài liệu onboarding\n## Kiểm tra\nx\n## Lệch\nkhông\n## Chưa xong\nkhông\n")
        self.assertEqual(0, self.p.run("post", "T-A-01")[0])
        self.assertEqual(0, self.p.run("finish", "T-A-01", "xong")[0])

        store = memory.MemoryStore(self.p.harness, {"memory": {"embedder": "none"}})
        entry = store.get_by_topic("task:T-A-01")
        self.assertIsNotNone(entry)
        self.assertIn("onboarding", entry["body"])


if __name__ == "__main__":
    unittest.main()
