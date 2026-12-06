# Set up Scan questions OCR

This affects the **Scan questions** page only. Each page is rendered to an image
and sent to the Google Gemini Vision API, which returns the page text and
structured questions. If no key works, Tesseract `ben+eng` reads the page
offline. The uploaded file stays in `uploaded_ocr/`; PostgreSQL stores job
progress and results.

**Privacy:** with a Gemini key set, page images leave your computer and go to
Google. Do not upload anything you may not share with that service.

## Setup

1. Get a free key at https://aistudio.google.com/apikey and add it to
   `Backend/backend/.env` as `GEMINI_API_KEY=...`. Several keys can be listed,
   separated by commas; the next one is tried when one fails.
2. Install Tesseract with the Bengali and English data (the fallback).
   - Ubuntu: `sudo apt install tesseract-ocr tesseract-ocr-ben tesseract-ocr-eng`
   - Windows: `winget install --id tesseract-ocr.tesseract --exact`, then put
     `ben` and `eng` data in its `tessdata` directory or in `.runtime/tessdata/`
     at the repository root.
3. From `Backend/backend`, run `python -m alembic upgrade head`, then
   `python run_scan_dev.py` (with the project's virtual environment). It starts
   the OCR worker and FastAPI on port 8000.

Restart the launcher after changing `GEMINI_API_KEY`.

**If a scan stays `queued`:** the worker is not running. Starting only `uvicorn`
runs the API without it. It can also be run alone with
`python -m app.workers.ocr_worker`.

Jobs run one at a time. A browser refresh does not cancel them, and a job whose
worker died is picked up again after `OCR_STALE_SECONDS`, keeping finished pages.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | empty | One key, or several separated by commas |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Vision model |
| `OCR_PAGE_DELAY_SECONDS` | `10` | Pause between pages, to stay under rate limits |
| `OCR_UPLOAD_DIR` | `uploaded_ocr` | Source files shared by API and worker (unless `STORAGE=r2`, see the README) |
| `OCR_WORKER_POLL_SECONDS` | `2` | Delay between checks for queued jobs |
| `OCR_STALE_SECONDS` | `900` | Delay before a dead worker's job is reclaimed |

To check Gemini on a sample image, put it at `.runtime/bangla_sample_page1.png`
and run `python smoke_gemini_vision.py` from `Backend/backend`.
