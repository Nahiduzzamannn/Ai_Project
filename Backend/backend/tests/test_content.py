"""Pictures and tables inside questions: parsing, upload, PDF and Word."""

import io
import tempfile
import unittest
from unittest.mock import patch

import fitz
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import settings
from app.services import paper_service
from app.services.content import MissingImage, add_word_content, split_blocks, store_image, strip_images


def png(size=(400, 200), mode="RGB", color="red"):
    buffer = io.BytesIO()
    Image.new(mode, size, color).save(buffer, format="PNG")
    return buffer.getvalue()


class ParserTests(unittest.TestCase):
    def test_text_table_and_picture(self):
        name = "a" * 32 + ".png"
        text = f"সারণি দেখো:\n| পরীক্ষা | $|x|$ |\n|---|---|\n| SSC | 1250 |\n| HSC |\n![](media:{name}) নির্ণয় করো।"
        self.assertEqual(split_blocks(text), [
            ("text", "সারণি দেখো:"),
            ("table", [["পরীক্ষা", "$|x|$"], ["SSC", "1250"], ["HSC", ""]]),
            ("image", name),
            ("text", "নির্ণয় করো।"),
        ])
        self.assertNotIn("media:", strip_images(text))

    def test_pipes_that_are_not_a_table(self):
        for text in ("|x| = 5 হলে x কত?", "|a|\nশুধু লেখা", "![x](media:../../.env)"):
            self.assertEqual(split_blocks(text), [("text", text)])


class MediaTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(settings, "MEDIA_DIR", folder.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_upload_and_serve(self):
        from app.main import app

        client = TestClient(app)
        res = client.post("/api/v1/media", files={"file": ("t.png", png(mode="RGBA", color=(0, 0, 0, 0)), "image/png")})
        self.assertEqual(res.status_code, 201)
        served = client.get(f"/api/v1/media/{res.json()['name']}")
        self.assertEqual(Image.open(io.BytesIO(served.content)).getpixel((0, 0)), (255, 255, 255))
        for bad in (b"not an image", b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 1 1\n", b""):
            self.assertEqual(client.post("/api/v1/media", files={"file": ("x.png", bad)}).status_code, 400)
        for name in ("..%2F..%2F.env", "a.png", "b" * 32 + ".png"):
            self.assertEqual(client.get(f"/api/v1/media/{name}").status_code, 404)

    def test_pdf_and_word_draw_pictures_and_tables(self):
        picture = f"![](media:{store_image(png((3000, 1000)))})"
        table = "| পরীক্ষা | পাস |\n|---|---|\n| SSC | 1100 |\n| $\\frac{1}{2}$ | " + picture + " |"
        text = f"{table}\nনিচের চিত্রটি দেখো:\n{picture}"
        question = {"id": 1, "qtype": "mcq", "text": text, "marks": 1.0, "answer": table,
                    "options": [picture, table, "৩", "৪"]}

        pdf = paper_service.render_pdf(paper_service.build_sets([question], 1, False, False, 1), "Test")
        with fitz.open(stream=pdf, filetype="pdf") as document:
            content = "".join(page.get_text() for page in document)
            self.assertIn("1100", content)
            self.assertNotIn("media:", content)
            self.assertNotIn("---", content)
            text_left = 18 / 25.4 * 72 + 6  # page margin + frame padding
            for page in document:
                for info in page.get_image_info():
                    self.assertGreaterEqual(info["bbox"][0], text_left - 1)
                    self.assertLessEqual(info["bbox"][2], page.rect.width - text_left + 1)
            # Question tables stay inside the text column; only they draw vertical lines
            grid = [d["rect"] for page in document for d in page.get_drawings() if d["rect"].height > 1]
            self.assertTrue(grid)
            self.assertGreaterEqual(min(r.x0 for r in grid), text_left - 1)
            self.assertLessEqual(max(r.x1 for r in grid), document[0].rect.width - text_left + 1)

        word = Document()
        add_word_content(word, text, "1. ")
        self.assertEqual(word.paragraphs[0].text, "1. ")
        self.assertEqual(word.tables[0].cell(1, 1).text, "1100")
        self.assertEqual(len(word.inline_shapes), 3)  # in the cell, below the text, and the formula

    def test_missing_picture_is_reported(self):
        with self.assertRaises(MissingImage):
            add_word_content(Document(), "![](media:" + "c" * 32 + ".png)")


if __name__ == "__main__":
    unittest.main()
