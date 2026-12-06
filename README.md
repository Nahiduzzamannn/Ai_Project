# AI Question Generator (PDF RAG)

A full-stack app for teachers: upload a textbook PDF, find a chapter, let a free AI agent write questions from it, keep them in a question bank, and print shuffled multi-set question papers.

## Features

1. **Upload a PDF.** The text is split into chunks and chapters. Chunks are embedded into **pgvector** and indexed in **Elasticsearch**.
   - Chapters are detected from the PDF's bookmarks, or from "Chapter N / Unit N / Lesson N" headings. You can also add a chapter by page range.
2. **Search for a chapter.** Hybrid search combines Elasticsearch BM25 keyword search with pgvector semantic search, using Reciprocal Rank Fusion. For example, both "Photosynthesis" and "how plants make food" find the right chapter.
3. **AI Question Chat (RAG).** Choose a scope (all documents, one PDF, or one chapter) and chat with the AI. Examples: "Give me 5 MCQ on the Calvin cycle", "make Q2 harder", "summarize this chapter", or ask in Bangla.
   - Every message retrieves the relevant chunks (pgvector + Elasticsearch, fused with RRF) and the AI answers only from them, citing sources like [1] with page numbers.
   - In chapter scope, chunks spread across the whole chapter are added too, so a request like "5 MCQ from this chapter" covers all of it.
   - Questions appear as cards in the chat. Tick the ones you want and save them to the question bank.
   - The chat history is kept in the browser and sent with each request, so follow-ups work.
4. **Question bank.**
   - Add questions by hand, bulk upload them from CSV or JSON, or save AI-generated ones.
   - View them with full-text search (Elasticsearch, typo-tolerant) and filters for type, topic, difficulty, source and document.
   - Edit or delete questions.
5. **Question paper PDF.** Build a paper in one of two ways:
   - pick specific questions from the bank, or
   - ask for "N MCQ + N short + N broad" picked at random, with optional filters.

   You can then:
   - generate **several sets (A, B, C...)**, with question order and MCQ options shuffled per set;
   - add an answer key for each set;
   - give a seed so the same paper can be rebuilt.

6. **Scan printed questions.** In **Scan questions**, upload a PNG/JPG/WebP/TIFF image or PDF (up to 20 MB, 30 pages) and enter the subject. The upload becomes a background job with page progress. Every PDF page is rendered and sent to **Google Gemini Vision**, which returns the page text and structured questions; Tesseract `ben+eng` reads a page when no Gemini key works (text only, split into questions by pattern). The app stores the original file and extracted text and lets the teacher correct the questions before saving them to the question bank. Use **Copy** on a bank question or select questions and **Download Word draft** to edit them in Microsoft Word. Wrap formulas in `$...$` or `$$...$$`: they are rendered in the browser, the question paper PDF and the Word draft.

## Tech Stack

| Part | Technology |
|---|---|
| Frontend | React 19, Vite, Tailwind CSS 4 |
| API | FastAPI, SQLAlchemy, Alembic |
| Database + vector DB | PostgreSQL + **pgvector** |
| Keyword search | **Elasticsearch 8** (optional; falls back to Postgres search if it's not running) |
| Embeddings | **fastembed** `intfloat/multilingual-e5-small` (Bangla and English). It runs locally on CPU, is free, and needs no API key |
| AI agent | **Groq** free API (`openai/gpt-oss-120b`), called through the OpenAI SDK. Any OpenAI-compatible API works, e.g. Google Gemini's free tier |
| PDF | PyMuPDF (reading), ReportLab (question papers) |
| Scan OCR | Google Gemini Vision API; Tesseract `ben+eng` fallback; PyMuPDF and Pillow |
| Math display / export | KaTeX in browser; matplotlib mathtext images in PDF and Word (python-docx) |

## Setup

### 1. Create `.env` and get a free AI API key

Copy `Backend/backend/.env.example` to `Backend/backend/.env` and fill in your database URL.

Then create a free key at https://console.groq.com/keys. There are two ways to add it:

- **In the app (easiest):** start the app, click the red **"AI: no API key"** badge in the header (or **Set AI key** in the chat), paste the key and click Save. The key is checked with the provider first, then saved to `.env`. No restart is needed.
- **By hand:** put it in `Backend/backend/.env`. The backend re-reads `.env` on every AI call, so no restart is needed here either.

```env
DATABASE_URL=postgresql+psycopg2://postgres:your_password@localhost:5432/AI_ML_project
LLM_API_KEY=gsk_your_groq_key
ELASTICSEARCH_URL=http://localhost:9200
```

To use **Google Gemini** (also free) instead, add these lines. Get the key at https://aistudio.google.com/apikey.

```env
LLM_API_KEY=your_gemini_key
LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/
LLM_MODEL=gemini-2.5-flash
```

### 2. Start Elasticsearch (optional but recommended)

> **Local development only.** The settings below turn off Elasticsearch's login and only allow connections from your own computer (`127.0.0.1`). Never use them on a server or expose port 9200 to a network.

**Windows (no Docker):**
1. Download the Elasticsearch 8 zip from https://www.elastic.co/downloads/elasticsearch and extract it.
2. Add these lines to `config/elasticsearch.yml`:

   ```yaml
   xpack.security.enabled: false
   discovery.type: single-node
   network.host: 127.0.0.1
   ```
3. Run `bin\elasticsearch.bat`.

**Docker:**

```bash
docker run -d --name es -p 127.0.0.1:9200:9200 -e discovery.type=single-node -e xpack.security.enabled=false -e ES_JAVA_OPTS="-Xms1g -Xmx1g" docker.elastic.co/elasticsearch/elasticsearch:8.19.3
```

If you start Elasticsearch after data already exists, copy that data in with `POST /api/v1/search/sync`.

### 3. Backend

Install [Tesseract](https://tesseract-ocr.github.io/tessdoc/Installation.html) and the official [Bengali (`ben`) and English (`eng`) data](https://tesseract-ocr.github.io/tessdoc/Data-Files) first. On Windows the app also checks `C:\Program Files\Tesseract-OCR\tesseract.exe`. Put language files in Tesseract's `tessdata` directory, or in a local `.runtime/tessdata` directory at the repository root. OCR works offline once installed.

For Scan questions, add a free Gemini key (`GEMINI_API_KEY`) to `.env`; see
[Backend/backend/SCAN_OCR_SETUP.md](Backend/backend/SCAN_OCR_SETUP.md). Then run (Windows):

```powershell
cd Backend
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
cd backend
..\.venv\Scripts\python.exe -m alembic upgrade head
..\.venv\Scripts\python.exe run_scan_dev.py
```

On Linux or macOS use `../.venv/bin/python` in place of `..\.venv\Scripts\python.exe`.

The first textbook upload downloads the embedding model (about 470 MB), once. The
development launcher starts the OCR worker and FastAPI in one backend terminal.
If you uploaded PDFs with an earlier embedding model, press **Re-index** on each.

API docs: http://localhost:8000/docs

### 4. Frontend

```bash
cd Frontend
npm.cmd install
npm.cmd run dev
```

Open http://localhost:5173. The header shows whether the API, Elasticsearch and the AI key are working.

## API Overview

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/health` | Status of the API, Elasticsearch and the AI agent |
| POST | `/api/v1/settings/llm` | Check an AI key (`{api_key, provider: "groq"\|"gemini"}`) and save it to `.env`. Only accepted from localhost |
| POST | `/api/v1/search/sync` | Copy all data from Postgres into Elasticsearch |
| POST | `/api/v1/documents/upload` | Upload a PDF. It is chunked and chapter-split, then embedded and indexed |
| GET | `/api/v1/documents` | List documents |
| POST | `/api/v1/documents/{id}/reindex` | Rebuild embeddings, chapters and indexes |
| DELETE | `/api/v1/documents/{id}` | Delete a document |
| GET | `/api/v1/documents/search?q=` | Semantic chunk search (pgvector) |
| GET/POST | `/api/v1/documents/{id}/chapters` | List chapters, or add one by page range |
| GET | `/api/v1/chapters/search?q=&document_id=` | Hybrid chapter search |
| GET/DELETE | `/api/v1/chapters/{id}` | Chapter text, or delete the chapter |
| POST | `/api/v1/chat` | RAG chat: `{messages, chapter_id?, document_id?}` returns `{reply, questions, sources}` |
| POST | `/api/v1/chapters/{id}/generate-questions` | One-shot question generation, without chat |
| GET | `/api/v1/questions` | List questions, with search and filters |
| POST | `/api/v1/questions` · `/questions/bulk` | Add one question · add many |
| POST | `/api/v1/questions/upload` | Bulk import from CSV or JSON |
| GET | `/api/v1/questions/template.csv` | CSV template |
| PUT/DELETE | `/api/v1/questions/{id}` | Edit or delete a question |
| POST | `/api/v1/questions/paper` | Build the multi-set shuffled question paper PDF |
| POST | `/api/v1/ocr/imports` | Upload image/PDF (`file`, `subject`); return a queued import ID immediately |
| GET | `/api/v1/ocr/imports` · `/ocr/imports/{id}` · `/ocr/imports/{id}/file` | List scans, check status and page progress, review results, and view the original file |
| POST | `/api/v1/ocr/imports/{id}/questions` | Save corrected questions from a scan |
| POST | `/api/v1/questions/word` | Download selected questions as an editable `.docx` |

### CSV format for question upload

```csv
text,qtype,options,answer,marks,difficulty,topic
What is the powerhouse of the cell?,mcq,Nucleus|Mitochondria|Ribosome|Golgi body,Mitochondria,1,easy,Cell Biology
Plants make food by photosynthesis.,true_false,,True,1,easy,Plants
Define osmosis.,short,,Movement of water across a membrane...,2,medium,Cell Biology
```

`qtype` is one of `mcq`, `true_false`, `short`, `broad` or `cq`. A JSON upload is a list of objects with the same fields, where `options` is an array.

### Creative questions (সৃজনশীল / CQ)

A `cq` question has a stimulus (`text`) and 2 to 6 `parts`, each `{"label": "ক", "text": "...", "marks": 2, "answer": null}`.
Its marks are the sum of the parts. Add one in **Question Bank** (type **CQ**) or import it from JSON; CSV cannot
hold parts. On the paper the parts keep their order. **Answer any** counts only that many creative questions in the
full marks and needs them all to carry the same marks; write the matching instruction in **Instructions**.

To scan them, choose **সৃজনশীল (CQ)** in **Scan questions** before uploading; see `Frontend/SCAN_OCR_USAGE.md`.

After pulling this version, update the database once and restart the backend (the scan worker does not reload itself):

```bash
cd Backend/backend && ../.venv/bin/alembic upgrade head
```

### Pictures and tables in questions

In **Question Bank**, use **+ Image** and **+ Table** while adding or editing a question. A table is written
as a Markdown pipe table inside the question text; a picture appears as `![](media:<name>.png)` and its file is
stored in `Backend/backend/uploaded_media/` (or the R2 bucket, see below). Both are shown in the browser, the question paper PDF and the Word
draft. Merged table cells are not supported. Deleting a question keeps its pictures. Back up this folder
together with the database.

### Where uploaded files are kept

Textbook PDFs, scanned papers and question pictures are files, kept by `app/services/storage.py`. By default they
go to three folders next to the backend (`uploaded_pdfs/`, `uploaded_ocr/`, `uploaded_media/`). On a server whose
disk is wiped at every deploy, keep them in a Cloudflare R2 bucket (any S3-compatible bucket works) by putting
this in `.env`:

```
STORAGE=r2
R2_ACCOUNT_ID=...
R2_BUCKET=...
R2_ACCESS_KEY_ID=...
R2_SECRET_ACCESS_KEY=...
```

The API and the scan worker must use the same setting. To move the files you already have, run
`python upload_files_to_r2.py` once from `Backend/backend` (it skips files that are already in the bucket).
The database holds only file names, so nothing in it changes. Create the bucket and an API token with
read and write rights in the Cloudflare dashboard (R2 > Manage API tokens).

### Password

For a server that anyone on the internet can reach, set one shared password in the backend's `.env`:

```
APP_PASSWORD=choose-a-long-one
```

The app then shows a login page first. Everything except `/health` and the login itself is refused without it,
and a login lasts 30 days in that browser (**Log out** is in the header). Ten wrong passwords within five
minutes pause all logins for a few minutes. Changing the password signs everybody out. With no `APP_PASSWORD`
(as on your own PC) nothing is locked. There are no separate user accounts. Use HTTPS on a server, because the
password and the token travel with every request.

### Putting it on a free server

A setup that costs nothing, with Question Bank, Scan and Question Paper (no document search or AI chat, which
need an embedding model that does not fit in a small server's memory):

| Part | Where |
|---|---|
| Database | Neon (create a project, copy its connection string into `DATABASE_URL`) |
| Files | Cloudflare R2 (see **Where uploaded files are kept**) |
| Backend | Render web service |
| Frontend | Cloudflare Pages |

1. **Render** (New > Web Service, from this repository). Root directory `Backend/backend`. Build command
   `pip install -r requirements.txt`. Start command
   `alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Environment variables:
   `DATABASE_URL`, `APP_PASSWORD`, `STORAGE=r2` and the four `R2_*` values, `GEMINI_API_KEY`, `LLM_API_KEY`,
   `ENABLE_EMBEDDINGS=false`, `RUN_OCR_WORKER=true`, and `CORS_ORIGINS` (set it after step 2). Set the AI key
   here, not in the app: the server's `.env` file is wiped at every deploy. Pin Python with `PYTHON_VERSION`
   (the project is tested on 3.12).
2. **Cloudflare Pages** (Create > Pages > connect the repository). Root directory `Frontend`, build command
   `npm run build`, output directory `dist`, and the variable `VITE_API_BASE_URL` set to the Render address.
   The variable is read while building, so change it and build again to point somewhere else.
3. Put the Pages address into `CORS_ORIGINS` on Render.

`ENABLE_EMBEDDINGS=false` makes document search, AI chat and chapter questions answer "turned off", and the
frontend hides the Documents and AI Question Chat tabs. `RUN_OCR_WORKER=true` runs the scan worker inside the API
process, because Render's free plan has no background workers; on your own PC keep using `run_scan_dev.py`.

Limits of the free plan: Render stops the service after 15 minutes without requests and takes about a minute to
start it again; scans only move while the service is awake. A scan that was running when it stopped carries on
from its last finished page, but only after `OCR_STALE_SECONDS` (15 minutes by default) have passed.

## Notes

- OCR output needs teacher review, especially handwritten text and math expressions. Neither Gemini nor Tesseract guarantees equation transcription; fix the LaTeX while correcting a question. Scan questions OCR runs on every PDF page, regardless of embedded text, and **page images are sent to Google** when a Gemini key is set.
- The PDF and Word exports do not render `\ce{}` chemistry, `\begin{...}` environments or Bangla inside a formula; those stay as typed. Formulas in the Word draft are pictures.
- Free AI tiers have rate limits. `LLM_CONTEXT_CHARS` (default 12000) caps how much chapter text is sent per request.

## Security

- **Never commit `.env`.** It holds your API key and database password. `.gitignore` already excludes it; only `.env.example` (placeholders only) is in the repository.
- **Keep the app on your own computer.** The app has no login, so anyone who can reach the API can read, change or delete documents and questions. The run commands above listen on `localhost` only. Don't start the backend with `--host 0.0.0.0` or put it on the internet without adding authentication first.
- **If an API key leaks** (for example, it gets pushed to GitHub), delete it in the Groq or Google console straight away and create a new one.
- Use a strong database password, not a default like `12345`.
