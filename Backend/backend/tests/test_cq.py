"""Creative questions (সৃজনশীল): validation, question paper and Word draft."""

import io
import unittest

import fitz
from docx import Document
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.models.question import Question
from app.schemas.question import QuestionCreate
from app.services import paper_service, search_service


def cq(marks=(2, 4, 4), **extra):
    parts = [{"text": f"অংশ {i} নির্ণয় করো", "marks": m, "answer": f"ANSWER{i}"} for i, m in enumerate(marks)]
    return {"qtype": "cq", "text": "উদ্দীপক:\n| x | y |\n|---|---|\n| 1 | 2 |", "parts": parts, **extra}


class SchemaTests(unittest.TestCase):
    def test_labels_and_marks_come_from_the_parts(self):
        question = QuestionCreate(**cq(marks=(2, 4, 4), marks_ignored=1, answer="x", options=["a", "b"]))
        self.assertEqual([p.label for p in question.parts], ["ক", "খ", "গ"])
        self.assertEqual((question.marks, question.answer, question.options), (10, None, None))

    def test_part_count_and_empty_parts_are_rejected(self):
        for parts in (None, [], cq()["parts"][:1], cq()["parts"] * 3,
                      [{"text": "  ", "marks": 1}, {"text": "b", "marks": 1}],
                      [{"text": "a", "marks": 0}, {"text": "b", "marks": 1}]):
            with self.assertRaises(ValidationError):
                QuestionCreate(qtype="cq", text="s", parts=parts)

    def test_other_types_drop_parts(self):
        self.assertIsNone(QuestionCreate(qtype="short", text="q", parts=cq()["parts"]).parts)


class PaperTests(unittest.TestCase):
    def setUp(self):
        from app.core.deps import get_db
        from app.main import app

        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        Question.__table__.create(engine)
        sessions = sessionmaker(bind=engine)
        with sessions.begin() as db:
            for marks in ((1, 2, 3, 4), (2, 4, 4), (5, 4)):
                db.add(Question(**QuestionCreate(**cq(marks)).model_dump()))

        def override():
            with sessions() as db:
                yield db

        app.dependency_overrides[get_db] = override
        self.addCleanup(app.dependency_overrides.pop, get_db, None)
        self.addCleanup(engine.dispose)
        self.client = TestClient(app)

    def paper(self, **body):
        return self.client.post("/api/v1/questions/paper", json={"num_sets": 2, "seed": 1, **body})

    def text(self, response):
        self.assertEqual(response.status_code, 200, response.text[:300])
        with fitz.open(stream=response.content, filetype="pdf") as document:
            return " ".join(" ".join(page.get_text() for page in document).split())

    def test_answer_any_counts_only_the_answered_questions(self):
        text = self.text(self.paper(question_ids=[1, 2], cq_answer_count=1))
        self.assertIn("Answer any 1 of 2, 10 marks", text)
        self.assertIn("Full marks: 10", text)
        self.assertIn("ANSWER3", text)  # answer key lists every part
        self.assertNotIn("[10]", text)  # marks sit beside the parts only
        self.assertIn("Full marks: 20", self.text(self.paper(question_ids=[1, 2])))

    def test_answer_any_rejects_too_many_or_unequal_marks(self):
        self.assertEqual(self.paper(question_ids=[1, 2], cq_answer_count=3).status_code, 400)
        self.assertEqual(self.paper(question_ids=[1, 3], cq_answer_count=1).status_code, 400)

    def test_random_pick_and_word_draft(self):
        self.assertIn("3 questions, 29 marks", self.text(self.paper(num_cq=3)))
        res = self.client.post("/api/v1/questions/word", json={"question_ids": [2]})
        document = Document(io.BytesIO(res.content))
        lines = [p.text for p in document.paragraphs]
        self.assertTrue(any(line.startswith("(গ) ") and line.endswith("[4]") for line in lines), lines)
        self.assertEqual(len(document.tables), 1)

    def test_parts_keep_their_order_and_are_searchable(self):
        questions = [{**QuestionCreate(**cq()).model_dump(), "id": i} for i in range(3)]
        for qset in paper_service.build_sets(questions, 4, True, True, 7):
            for question in dict(qset["sections"])["cq"]:
                self.assertEqual([p["label"] for p in question["parts"]], ["ক", "খ", "গ"])
        source = search_service._question_source(Question(**QuestionCreate(**cq()).model_dump()))
        self.assertIn("অংশ 2", source["text"])
        self.assertIn("ANSWER2", source["answer"])


if __name__ == "__main__":
    unittest.main()
