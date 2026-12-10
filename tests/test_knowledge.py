import os
import tempfile
import unittest
from unittest import mock

from app import knowledge


class TestKnowledgeBase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"MATIN_KB_PATH": os.path.join(self.tmp.name, "kb.db")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_add_search_and_stats(self):
        entry_id = knowledge.add_knowledge(
            {
                "title": "aiogram 3 middleware",
                "category": "aiogram",
                "summary": "Middleware обрабатывает апдейты до хендлеров.",
                "source_url": "https://docs.aiogram.dev/",
                "status": "изучено",
            }
        )
        self.assertGreater(entry_id, 0)
        found = knowledge.search_knowledge("middleware")
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["title"], "aiogram 3 middleware")
        self.assertEqual(knowledge.stats()["knowledge"], 1)

    def test_duplicate_ignored(self):
        entry = {
            "title": "FastAPI lifespan",
            "summary": "Контекстный менеджер запуска и остановки.",
            "source_url": "https://fastapi.tiangolo.com/",
        }
        first = knowledge.add_knowledge(entry)
        second = knowledge.add_knowledge(entry)
        self.assertEqual(first, second)
        self.assertEqual(knowledge.stats()["knowledge"], 1)

    def test_meta_roundtrip(self):
        self.assertEqual(knowledge.get_meta("missing", "none"), "none")
        knowledge.set_meta("last_daily_run", "2026-12-10T00:00:00+00:00")
        self.assertIn("2026-12-10", knowledge.get_meta("last_daily_run"))

    def test_practice_dedup_marker(self):
        entry_id = knowledge.add_knowledge({"title": "pytest fixtures", "summary": "fixtures"})
        knowledge.add_practice(entry_id, "Напиши тест с fixture")
        self.assertTrue(knowledge.has_practice(entry_id))
        self.assertEqual(knowledge.stats()["practice"], 1)


if __name__ == "__main__":
    unittest.main()
