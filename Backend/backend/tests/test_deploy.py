"""Settings a small server needs: allowed frontend addresses, no embedding model, scan worker in the API."""

import io
import threading
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.services import embedding_service
from tests.test_storage import use_folders

API = "/api/v1"


class DeploySettingsTests(unittest.TestCase):
    def test_cors_origins_are_read_from_the_setting(self):
        with patch.object(settings, "CORS_ORIGINS", " https://a.pages.dev/ , http://localhost:5173,, "):
            self.assertEqual(settings.cors_origins, ["https://a.pages.dev", "http://localhost:5173"])
        res = TestClient(app).options(f"{API}/health", headers={
            "Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"})
        self.assertEqual(res.headers.get("access-control-allow-origin"), "http://localhost:5173")
        res = TestClient(app).options(f"{API}/health", headers={
            "Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
        self.assertNotIn("access-control-allow-origin", res.headers)

    def test_scan_worker_starts_with_the_api_only_when_asked(self):
        started = threading.Event()
        with patch("app.workers.ocr_worker.run", side_effect=started.set) as run:
            with patch.object(settings, "RUN_OCR_WORKER", False), TestClient(app):
                pass
            self.assertFalse(run.called)
            with patch.object(settings, "RUN_OCR_WORKER", True), TestClient(app):
                self.assertTrue(started.wait(5))


class EmbeddingsOffTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        for patcher in (patch.object(settings, "ENABLE_EMBEDDINGS", False),
                        patch.object(embedding_service, "_model", side_effect=AssertionError("model loaded"))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_nothing_is_embedded_and_nothing_is_loaded(self):
        with self.assertRaises(embedding_service.EmbeddingsDisabled):
            embedding_service.generate_embedding("hello")
        with self.assertRaises(embedding_service.EmbeddingsDisabled):
            embedding_service.generate_embeddings(["hello"])

    def test_health_says_so_and_the_endpoints_answer_503(self):
        self.assertIs(self.client.get(f"{API}/health").json()["embeddings"], False)
        res = self.client.post(f"{API}/chat", json={"messages": [{"role": "user", "content": "hi"}]})
        self.assertEqual(res.status_code, 503, res.text)
        self.assertIn("turned off", res.json()["detail"])
        self.assertEqual(self.client.get(f"{API}/documents/search", params={"q": "hello"}).status_code, 503)

    def test_a_pdf_upload_is_refused_before_it_is_stored(self):
        root = use_folders(self)
        res = self.client.post(f"{API}/documents/upload", files={"file": ("b.pdf", io.BytesIO(b"%PDF"), "application/pdf")})
        self.assertEqual(res.status_code, 503)
        self.assertFalse((root / "pdf").exists())


if __name__ == "__main__":
    unittest.main()
