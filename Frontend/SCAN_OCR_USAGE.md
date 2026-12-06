# Scan questions: queued OCR flow

Upload a PDF or image in **Scan questions**. The page returns immediately with
an import ID, then shows the status and the number of pages completed. It checks
the status every **5 seconds** while the job is active. You can refresh the
browser or open a previous scan; the job continues on the backend.

When OCR completes, the review screen shows proposed questions, options, the
original file and the full extracted text. Correct questionable Bangla, English,
math and MCQ content before saving it to the question bank. Each page shows
whether Gemini Vision or Tesseract produced its text. A page with no questions
adds none; copy from the full text if one was missed.

Open a scan and press **স্ক্যান ও ফাইল মুছুন** to permanently delete the uploaded
file and its OCR result. Questions already saved to the question bank stay. A
scan cannot be deleted while OCR is running.

Every PDF page is OCR'd, including PDFs with embedded text. See
`Backend/backend/SCAN_OCR_SETUP.md` for keys, database and worker commands.
