"""AI replies must not leave option labels or passage citations on the question paper."""

import unittest

from app.services.llm_service import clean_question, strip_option_labels
from app.services.rag_service import _strip_citations


class OptionLabelTests(unittest.TestCase):
    def test_labels_removed_and_answer_follows(self):
        for options, answer in (
            (["(a) ৫", "(b) ৬"], "(b) ৬"),
            (["ক) ৫", "খ) ৬"], "খ"),
            (["ক. ৫", "খ. ৬"], "৬"),
            (["A. ৫", "B. ৬"], "b)".upper()),
            (["৫", "৬"], "খ) ৬"),
            (["৫", "৬"], "(b)"),
        ):
            self.assertEqual(strip_option_labels(options, answer), (["৫", "৬"], "৬"), (options, answer))

    def test_content_that_looks_like_a_label_is_kept(self):
        for options in (["A. P. J. Abdul Kalam", "C. V. Raman"], ["i ও ii", "ii ও iii"], ["a", "b"]):
            self.assertEqual(strip_option_labels(options, options[1]), (options, options[1]))

    def test_generated_mcq(self):
        question = clean_question({"qtype": "mcq", "text": "?", "options": ["a) x", "b) y"], "answer": "a) x"}, "easy")
        self.assertEqual((question["options"], question["answer"]), (["x", "y"], "x"))


class CitationTests(unittest.TestCase):
    def test_citations_removed(self):
        for raw, clean in (
            ("সূত্রটি কী? [1]", "সূত্রটি কী?"),
            ("State the law [1][2].", "State the law."),
            ("[2] What is force?", "What is force?"),
            ("What is force【1†L3-L5】?", "What is force?"),
        ):
            self.assertEqual(_strip_citations(raw, 3), clean)

    def test_other_brackets_kept(self):
        for raw in ("What is a[1]?", "grid[1][2] holds?", "Interval [0, 1]", "Year [1971]", "[1]", r"Solve $x \in [1]$"):
            self.assertEqual(_strip_citations(raw, 3), raw)


if __name__ == "__main__":
    unittest.main()
