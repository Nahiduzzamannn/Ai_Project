"""Render $...$ / $$...$$ LaTeX as images for the PDF and Word exports.

shortcut: matplotlib mathtext covers school-level math, not \\ce{} chemistry, \\begin{...}
environments or Bengali inside a formula; those stay as typed. In Word the formulas are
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
MAX_WIDTH_PT = 420
DPI = 300
_lock = threading.Lock()  # mathtext shares parser state between threads


def render_formula(token: str, size: float) -> tuple[bytes, float, float, float] | None:
    """`token` includes its $ signs. Returns (png, width, height, depth) in points, or None."""
    edge = 2 if token.startswith("$$") else 1
    formula = " ".join(token[edge:-edge].split())
    if not formula or BENGALI.search(formula):
        return None
    source = f"${formula}$"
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


def split_math(text: str, size: float):
    """Yield (plain_text, None) or (formula_source, rendered_image) pieces of `text`."""
    for index, part in enumerate(MATH.split(text)):
        if part:
            yield part, render_formula(part, size) if index % 2 else None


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
