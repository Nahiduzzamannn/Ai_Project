"""Search queries and stored passages must be marked differently for the E5 model."""

import unittest
from unittest.mock import patch

import numpy as np

from app.services import embedding_service


class FakeModel:
    def __init__(self):
        self.seen = []

    def embed(self, texts, batch_size):
        self.seen += texts
        return [np.zeros(384) for _ in texts]


class EmbeddingRoleTests(unittest.TestCase):
    def test_query_and_passage_prefixes(self):
        model = FakeModel()
        with patch.object(embedding_service, "_model", return_value=model), \
             patch.object(embedding_service.settings, "EMBEDDING_MODEL", embedding_service.E5_SMALL):
            embedding_service.generate_embedding("প্রশ্ন")
            embedding_service.generate_embeddings(["অধ্যায়"])
            self.assertEqual(embedding_service.generate_embedding("  "), [])
        self.assertEqual(model.seen, ["query: প্রশ্ন", "passage: অধ্যায়"])


if __name__ == "__main__":
    unittest.main()
