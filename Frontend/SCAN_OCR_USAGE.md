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

Before pressing OCR, choose the kind of paper: **সাধারণ (MCQ / Short / Broad)** or
**সৃজনশীল (CQ)**. One upload uses one kind; upload a mixed paper's two halves separately.

- In CQ mode each creative question comes back as one card: the stimulus and its parts with their marks. A
  question continued on the next page is joined automatically; **আগের CQ-র সাথে জোড়া লাগান** does it by hand.
  Missing marks are filled with the usual 1+2+3+4 or 2+4+4 and marked for checking.
- Tables come back as tables. Figures are cut out of the page automatically, but the cut is often only
  roughly right on photos: use **✂ আবার কাটুন** under a picture, or **✂ পাতা থেকে ছবি কাটুন** to add one.
- Yellow notes on a card point at things to check, such as Hindi letters in Bangla text, a total other than 10,
  or a figure that could not be cut.

Cut pictures stay in `Backend/backend/uploaded_media/` even if the scan is deleted.

Open a scan and press **স্ক্যান ও ফাইল মুছুন** to permanently delete the uploaded
file and its OCR result. Questions already saved to the question bank stay. A
scan cannot be deleted while OCR is running.

Every PDF page is OCR'd, including PDFs with embedded text. See
`Backend/backend/SCAN_OCR_SETUP.md` for keys, database and worker commands.
