"""Formulas must come out as images in the PDF and Word exports, not as raw LaTeX."""

import io
import unittest

import fitz
from docx import Document

from app.services import paper_service
from app.services.math_render import add_word_text, render_formula

TEXT = r"সমাধান করো $\frac{a}{b} + \sqrt{2} \times \theta$ এবং $x^2 \neq \text{rate}$"


class FormulaExportTests(unittest.TestCase):
    def test_pdf_draws_formulas(self):
        question = {"id": 1, "qtype": "mcq", "text": TEXT, "marks": 1.0, "answer": r"$\frac{1}{2}$",
                    "options": [r"$\frac{1}{2}$", r"$$\sum_{i=1}^{n} i$$", "৫ টাকা", "$H_2O$"]}
        pdf = paper_service.render_pdf(paper_service.build_sets([question], 1, False, False, 1), "পরীক্ষা")
        with fitz.open(stream=pdf, filetype="pdf") as document:
            self.assertNotIn("frac", "".join(page.get_text() for page in document))
            self.assertGreaterEqual(sum(len(page.get_image_info()) for page in document), 4)

    def test_word_draws_formulas(self):
        document = Document()
        add_word_text(document.add_paragraph(), TEXT)
        output = io.BytesIO()
        document.save(output)
        loaded = Document(io.BytesIO(output.getvalue()))
        self.assertEqual(len(loaded.inline_shapes), 2)
        self.assertNotIn("frac", loaded.paragraphs[0].text)

    def test_unsupported_formula_stays_as_text(self):
        for token in (r"$\ce{H2O}$", "$বেগ = 5$"):
            self.assertIsNone(render_formula(token, 11))
        document = Document()
        add_word_text(document.add_paragraph(), r"পানি $\ce{H2O}$")
        self.assertIn(r"\ce{H2O}", document.paragraphs[0].text)


if __name__ == "__main__":
    unittest.main()
