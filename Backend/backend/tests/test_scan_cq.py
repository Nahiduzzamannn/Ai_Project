"""Scanning creative questions, cutting figures out of pages and repairing formulas."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.models.ocr_import import OcrImport
from app.models.question import Question
from app.services import ocr_service
from app.services.content import IMAGE, repair_tables, split_blocks, wrap_bare_latex


def temp_media(case):
    folder = tempfile.TemporaryDirectory()
    case.addCleanup(folder.cleanup)
    patcher = patch.object(settings, "MEDIA_DIR", folder.name)
    patcher.start()
    case.addCleanup(patcher.stop)
    return Path(folder.name)


class FormulaRepairTests(unittest.TestCase):
    def test_bare_latex_gets_dollar_signs(self):
        for raw, fixed in (
            (r"\Delta BEC এর পরিসীমা কত?", r"$\Delta BEC$ এর পরিসীমা কত?"),
            (r"\frac{1}{2\sqrt{2}}", r"$\frac{1}{2\sqrt{2}}$"),
            (r"উপরের চিত্রে, \tan\theta, \cot\theta এর মান", r"উপরের চিত্রে, $\tan\theta, \cot\theta$ এর মান"),
            (r"If \theta = 30^\circ then", r"If $\theta = 30^\circ$ then"),
            ("i. \\sin\\theta = 1\nii. x", "i. $\\sin\\theta = 1$\nii. x"),
            (r"A = \{x \in N : x < 6\}", r"$A = \{x \in N : x < 6\}$"),
            (r"$x^2$ এবং \sqrt{x}.", r"$x^2$ এবং $\sqrt{x}$."),
        ):
            self.assertEqual(wrap_bare_latex(raw), fixed)

    def test_table_without_separator_line_is_repaired(self):
        raw = "সারণি:\n| শ্রেণি | $31-40$ | \\theta |\n| গণসংখ্যা | 4 | 6 |"
        (_, table) = split_blocks(wrap_bare_latex(repair_tables(raw)))
        self.assertEqual(table, ("table", [["শ্রেণি", "$31-40$", r"$\theta$"], ["গণসংখ্যা", "4", "6"]]))
        for text in ("| a | b |\n|---|---|\n| 1 | 2 |", "|x| = 5\n|y| = 2", "| একটাই সারি | x |"):
            self.assertEqual(repair_tables(text), text)

    def test_good_or_doubtful_text_is_left_alone(self):
        picture = "![](media:" + "a" * 32 + ".png)"
        for text in (r"$\frac{1}{2}$", r"ভাঙা $\frac{1}", "কোনো ফর্মুলা নেই (ক)", picture, "x^2 = 4"):
            self.assertEqual(wrap_bare_latex(text), text)


class ScanCqTests(unittest.TestCase):
    def setUp(self):
        self.media = temp_media(self)
        self.image = Image.new("RGB", (1000, 1000), "white")

    def scan(self, reply, number=1, mode="cq"):
        with patch.object(ocr_service, "_gemini_vision_extract", return_value=reply) as gemini, \
             patch.object(type(settings), "gemini_api_keys", property(lambda self: ["key"])):
            page = ocr_service.recognize_page(number, self.image, mode=mode)
        return page, gemini.call_args.kwargs["prompt"]

    def test_each_mode_sends_its_own_prompt(self):
        _, cq_prompt = self.scan({"questions": []})
        _, general_prompt = self.scan({"questions": []}, mode="general")
        self.assertIs(cq_prompt, ocr_service.GEMINI_CQ_PROMPT)
        self.assertIs(general_prompt, ocr_service.GEMINI_SYSTEM_PROMPT)
        for prompt in (cq_prompt, general_prompt):
            self.assertIn("[[figure:N]]", prompt)

    def test_creative_question_with_figure_and_missing_marks(self):
        page, _ = self.scan({
            "questions": [{"stimulus": "চিত্রটি দেখো:\n[[figure:1]]\n[[figure:7]]",
                           "parts": [{"label": "(ক)", "text": r"\angle A কত?", "marks": "২"},
                                     {"label": "", "text": "প্রমাণ করো [[figure:1]]", "marks": None},
                                     {"label": "গ", "text": "নির্ণয় করো", "marks": None}]}],
            "figures": [{"id": 1, "box_2d": [100, 100, 300, 500]}, {"id": 2, "box_2d": [0, 0, 10, 10]}],
        })
        question = ocr_service.split_questions([page])[0]
        names = IMAGE.findall(question["text"] + question["parts"][1]["text"])
        self.assertEqual(len(names), 2)
        self.assertEqual(names[0], names[1])  # a shared figure is cut once
        width, height = Image.open(self.media / names[0]).size
        self.assertEqual((width, height), (440, 224))  # the box plus a margin for clipped labels
        self.assertIn("[চিত্র]", question["text"])  # figure 7 has no box
        self.assertEqual(page["unplaced_figures"], 1)
        self.assertEqual([p["label"] for p in question["parts"]], ["ক", "খ", "গ"])
        self.assertEqual([p["marks"] for p in question["parts"]], [2, 4, 4])
        self.assertTrue(question["marks_guessed"])
        self.assertEqual(question["parts"][0]["text"], r"$\angle A$ কত?")

    def test_several_boxes_for_one_figure_are_covered_together(self):
        page, _ = self.scan({"questions": [{"stimulus": "[[figure:1]]", "parts": []}],
                             "figures": [{"id": 1, "box_2d": [[100, 100, 200, 200], [150, 300, 300, 500]]}]})
        (name,) = IMAGE.findall(page["questions"][0]["text"])
        self.assertEqual(Image.open(self.media / name).size, (440, 224))

    def test_bad_boxes_do_not_break_the_page(self):
        for box in (None, [1, 2], ["a", 0, 1, 1], [500, 500, 100, 100], [[1, 2], [3, 4]]):
            page, _ = self.scan({"questions": [{"stimulus": "[[figure:1]]", "parts": []}],
                                 "figures": [{"id": 1, "box_2d": box}]})
            self.assertEqual((page["method"], page["questions"][0]["text"]), ("gemini_vision", "[চিত্র]"))

    def test_question_split_over_two_pages_is_joined(self):
        part = lambda label, marks: {"label": label, "text": label, "marks": marks, "answer": None}
        pages = [
            {"page": 1, "method": "gemini_vision", "text": "", "questions": [
                {"qtype": "cq", "text": "উদ্দীপক", "parts": [part("ক", 1), part("খ", 2)]}]},
            {"page": 2, "method": "gemini_vision", "text": "", "questions": [
                {"qtype": "cq", "text": "", "parts": [part("গ", 3), part("ঘ", 4)]},
                {"qtype": "cq", "text": "পরেরটি", "parts": [part("ক", None), part("খ", None)]}]},
        ]
        first, second = ocr_service.split_questions(pages)
        self.assertEqual(([p["label"] for p in first["parts"]], first["marks"]), (["ক", "খ", "গ", "ঘ"], 10))
        self.assertEqual([p["marks"] for p in second["parts"]], [None, None])  # no usual marks for two parts
        self.assertEqual(len(pages[0]["questions"][0]["parts"]), 2)  # the saved page is untouched

    def test_bengali_four_read_as_eight_is_repaired_only_when_unambiguous(self):
        def finished(*marks):
            parts = [{"label": "", "text": "x", "marks": m, "answer": None} for m in marks]
            return ocr_service.split_questions([{"page": 1, "method": "gemini_vision", "questions": [
                {"qtype": "cq", "text": "s", "parts": parts}]}])[0]

        fixed = finished(2, 8, 8)
        self.assertEqual(([p["marks"] for p in fixed["parts"]], fixed["marks"], fixed["marks_fixed"]), ([2, 4, 4], 10, True))
        for marks in ((2, 2, 8), (8, 8), (1, 2, 3, 4)):
            question = finished(*marks)
            self.assertEqual([p["marks"] for p in question["parts"]], list(marks))
            self.assertNotIn("marks_fixed", question)

    def test_tesseract_text_becomes_one_draft_to_split_by_hand(self):
        pages = [{"page": 1, "method": "tesseract", "mode": "cq", "text": "১. উদ্দীপক\nক) প্রশ্ন"}]
        (draft,) = ocr_service.split_questions(pages)
        self.assertEqual((draft["qtype"], draft["parts"]), ("cq", []))


class ScanCqApiTests(unittest.TestCase):
    def setUp(self):
        from app.core.deps import get_db
        from app.main import app

        self.media = temp_media(self)
        uploads = tempfile.TemporaryDirectory()
        self.addCleanup(uploads.cleanup)
        patcher = patch("app.api.v1.ocr.UPLOAD_DIR", Path(uploads.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        OcrImport.__table__.create(engine)
        Question.__table__.create(engine)
        sessions = sessionmaker(bind=engine)

        def override():
            with sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override
        self.addCleanup(app.dependency_overrides.pop, get_db, None)
        self.addCleanup(engine.dispose)
        self.sessions = sessions
        self.client = TestClient(app)

    def upload(self, **data):
        buffer = io.BytesIO()
        Image.new("RGB", (800, 400), "red").save(buffer, format="PNG")
        return self.client.post("/api/v1/ocr/imports", data={"subject": "গণিত", **data},
                                files={"file": ("p.png", buffer.getvalue(), "image/png")})

    def test_mode_is_stored_and_checked(self):
        self.assertEqual(self.upload().json()["mode"], "general")
        self.assertEqual(self.upload(mode="cq").json()["mode"], "cq")
        self.assertEqual(self.upload(mode="essay").status_code, 400)

    def test_cut_a_picture_by_hand_and_save_the_question(self):
        base = f"/api/v1/ocr/imports/{self.upload(mode='cq').json()['id']}"
        self.assertEqual(self.client.get(f"{base}/pages/1").headers["content-type"], "image/jpeg")
        self.assertEqual(self.client.get(f"{base}/pages/2").status_code, 404)
        res = self.client.post(f"{base}/pages/1/crop", json={"x0": 0, "y0": 0, "x1": 0.5, "y1": 0.5})
        self.assertEqual(res.status_code, 201)
        self.assertEqual(Image.open(self.media / res.json()["name"]).size, (400, 200))
        for box, status in (({"x0": 0.5, "y0": 0, "x1": 0.5, "y1": 1}, 400), ({"x0": -1, "y0": 0, "x1": 1, "y1": 1}, 422)):
            self.assertEqual(self.client.post(f"{base}/pages/1/crop", json=box).status_code, status)
        with self.sessions.begin() as db:
            db.get(OcrImport, 1).status = "completed"
        question = {"qtype": "cq", "text": "উদ্দীপক", "parts": [{"text": "ক", "marks": 2}, {"text": "খ", "marks": 4}]}
        saved = self.client.post(f"{base}/questions", json={"questions": [question]})
        self.assertEqual((saved.status_code, saved.json()[0]["marks"]), (200, 6), saved.text)


if __name__ == "__main__":
    unittest.main()
