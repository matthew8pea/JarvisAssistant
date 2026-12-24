import tempfile
import unittest
from pathlib import Path

from core.memory_store import MemoryStore


class MemoryStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = MemoryStore(Path(self.temp.name))

    def tearDown(self):
        self.temp.cleanup()

    def test_save_deduplicate_and_list(self):
        first = self.store.remember("The user prefers concise answers.")
        second = self.store.remember("  THE USER PREFERS CONCISE ANSWERS. ")
        self.assertIn("Saved as memory item", first)
        self.assertIn("already have", second)
        self.assertEqual(len(self.store.list_facts()), 1)

    def test_search_context_and_forget_by_id(self):
        result = self.store.remember("The project uses Ollama with llama3.2.")
        memory_id = int(result.rsplit(" ", 1)[-1].rstrip("."))
        self.assertTrue(self.store.search("Ollama model"))
        self.assertIn("llama3.2", self.store.context_for("Ollama"))
        self.assertIn("Forgot", self.store.forget(str(memory_id)))
        self.assertEqual(self.store.list_facts(), [])

    def test_ambiguous_forget_does_not_delete(self):
        self.store.remember("The user's favorite color is blue.")
        self.store.remember("The user's favorite game is blue-themed.")
        message = self.store.forget("blue")
        self.assertIn("Several saved memories", message)
        self.assertEqual(len(self.store.list_facts()), 2)


if __name__ == "__main__":
    unittest.main()
