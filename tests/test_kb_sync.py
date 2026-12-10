import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

from app import kb_sync, knowledge


class FakeContent:
    def __init__(self, data: bytes):
        self.decoded_content = data
        self.sha = "abc"


class FakeRepo:
    def __init__(self):
        self.default_branch = "main"
        self.branches = {"main"}
        self.files = {}
        self.created_refs = []

    def get_branch(self, name):
        if name not in self.branches:
            raise LookupError(name)
        return SimpleNamespace(commit=SimpleNamespace(sha="main-sha"))

    def create_git_ref(self, ref, sha):
        self.created_refs.append(ref)
        self.branches.add(ref.split("/")[-1])

    def get_contents(self, path, ref=None):
        if path not in self.files:
            raise LookupError(path)
        return FakeContent(self.files[path].encode("utf-8"))

    def create_file(self, path, message, content, branch=None):
        self.files[path] = content
        return SimpleNamespace(commit=SimpleNamespace(sha="c1"))

    def update_file(self, path, message, content, sha, branch=None):
        self.files[path] = content
        return SimpleNamespace(commit=SimpleNamespace(sha="c2"))


class TestKbSync(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"MATIN_KB_PATH": os.path.join(self.tmp.name, "kb.db")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_push_creates_branch_and_file(self):
        knowledge.add_knowledge({"title": "FastAPI", "summary": "framework", "source_url": "https://fastapi.tiangolo.com/"})
        repo = FakeRepo()
        self.assertTrue(kb_sync.push(repo))
        self.assertIn("refs/heads/kb-data", repo.created_refs)
        self.assertIn("FastAPI", repo.files["knowledge.json"])
        self.assertTrue(kb_sync.push(repo))

    def test_pull_imports_missing_entries(self):
        repo = FakeRepo()
        repo.branches.add("kb-data")
        repo.files["knowledge.json"] = (
            '{"version": 1, "knowledge": [{"title": "OWASP", "category": "Безопасность", '
            '"summary": "top 10", "source_url": "https://owasp.org/", "status": "изучено"}], '
            '"practice": [{"task": "Проверь заголовки безопасности", "status": "запланировано", '
            '"created_at": "2026-12-01T00:00:00+00:00"}]}'
        )
        imported = kb_sync.pull(repo)
        self.assertEqual(imported, 1)
        self.assertEqual(knowledge.stats()["knowledge"], 1)
        self.assertEqual(knowledge.stats()["practice"], 1)
        self.assertEqual(kb_sync.pull(repo), 0)

    def test_pull_handles_missing_file(self):
        repo = FakeRepo()
        self.assertEqual(kb_sync.pull(repo), 0)


if __name__ == "__main__":
    unittest.main()
