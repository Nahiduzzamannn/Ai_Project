"""Uploaded files in a folder or in an S3-compatible bucket (Cloudflare R2), with a fake bucket."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from botocore.exceptions import ClientError
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.models.ocr_import import OcrImport
from app.services import storage
from app.services.content import MissingImage, fit_image, store_image


REAL_CLIENT = storage._client


class FakeBucket:
    """Just the few S3 calls storage.py makes."""

    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body):
        self.objects[Key] = Body

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(self.objects[Key])}

    def head_object(self, Bucket, Key):
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)


def use_folders(case):
    """Point the three folders at temporary ones; returns their parent."""
    temp = tempfile.TemporaryDirectory()
    case.addCleanup(temp.cleanup)
    for setting, name in (("PDF_DIR", "pdf"), ("OCR_UPLOAD_DIR", "ocr"), ("MEDIA_DIR", "media")):
        patcher = patch.object(settings, setting, str(Path(temp.name) / name))
        patcher.start()
        case.addCleanup(patcher.stop)
    return Path(temp.name)


def use_bucket(case) -> FakeBucket:
    bucket = FakeBucket()
    for patcher in (patch.object(settings, "STORAGE", "r2"), patch.object(settings, "R2_BUCKET", "b"),
                    patch.object(storage, "_client", return_value=bucket)):
        patcher.start()
        case.addCleanup(patcher.stop)
    return bucket


class FolderTests(unittest.TestCase):
    def setUp(self):
        self.root = use_folders(self)

    def test_save_read_delete(self):
        storage.save("ocr", "a.png", b"data")
        self.assertEqual((self.root / "ocr" / "a.png").read_bytes(), b"data")
        self.assertEqual((storage.read("ocr", "a.png"), storage.exists("ocr", "a.png")), (b"data", True))
        storage.delete("ocr", "a.png")
        storage.delete("ocr", "a.png")  # already gone is fine
        self.assertFalse(storage.exists("ocr", "a.png"))
        with self.assertRaises(FileNotFoundError):
            storage.read("ocr", "a.png")
        with self.assertRaises(FileNotFoundError), storage.local_file("ocr", "a.png"):
            pass

    def test_old_stored_paths_and_odd_names_resolve_inside_the_folder(self):
        storage.save("pdf", "book.pdf", b"x")
        self.assertEqual(storage.read("pdf", "uploaded_pdfs/book.pdf"), b"x")
        self.assertEqual(storage.read("pdf", "/somewhere/else/book.pdf"), b"x")
        self.assertFalse(storage.exists("ocr", "../pdf/book.pdf"))  # `..` cannot reach another folder

    def test_local_file_is_the_stored_file_itself(self):
        storage.save("pdf", "book.pdf", b"x")
        with storage.local_file("pdf", "book.pdf") as path:
            self.assertEqual(path, self.root / "pdf" / "book.pdf")
        self.assertTrue(path.exists())

    def test_unknown_storage_is_refused(self):
        with patch.object(settings, "STORAGE", "dropbox"), self.assertRaises(RuntimeError):
            storage.exists("pdf", "a.pdf")


class BucketTests(unittest.TestCase):
    def setUp(self):
        self.root = use_folders(self)
        self.bucket = use_bucket(self)

    def test_files_go_to_the_bucket_under_their_kind(self):
        storage.save("media", "a.png", b"data")
        self.assertEqual(self.bucket.objects, {"media/a.png": b"data"})
        self.assertFalse((self.root / "media").exists())
        self.assertEqual((storage.read("media", "a.png"), storage.exists("media", "a.png")), (b"data", True))
        storage.delete("media", "a.png")
        storage.delete("media", "a.png")
        self.assertEqual((storage.exists("media", "a.png"), self.bucket.objects), (False, {}))
        with self.assertRaises(FileNotFoundError):
            storage.read("media", "a.png")

    def test_local_file_is_a_temporary_copy_with_the_same_suffix(self):
        storage.save("ocr", "scan.pdf", b"%PDF")
        with storage.local_file("ocr", "ocr/scan.pdf") as path:
            self.assertEqual((path.name, path.read_bytes()), ("scan.pdf", b"%PDF"))
        self.assertFalse(path.exists())
        with self.assertRaises(FileNotFoundError), storage.local_file("ocr", "nope.pdf"):
            pass

    def test_other_errors_are_not_hidden(self):
        denied = ClientError({"Error": {"Code": "AccessDenied"}}, "GetObject")
        with patch.object(self.bucket, "get_object", side_effect=denied), self.assertRaises(ClientError):
            storage.read("ocr", "a.png")

    def test_pictures_work_from_the_bucket(self):
        buffer = io.BytesIO()
        Image.new("RGB", (40, 20), "red").save(buffer, format="PNG")
        name = store_image(buffer.getvalue())
        self.assertIn(f"media/{name}", self.bucket.objects)
        picture, width, height = fit_image(name, 500)
        self.assertEqual(Image.open(picture).size, (40, 20))
        self.assertEqual((width, height), (20, 10))
        with self.assertRaises(MissingImage):
            fit_image("0" * 32 + ".png", 500)

    def test_incomplete_settings_are_explained(self):
        with patch.object(settings, "R2_ACCOUNT_ID", None), self.assertRaises(RuntimeError) as caught:
            REAL_CLIENT.__wrapped__()  # the cached function without its cache
        self.assertIn("R2_ACCOUNT_ID", str(caught.exception))


class BucketApiTests(unittest.TestCase):
    def setUp(self):
        from app.core.deps import get_db
        from app.main import app

        use_folders(self)
        self.bucket = use_bucket(self)
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        OcrImport.__table__.create(engine)
        self.sessions = sessionmaker(bind=engine)

        def override():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override
        self.addCleanup(app.dependency_overrides.pop, get_db, None)
        self.addCleanup(engine.dispose)
        self.client = TestClient(app)

    def test_scan_upload_page_file_and_delete(self):
        buffer = io.BytesIO()
        Image.new("RGB", (80, 40), "blue").save(buffer, format="PNG")
        res = self.client.post("/api/v1/ocr/imports", data={"subject": "x"},
                               files={"file": ("p.png", buffer.getvalue(), "image/png")})
        self.assertEqual(res.status_code, 202, res.text)
        (key,) = self.bucket.objects
        self.assertTrue(key.startswith("ocr/") and key.endswith(".png"))
        base = f"/api/v1/ocr/imports/{res.json()['id']}"
        self.assertEqual(self.client.get(f"{base}/file").content, buffer.getvalue())
        self.assertEqual(self.client.get(f"{base}/pages/1").headers["content-type"], "image/jpeg")
        self.assertEqual(self.client.get(f"{base}/pages/2").status_code, 404)
        crop = self.client.post(f"{base}/pages/1/crop", json={"x0": 0, "y0": 0, "x1": 1, "y1": 1})
        self.assertEqual(self.client.get(f"/api/v1/media/{crop.json()['name']}").status_code, 200)
        self.assertEqual(self.client.get(f"/api/v1/media/{'0' * 32}.png").status_code, 404)
        self.assertEqual(self.client.delete(base).status_code, 200)
        self.assertEqual(list(self.bucket.objects), [f"media/{crop.json()['name']}"])


if __name__ == "__main__":
    unittest.main()
