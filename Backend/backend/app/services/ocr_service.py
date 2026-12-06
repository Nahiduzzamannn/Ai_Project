"""Page rendering, Gemini Vision extraction, Tesseract fallback, and question splitting."""

import base64
import copy
import io
import json
import logging
import os
import re
import shutil
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import fitz
import pytesseract
from PIL import Image, ImageOps, UnidentifiedImageError

from app.core.config import settings
from app.schemas.question import CQ_LABELS
from app.services.content import repair_tables, store_image, wrap_bare_latex
from app.services.json_utils import robust_json_loads
from app.services.llm_service import strip_option_labels

log = logging.getLogger(__name__)

MAX_BYTES = 20 * 1024 * 1024
MAX_PAGES = 30
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff"}
LOCAL_TESSDATA = Path(__file__).resolve().parents[4] / ".runtime" / "tessdata"
if LOCAL_TESSDATA.exists():
    os.environ["TESSDATA_PREFIX"] = str(LOCAL_TESSDATA)
if not shutil.which("tesseract") and os.name == "nt":
    windows_tesseract = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if windows_tesseract.exists():
        pytesseract.pytesseract.tesseract_cmd = str(windows_tesseract)

QUESTION_START = re.compile(r"^\s*(?:(?:প্রশ্ন|Q|Question)\s*)?(?:[0-9০-৯]{1,3}|[ivxlcdm]{1,4})\s*[.)।:—-]\s*.+", re.IGNORECASE)
OPTION_START = re.compile(r"^\s*(?:\(?[কখগঘঙচABCDabcd]\)?\s*[.)।:—-]|\([কখগঘঙচABCDabcd]\))\s*(.+)")

OCR_MODES = ("general", "cq")
CQ_PRESET_MARKS = {4: (1, 2, 3, 4), 3: (2, 4, 4)}  # used only when none are printed
FIGURE_TOKEN = re.compile(r"\[\[\s*figure\s*:\s*(\d+)\s*\]\]", re.IGNORECASE)
FIGURE_MISSING = "[চিত্র]"

# Rules both prompts share
FIGURE_TABLE_RULES = """

TABLES, FIGURES AND FORMULAS:
- Write a table of data as a Markdown pipe table in the field it belongs to: the header row, a |---|---| line, then one line per row. Never flatten a table into sentences and never report it as a figure.
- For every drawing, diagram, graph or picture that a question needs, write the placeholder [[figure:N]] on its own line exactly where it belongs (question, option or sub-question) and add {"id": N, "box_2d": [ymin, xmin, ymax, xmax]} to the top-level "figures" list. Coordinates are normalised to 0-1000. The box encloses the whole drawing with its labels but none of the question text. If several questions share one drawing, repeat the same placeholder in each.
- Logos, watermarks, answer bubbles and page decoration are not figures.
- EVERY formula, fraction, root, power, Greek letter, angle or other LaTeX command MUST be inside $...$, in questions, options and answers alike. In JSON strings escape every backslash."""

GEMINI_SYSTEM_PROMPT = """You are an expert exam question extractor and OCR assistant specializing in Bangladeshi curriculum (NCTB / HSC / SSC) and English examination papers.

Analyze the provided image of an exam page and extract all questions into a clean, structured JSON format with this exact schema:
{
  "full_text": "The entire verbatim text of the page in clean Bengali and English, retaining line breaks.",
  "questions": [
    {
      "text": "The question stem. Strip any leading question number (e.g. remove '১.', '1.', 'প্রশ্ন ১:'). If there are multi-statement conditions (like i, ii, iii) or a shared passage/context ('উদ্দীপক'), include them fully in this text field.",
      "qtype": "mcq | short | broad | true_false",
      "options": ["অপশন ১", "অপশন ২", "অপশন ৩", "অপশন ৪"],
      "answer": "Exact text of the correct option (or the answer) if explicitly marked or clear, else null",
      "marks": 1.0,
      "difficulty": "medium"
    }
  ],
  "figures": [{"id": 1, "box_2d": [120, 130, 260, 470]}]
}

CRITICAL RULES:
1. Strip leading question numbers from question text (e.g. '১. বায়ুমণ্ডলের প্রধান উপাদান কী?' becomes 'বায়ুমণ্ডলের প্রধান উপাদান কী?').
2. Multi-Statement MCQs (বহুপদী সমাপ্তিসূচক প্রশ্ন):
   - Example:
     উদ্ভিদের বৃদ্ধিতে সাহায্য করে—
     i. অক্সিন
     ii. জিব্বেরেলিন
     iii. অ্যাবসিসিক অ্যাসিড
     নিচের কোনটি সঠিক?
   - Put all the statements (i, ii, iii) and 'নিচের কোনটি সঠিক?' inside the 'text' field.
   - Put ONLY the final answer options in the 'options' array, without their labels ('ক)', '(a)', 'B.').
3. Stem / Passage Based Questions (উদ্দীপক ভিত্তিক প্রশ্ন):
   - If a shared passage/context ('উদ্দীপক') applies to multiple questions, prepend the relevant passage context to each question's 'text' so every question is self-contained.
4. Creative / Subjective Questions (সৃজনশীল প্রশ্ন - CQ):
   - (ক) জ্ঞানমূলক & (খ) অনুধাবনমূলক: set qtype='short'.
   - (গ) প্রয়োগমূলক & (ঘ) উচ্চতর দক্ষতামূলক: set qtype='broad'.
5. Math and Science Formulas:
   - Format any formulas, superscripts, fractions, chemical reactions in LaTeX KaTeX notation (e.g. '$x^2 + y^2 = z^2$', '$\\frac{a}{b}$', '$H_2O$'). In JSON strings, use valid escaping for backslashes (e.g. '\\\\sqrt', '\\\\frac').
6. For non-MCQ questions (short, broad), 'options' MUST be null.
7. Return ONLY valid JSON, with no markdown code fences.""" + FIGURE_TABLE_RULES

GEMINI_CQ_PROMPT = """You are an expert OCR assistant that extracts creative questions (সৃজনশীল প্রশ্ন, CQ) from Bangladeshi (NCTB / HSC / SSC) and English exam pages.

Analyze the provided image of an exam page and return JSON with this exact schema:
{
  "full_text": "The entire verbatim text of the page in clean Bengali and English, retaining line breaks.",
  "questions": [
    {
      "stimulus": "Everything the sub-questions share",
      "parts": [{"label": "ক", "text": "The sub-question", "marks": 2, "answer": null}]
    }
  ],
  "figures": [{"id": 1, "box_2d": [120, 130, 260, 470]}]
}

CRITICAL RULES:
1. One creative question is ONE item: its stimulus (উদ্দীপক) together with all its sub-questions (ক, খ, গ, ঘ or a, b, c, d). Never output a sub-question as a separate question and never repeat the stimulus inside a sub-question.
2. A question may have 2, 3 or 4 sub-questions. Keep their order and printed labels, without brackets or dots.
3. "marks" is the number printed for that sub-question, often in the right margin (for example ২ ৪ ৪ or 1 2 3 4). Give it as a number and leave it out of "text". Use null if no mark is printed; do not guess. Read Bengali digits carefully: ৪ is four although it looks like 8. A creative question is normally worth 10 marks in total (for example 1+2+3+4 or 2+4+4).
4. "stimulus" holds the passage, given equations, numbered conditions such as (i) and (ii), tables and figures. Remove the leading question number.
5. If the page starts with sub-questions whose stimulus is on the previous page, return them as the first item with "stimulus": "". If a stimulus at the bottom of the page has no sub-questions yet, return it with "parts": [].
6. Ignore headers, section titles (such as ক বিভাগ: বীজগণিত), instructions and printed answer keys.
7. "answer" only if an answer is printed for that sub-question, else null.
8. Return ONLY valid JSON, with no markdown code fences.""" + FIGURE_TABLE_RULES


def validate_upload(filename: str, raw: bytes) -> int:
    """Validate a queued upload and return the number of pages."""
    if not raw or len(raw) > MAX_BYTES:
        raise ValueError("File must be between 1 byte and 20 MB")
    extension = Path(filename).suffix.lower()
    if extension == ".pdf":
        try:
            with fitz.open(stream=raw, filetype="pdf") as document:
                count = len(document)
                if document.needs_pass or count == 0:
                    raise ValueError("PDF must have readable pages and no password")
                if count > MAX_PAGES:
                    raise ValueError(f"PDF has more than {MAX_PAGES} pages")
                return count
        except (fitz.FileDataError, fitz.EmptyFileError) as exc:
            raise ValueError("Invalid PDF") from exc
    if extension in IMAGE_EXTENSIONS:
        try:
            with Image.open(io.BytesIO(raw)) as image:
                image.verify()
            return 1
        except (UnidentifiedImageError, OSError) as exc:
            raise ValueError("Invalid image") from exc
    raise ValueError("Upload a PDF, PNG, JPG, WebP or TIFF file")


def iter_page_images(path: Path):
    """Render every PDF page, including pages with embedded text."""
    if path.suffix.lower() == ".pdf":
        with fitz.open(path) as document:
            for number, page in enumerate(document, 1):
                pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), alpha=False)
                with Image.open(io.BytesIO(pixmap.tobytes("png"))) as image:
                    yield number, image.convert("RGB")
    else:
        with Image.open(path) as image:
            yield 1, ImageOps.exif_transpose(image).convert("RGB")


def page_image(path: Path, number: int) -> Image.Image | None:
    return next((image for n, image in iter_page_images(path) if n == number), None)


def crop_to_media(image: Image.Image, box: tuple[float, float, float, float]) -> str | None:
    """Store the part of a page inside `box` (x0, y0, x1, y1 as fractions) and return its name."""
    x0, y0, x1, y1 = (min(1.0, max(0.0, value)) for value in box)
    region = (round(x0 * image.width), round(y0 * image.height), round(x1 * image.width), round(y1 * image.height))
    if region[2] - region[0] < 8 or region[3] - region[1] < 8:
        return None
    buffer = io.BytesIO()
    image.crop(region).save(buffer, format="PNG")
    return store_image(buffer.getvalue())


def _crop_figure(image: Image.Image, box_2d) -> str | None:
    try:
        if box_2d and all(isinstance(box, list) for box in box_2d):
            # Side-by-side drawings can come back as several boxes: cut the area covering them
            tops, lefts, bottoms, rights = zip(*box_2d)
            box_2d = [min(tops), min(lefts), max(bottoms), max(rights)]
        top, left, bottom, right = (float(value) / 1000 for value in box_2d)
        if not (left < right and top < bottom):
            return None
        # Model boxes often clip the outermost labels; the teacher can re-cut a bad one
        return crop_to_media(image, (left - 0.02, top - 0.012, right + 0.02, bottom + 0.012))
    except (TypeError, ValueError, OSError) as exc:
        log.warning("Could not cut a figure out of the page: %s", exc)
        return None


def _attach_figures(questions: list[dict], figures, image: Image.Image) -> int:
    """
    Cut the figures out of the page, put them where the placeholders are and repair
    formulas. Returns how many figures the model found but placed in no question.
    """
    boxes = {}
    for figure in figures if isinstance(figures, list) else []:
        if isinstance(figure, dict):
            boxes[str(figure.get("id"))] = figure.get("box_2d")
    names: dict[str, str | None] = {}

    def picture(match: re.Match) -> str:
        key = match[1]
        if key not in names:
            names[key] = _crop_figure(image, boxes.get(key))
        return f"![](media:{names[key]})" if names[key] else FIGURE_MISSING

    def fix(value):
        return wrap_bare_latex(repair_tables(FIGURE_TOKEN.sub(picture, value))) if value else value

    for question in questions:
        question["text"] = fix(question["text"])
        question["answer"] = fix(question.get("answer"))
        if question.get("options"):
            question["options"] = [fix(option) for option in question["options"]]
        for part in question.get("parts") or []:
            part["text"], part["answer"] = fix(part["text"]), fix(part["answer"])
    return len(boxes.keys() - names.keys())


def _marks(value) -> float | None:
    try:
        marks = float(str(value).strip())  # float() reads Bengali digits too
    except ValueError:
        return None
    return marks if 0 < marks <= 100 else None


def _cq_candidate(item: dict, number: int) -> dict | None:
    parts = [
        {"label": str(part.get("label") or "").strip(" ().।"), "text": str(part["text"]).strip(),
         "marks": _marks(part.get("marks")),
         "answer": str(part["answer"]).strip() if part.get("answer") else None}
        for part in item.get("parts") or []
        if isinstance(part, dict) and str(part.get("text") or "").strip()
    ]
    stimulus = str(item.get("stimulus") or item.get("text") or "").strip()
    if not stimulus and not parts:
        return None
    return {"qtype": "cq", "text": stimulus, "parts": parts, "options": None, "answer": None,
            "difficulty": "medium", "page": number}


def _gemini_vision_extract(image: Image.Image, api_key: str | None = None,
                           prompt: str = GEMINI_SYSTEM_PROMPT) -> dict:
    key_to_use = api_key or (settings.gemini_api_keys[0] if settings.gemini_api_keys else None)
    if not key_to_use:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    # Resize if extremely large to save bandwidth
    if max(image.size) > 2400:
        scale = 2400 / max(image.size)
        image = image.resize((round(image.width * scale), round(image.height * scale)), Image.Resampling.LANCZOS)

    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=85)
    b64_image = base64.b64encode(buffer.getvalue()).decode("utf-8")

    model_clean = (settings.GEMINI_MODEL or "gemini-3.5-flash").removeprefix("models/")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_clean}:generateContent?key={key_to_use}"
    payload = {
        "contents": [{
            "parts": [
                {"text": prompt},
                {"inline_data": {"mime_type": "image/jpeg", "data": b64_image}}
            ]
        }],
        "generationConfig": {
            "response_mime_type": "application/json",
            "temperature": 0.1
        }
    }
    req = Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    for attempt in range(2):
        try:
            with urlopen(req, timeout=90) as resp:  # a dense page takes a while to write out
                data = json.loads(resp.read().decode("utf-8"))
                candidate = data["candidates"][0]
                part = candidate["content"]["parts"][0]
                raw_json = part["text"].strip()
                return robust_json_loads(raw_json)
        except (HTTPError, URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError, ValueError) as exc:
            is_transient = "503" in str(exc) or "timeout" in str(exc).lower()
            if attempt == 0 and is_transient:
                log.info("Gemini transient issue (%s), retrying in 2s...", exc)
                time.sleep(2)
                continue
            raise RuntimeError(f"Gemini Vision API error: {exc}") from exc


def _tesseract_image(image: Image.Image) -> str:
    if max(image.size) < 1800:
        scale = 1800 / max(image.size)
        image = image.resize((round(image.width * scale), round(image.height * scale)))
    return pytesseract.image_to_string(image, lang="ben+eng", config="--psm 6", timeout=45).strip()


def recognize_page(number: int, image: Image.Image, total_pages: int = 1, mode: str = "general") -> dict:
    """Extract page using Gemini Vision, with local Tesseract as fallback."""
    gemini_error_msg = ""
    page_label = f"Page {number}/{total_pages}" if total_pages > 1 else f"Image (Page {number})"

    api_keys = settings.gemini_api_keys
    # 1. Primary: Gemini Vision API (try all configured keys in sequence)
    if api_keys:
        for idx, key in enumerate(api_keys, 1):
            key_masked = f"{key[:6]}...{key[-4:]}" if len(key) > 10 else "***"
            log.info("[%s] Sending to Gemini Vision API (%s) using Key %d/%d (%s)...",
                     page_label, settings.GEMINI_MODEL, idx, len(api_keys), key_masked)
            t0 = time.time()
            try:
                data = _gemini_vision_extract(
                    image, api_key=key, prompt=GEMINI_CQ_PROMPT if mode == "cq" else GEMINI_SYSTEM_PROMPT)
                elapsed = time.time() - t0
                questions = data.get("questions") or []
                cleaned_q = []
                if mode == "cq":
                    cleaned_q = [c for q in questions if isinstance(q, dict) and (c := _cq_candidate(q, number))]
                    questions = []
                for q in questions:
                    if isinstance(q, dict) and q.get("text"):
                        raw_opts = q.get("options")
                        valid_opts = [str(o).strip() for o in raw_opts if str(o).strip()] if raw_opts and isinstance(raw_opts, list) else None
                        answer = str(q["answer"]).strip() if q.get("answer") else None
                        if valid_opts:
                            valid_opts, answer = strip_option_labels(valid_opts, answer)
                        raw_qtype = q.get("qtype") if q.get("qtype") in ("mcq", "short", "broad", "true_false") else "short"
                        # Degrade to short if Gemini classified as MCQ but missed/returned fewer than 2 options
                        if raw_qtype == "mcq" and (not valid_opts or len(valid_opts) < 2):
                            raw_qtype = "short"
                            valid_opts = None

                        cleaned_q.append({
                            "text": str(q["text"]).strip(),
                            "qtype": raw_qtype,
                            "options": valid_opts,
                            "answer": answer,
                            "marks": float(q.get("marks") or (1.0 if raw_qtype == "mcq" else 2.0)),
                            "difficulty": str(q.get("difficulty") or "medium"),
                            "page": number,
                        })
                unplaced = _attach_figures(cleaned_q, data.get("figures"), image)
                log.info("[%s] ✓ Gemini Vision completed in %.2fs with Key %d/%d (Extracted %d questions)",
                         page_label, elapsed, idx, len(api_keys), len(cleaned_q))
                return {
                    "page": number,
                    "text": str(data.get("full_text") or "").strip(),
                    "method": "gemini_vision",
                    "mode": mode,
                    "questions": cleaned_q,
                    "unplaced_figures": unplaced,
                    "lines": [],
                }
            except Exception as gemini_err:
                elapsed = time.time() - t0
                gemini_error_msg = str(gemini_err)[:300]
                log.warning("[%s] ⚠ Gemini Vision Key %d/%d failed after %.2fs: %s",
                            page_label, idx, len(api_keys), elapsed, gemini_error_msg)
                if idx < len(api_keys):
                    # Check for genuine HTTP 429 / Quota exhaustion (avoid matching character offsets like char 1429)
                    is_rate_limit = (
                        "http error 429" in gemini_error_msg.lower()
                        or "status 429" in gemini_error_msg.lower()
                        or "code 429" in gemini_error_msg.lower()
                        or "resource_exhausted" in gemini_error_msg.lower()
                        or "quota exceeded" in gemini_error_msg.lower()
                    )
                    if is_rate_limit:
                        log.info("[%s] Rate limit reached on Key %d/%d. Waiting 3s before switching...", page_label, idx, len(api_keys))
                        time.sleep(3.0)
                    log.info("[%s] Rotating to next Gemini API key...", page_label)
        log.warning("[%s] ⚠ All configured Gemini API keys failed or exhausted. Falling back to Tesseract OCR...", page_label)
    else:
        gemini_error_msg = "GEMINI_API_KEY is not set"
        log.warning("[%s] ⚠ GEMINI_API_KEY is not set. Switching to offline Tesseract...", page_label)

    # 2. Fallback to Tesseract OCR (ben+eng)
    log.info("[%s] Running fallback Tesseract OCR (ben+eng)...", page_label)
    t0 = time.time()
    try:
        text = _tesseract_image(image)
        elapsed = time.time() - t0
        log.info("[%s] ✓ Tesseract OCR completed in %.2fs (%d characters)", page_label, elapsed, len(text))
        return {
            "page": number,
            "text": text,
            "method": "tesseract",
            "mode": mode,
            "questions": [],
            "lines": [],
            "error": gemini_error_msg,
        }
    except Exception as tesseract_error:
        elapsed = time.time() - t0
        log.error("[%s] ✗ Both Gemini Vision and Tesseract failed after %.2fs: %s", page_label, elapsed, tesseract_error)
        return {
            "page": number,
            "text": "",
            "method": "failed",
            "questions": [],
            "lines": [],
            "error": f"Gemini: {gemini_error_msg}; Tesseract: {tesseract_error}"[:500],
        }


def split_questions(pages: list[dict]) -> list[dict]:
    """Collect Gemini-extracted questions, or fallback to regex splitting for Tesseract pages."""
    candidates = []
    tesseract_pages = []

    for page in pages:
        page_num = page.get("page", 1)
        page_questions = page.get("questions") or []
        if page_questions:
            for index, q in enumerate(page_questions):
                q_copy = copy.deepcopy(q)  # joining parts must not rewrite the saved page
                q_copy["page"] = page_num
                previous = candidates[-1] if candidates else {}
                if (index == 0 and q_copy.get("qtype") == "cq" and not q_copy.get("text")
                        and previous.get("qtype") == "cq" and previous["page"] == page_num - 1):
                    previous["parts"] += q_copy["parts"]  # the question continues from the page before
                    previous["page"] = page_num if index + 1 == len(page_questions) else previous["page"]
                    continue
                candidates.append(q_copy)
        elif page.get("method") != "gemini_vision":
            # Gemini finding nothing means the page has no questions; only raw OCR text is split
            tesseract_pages.append(page)

    # If any page used Tesseract fallback without structured questions, use regex parser
    if tesseract_pages:
        for page in tesseract_pages:
            if page.get("mode") == "cq":
                # Plain OCR text cannot be split into stimulus and parts; the teacher does that
                if page["text"].strip():
                    candidates.append({"qtype": "cq", "text": page["text"].strip(), "parts": [],
                                       "options": None, "answer": None, "difficulty": "medium",
                                       "page": page["page"]})
                continue
            blocks, current = [], []
            for raw_line in page["text"].splitlines():
                line = raw_line.strip()
                if not line:
                    continue
                if QUESTION_START.match(line):
                    if current:
                        blocks.append(current)
                    current = [line]
                elif current:
                    current.append(line)
            if current:
                blocks.append(current)
            if not blocks and page["text"].strip():
                blocks = [[line.strip() for line in page["text"].splitlines() if line.strip()]]
            for lines in blocks:
                stem, options = [], []
                for line in lines:
                    option = OPTION_START.match(line)
                    if option and stem:
                        options.append(option.group(1))
                    elif options:
                        options[-1] += " " + line
                    else:
                        stem.append(line)
                text = "\n".join(stem).strip()
                clean_text = re.sub(r"^\s*(?:(?:প্রশ্ন|Q|Question)\s*)?(?:[0-9০-৯]{1,3}|[ivxlcdm]{1,4})\s*[.)।:—-]\s*", "", text, flags=re.IGNORECASE).strip() or text
                if clean_text:
                    candidates.append({
                        "text": clean_text,
                        "qtype": "mcq" if len(options) >= 2 else "short",
                        "options": options if len(options) >= 2 else None,
                        "answer": None,
                        "marks": 1.0 if len(options) >= 2 else 2.0,
                        "difficulty": "medium",
                        "page": page["page"],
                    })

    for candidate in candidates:
        if candidate.get("qtype") == "cq":
            _finish_cq(candidate)
    return candidates


def _finish_cq(candidate: dict) -> None:
    """Fill missing labels and marks once all parts of a question are together."""
    parts = candidate["parts"]
    preset = CQ_PRESET_MARKS.get(len(parts))
    read = [part["marks"] for part in parts]
    # Bengali ৪ looks like 8 and is often read so; repair only when that gives the usual marks exactly
    if 8 in read and tuple(4 if mark == 8 else mark for mark in read) == preset:
        for part, mark in zip(parts, preset):
            part["marks"] = mark
        candidate["marks_fixed"] = True
    for index, part in enumerate(parts):
        if not part["label"] and index < len(CQ_LABELS):
            part["label"] = CQ_LABELS[index]
        if part["marks"] is None and preset:
            part["marks"] = preset[index]
            candidate["marks_guessed"] = True
    candidate["marks"] = sum(part["marks"] or 0 for part in parts)
