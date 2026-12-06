"""Question text: plain text that may hold $formulas$, Markdown pipe tables and pictures.

A picture is written as ![](media:<name>.png) and its file lives in MEDIA_DIR.
shortcut: tables have no merged cells; use a picture of the table when a layout needs them.
"""

import io
import re
import uuid
from pathlib import Path

from docx.shared import Pt
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings
from app.services.math_render import MATH, add_word_text

MEDIA_NAME = re.compile(r"[0-9a-f]{32}\.png")
IMAGE = re.compile(rf"!\[[^\]\n]*\]\(media:({MEDIA_NAME.pattern})\)")
_SEPARATOR = re.compile(r"\|[\s:|-]*-[\s:|-]*")
_PIPE_OR_FORMULA = re.compile(r"\$\$[\s\S]+?\$\$|\$[^$\n]+\$|\|")

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_IMAGE_SIDE = 1600
# Only decoders that are safe on untrusted files (EPS, for one, would run Ghostscript)
IMAGE_FORMATS = ["PNG", "JPEG", "WEBP", "GIF", "BMP", "TIFF"]
POINTS_PER_PIXEL = 0.5  # scanned pages are rendered at 144 dpi
MAX_IMAGE_HEIGHT_PT = 300


class MissingImage(ValueError):
    pass


def _cells(line: str) -> list[str]:
    """Split a table row on its pipes; a pipe inside a formula such as $|x|$ stays."""
    line = line.strip()
    cells, start = [], 0
    for match in _PIPE_OR_FORMULA.finditer(line):
        if match[0] == "|":
            cells.append(line[start:match.start()])
            start = match.end()
    cells.append(line[start:])
    if line.endswith("|"):
        cells.pop()
    return [cell.strip() for cell in cells[1:]]


def split_blocks(text: str) -> list[tuple]:
    """Break text into ("text", str), ("image", file name) and ("table", rows) blocks."""
    blocks, plain = [], []

    def flush():
        for index, part in enumerate(IMAGE.split("\n".join(plain))):
            if index % 2:
                blocks.append(("image", part))
            elif part.strip():
                blocks.append(("text", part.strip()))
        plain.clear()

    lines = (text or "").split("\n")
    i = 0
    while i < len(lines):
        is_table = (lines[i].lstrip().startswith("|") and i + 1 < len(lines)
                    and _SEPARATOR.fullmatch(lines[i + 1].strip()))
        if not is_table:
            plain.append(lines[i])
            i += 1
            continue
        flush()
        rows = [_cells(lines[i])]
        i += 2
        while i < len(lines) and lines[i].lstrip().startswith("|"):
            rows.append(_cells(lines[i]))
            i += 1
        width = max(1, *(len(row) for row in rows))
        blocks.append(("table", [row + [""] * (width - len(row)) for row in rows]))
    flush()
    return blocks


def strip_images(text: str) -> str:
    return IMAGE.sub(" ", text or "")


_LATEX_TOKEN = re.compile(r"\\[a-zA-Z]+|\\[{}%#&_,;:! |]|[0-9]+|[A-Za-z]+|[ \t]+|[-+*/=<>^_().,|!':;\[\]{}°]")


def _balanced_brace(text: str, start: int) -> int | None:
    """Index after the brace group that opens at `start`, or None if it never closes."""
    depth = 0
    for i in range(start, len(text)):
        if text[i] in "{}" and text[i - 1:i] != "\\":
            depth += 1 if text[i] == "{" else -1
            if not depth:
                return i + 1
    return None


def _wrap_runs(text: str) -> str:
    out, run, i = [], [], 0

    def flush():
        raw = "".join(run)
        run.clear()
        if not re.search(r"\\[a-zA-Z{]", raw):
            out.append(raw)
            return
        # Keep list labels ("i. ") and surrounding punctuation outside the formula
        head = re.match(r"(?:[ ,.:;)\]]|[ivx]\. )*", raw)[0]
        body = raw[len(head):]
        formula = body.rstrip(" ,.:;([")
        out.append(f"{head}${formula}${body[len(formula):]}" if formula else raw)

    while i < len(text):
        end = _balanced_brace(text, i) if text[i] == "{" else None
        match = None if end else _LATEX_TOKEN.match(text, i)
        token = text[i:end] if end else (match[0] if match else "")
        # Words end a formula, except single variables and point names such as ABC
        word = token.isascii() and token.isalpha() and len(token) > 1 and not (token.isupper() and len(token) <= 4)
        if token and not word and token not in ("{", "}"):
            run.append(token)
            i += len(token)
        else:
            flush()
            out.append(token or text[i])
            i += len(token or text[i])
    flush()
    return "".join(out)


def _is_row(line: str) -> bool:
    line = line.strip()
    return line.startswith("|") and line.endswith("|") and len(_cells(line)) >= 2


def repair_tables(text: str) -> str:
    """Add the |---| line a scan sometimes leaves out below a table's first row."""
    lines = (text or "").split("\n")
    out = []
    for i, line in enumerate(lines):
        out.append(line)
        below = lines[i + 1] if i + 1 < len(lines) else ""
        if (_is_row(line) and not (i and _is_row(lines[i - 1])) and _is_row(below)
                and not _SEPARATOR.fullmatch(below.strip()) and len(_cells(line)) == len(_cells(below))):
            out.append("|" + "---|" * len(_cells(line)))
    return "\n".join(out)


def wrap_bare_latex(text: str) -> str:
    """Put $...$ around LaTeX that a scan returned without it, e.g. "\\frac{1}{2}"."""
    # Table cells first, one at a time, so that a formula never swallows a column break
    text = "\n".join(
        "| " + " | ".join(wrap_bare_latex(cell) for cell in _cells(line)) + " |"
        if "\\" in line and _is_row(line) else line
        for line in (text or "").split("\n")
    )
    parts = re.split(f"({MATH.pattern[1:-1]}|!\\[[^\\]\n]*\\]\\(media:[^)]*\\))", text)
    # Odd positions are formulas and pictures; a stray $ means the text is not safe to touch
    parts[::2] = [_wrap_runs(p) if "\\" in p and "$" not in p else p for p in parts[::2]]
    return "".join(parts)


def media_path(name: str) -> Path:
    return Path(settings.MEDIA_DIR) / name


def store_image(raw: bytes) -> str:
    """Validate an uploaded picture, save it as PNG and return its file name."""
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Image must be between 1 byte and 10 MB")
    try:
        with Image.open(io.BytesIO(raw), formats=IMAGE_FORMATS) as source:
            image = ImageOps.exif_transpose(source).convert("RGBA")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Upload a PNG, JPG, WebP, GIF, BMP or TIFF image") from exc
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    # Transparent areas would print black in some viewers
    flat = Image.new("RGB", image.size, "white")
    flat.paste(image, mask=image)
    name = f"{uuid.uuid4().hex}.png"
    media_path(name).parent.mkdir(parents=True, exist_ok=True)
    flat.save(media_path(name), format="PNG")
    return name


def fit_image(name: str, max_width: float) -> tuple[str, float, float]:
    """(path, width, height) in points for drawing a stored picture no wider than `max_width`."""
    path = media_path(name)
    if not path.is_file():
        raise MissingImage(f"A picture used by a question is missing: {name}")
    with Image.open(path) as image:
        width, height = image.size
    scale = min(POINTS_PER_PIXEL, max_width / width, MAX_IMAGE_HEIGHT_PT / height)
    return str(path), width * scale, height * scale


def _word_picture(paragraph, name: str, max_width: float) -> None:
    path, width, height = fit_image(name, max_width)
    paragraph.add_run().add_picture(path, width=Pt(width), height=Pt(height))


def text_blocks(text: str, ends: bool = False) -> list[tuple]:
    """split_blocks, with a text block first (and last, if `ends`) to hang a number or marks on."""
    blocks = split_blocks(text)
    if not blocks or blocks[0][0] != "text":
        blocks.insert(0, ("text", ""))
    if ends and blocks[-1][0] != "text":
        blocks.append(("text", ""))
    return blocks


def add_word_content(document, text: str, prefix: str = "", suffix: str = "") -> None:
    """Write question text into a Word document with real tables and pictures."""
    blocks = text_blocks(text, ends=bool(suffix))
    for index, (kind, value) in enumerate(blocks):
        if kind == "text":
            head = prefix if index == 0 else ""
            tail = suffix if index == len(blocks) - 1 else ""
            add_word_text(document.add_paragraph(), head + value + tail)
        elif kind == "image":
            _word_picture(document.add_paragraph(), value, 420)
        else:
            table = document.add_table(rows=len(value), cols=len(value[0]), style="Table Grid")
            cell_width = 420 / len(value[0])
            for r, row in enumerate(value):
                for c, cell in enumerate(row):
                    paragraph = table.cell(r, c).paragraphs[0]
                    for part_kind, part in split_blocks(cell):
                        if part_kind == "image":
                            _word_picture(paragraph, part, cell_width - 12)
                        else:
                            add_word_text(paragraph, part)
