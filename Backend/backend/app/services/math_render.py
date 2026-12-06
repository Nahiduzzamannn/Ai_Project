"""Render $...$ / $$...$$ LaTeX as images for the PDF and Word exports.

shortcut: matplotlib mathtext covers school-level math, not \\ce{} chemistry or \\begin{...}
environments; those stay as typed, as does Bengali inside a formula unless it is a separate
\\text{...} between complete expressions. In Word the formulas are
pictures; switch to native Word equations if teachers need to edit them there.
"""

import io
import re
import threading

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from matplotlib import mathtext, rc_context
from matplotlib.font_manager import FontProperties

MATH = re.compile(r"(\$\$[\s\S]+?\$\$|\$[^$\n]+\$)")  # same split as the browser preview
BENGALI = re.compile(r"[ঀ-৿]")
BENGALI_TEXT = re.compile(r"\\(?:text|textrm|mbox)\s*\{([^{}]*[\u0980-\u09FF][^{}]*)\}")
# Common commands that mathtext only knows under another name
ALIASES = {"le": r"\leq", "ge": r"\geq", "to": r"\rightarrow", "gets": r"\leftarrow", "implies": r"\Rightarrow",
           "iff": r"\Leftrightarrow", "tfrac": r"\frac", "cosec": r"\mathrm{cosec}\,"}
ALIAS = re.compile(r"\\(" + "|".join(ALIASES) + r")(?![a-zA-Z])")
MAX_WIDTH_PT = 420
DPI = 300
_lock = threading.Lock()  # mathtext shares parser state between threads


def render_formula(token: str, size: float) -> tuple[bytes, float, float, float] | None:
    """`token` includes its $ signs. Returns (png, width, height, depth) in points, or None."""
    edge = 2 if token.startswith("$$") else 1
    formula = " ".join(token[edge:-edge].split())
    if not formula or BENGALI.search(formula):
        return None
    source = f"${ALIAS.sub(lambda m: ALIASES[m[1]], formula)}$"
    prop = FontProperties(size=size)
    png = io.BytesIO()
    try:
        with _lock, rc_context({"savefig.transparent": True}):
            width, height, depth = mathtext.MathTextParser("path").parse(source, dpi=72, prop=prop)[:3]
            mathtext.math_to_image(source, png, prop=prop, dpi=DPI, format="png")
    except ValueError:
        return None
    scale = min(1.0, MAX_WIDTH_PT / width)
    return png.getvalue(), width * scale, height * scale, depth * scale


def _balanced(formula: str) -> bool:
    braces = re.sub(r"\\[{}]", "", formula)
    return braces.count("{") == braces.count("}") and formula.count(r"\left") == formula.count(r"\right")


def _lift_bengali(token: str) -> list[tuple[str, bool]]:
    """(piece, is_formula) pairs: "$a \\text{ এবং } b$" becomes $a$, এবং, $b$."""
    edge = 2 if token.startswith("$$") else 1
    pieces = BENGALI_TEXT.split(token[edge:-edge])
    if len(pieces) == 1 or not all(_balanced(piece) for piece in pieces[::2]):
        return [(token, True)]
    return [(piece, False) if i % 2 else (f"${piece.strip()}$", True)
            for i, piece in enumerate(pieces) if i % 2 or piece.strip()]


def split_math(text: str, size: float):
    """Yield (plain_text, None) or (formula_source, rendered_image) pieces of `text`."""
    for index, part in enumerate(MATH.split(text)):
        if not part:
            continue
        for piece, is_formula in _lift_bengali(part) if index % 2 else [(part, False)]:
            yield piece, render_formula(piece, size) if is_formula else None


def add_word_text(paragraph, text: str, size: float = 12) -> None:
    for part, image in split_math(text, size):
        if image is None:
            paragraph.add_run(part)
            continue
        png, width, height, depth = image
        run = paragraph.add_run()
        run.add_picture(io.BytesIO(png), width=Pt(width), height=Pt(height))
        # Lower the picture (half-points) so the formula sits on the text baseline
        position = OxmlElement("w:position")
        position.set(qn("w:val"), str(-round(depth * 2)))
        run._r.get_or_add_rPr().append(position)
