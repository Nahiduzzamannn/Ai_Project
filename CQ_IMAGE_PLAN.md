# Plan: প্রশ্নে ছবি, সারণি আর সৃজনশীল প্রশ্ন (CQ)

অবস্থা: **অনুমোদিত (সব ★ প্রস্তাব, CQ আলাদা ধরন)। ধাপ ১–৩ শেষ, ধাপ ৪ বাকি।**

## ১. এখন কী আছে

- প্রশ্নের ধরন ৪টা: `mcq`, `true_false`, `short`, `broad`। CQ ধরন নেই।
- Scan prompt-এর ৪ নম্বর নিয়ম CQ-কে ভেঙে আলাদা `short` (ক, খ) আর `broad` (গ, ঘ) প্রশ্ন বানায়, প্রতিটায় উদ্দীপক আবার লেখে।
- ছবি রাখার কোনো ব্যবস্থা নেই। Browser, PDF, Word কোথাও সারণি আঁকা হয় না।

## ২. যে পরীক্ষা করা হয়েছে

বানানো (synthetic) একটা পরিষ্কার page, `gemini-3.5-flash-lite`, ১টা request:

- ২টা CQ (৩ অংশ: ২+৪+৪; ৪ অংশ: ১+২+৩+৪) অংশ ও নম্বর সহ ঠিক এসেছে।
- সারণি Markdown table হিসেবে সংখ্যা সহ ঠিক এসেছে।
- ত্রিভুজের চিত্রের bounding box দিয়ে কাটা ছবি নিখুঁত হয়েছে।
- ভুল: "পরীক্ষার্থী" শব্দে দেবনাগরী অক্ষর ঢুকেছে। Review লাগবেই।
- যাচাই হয়নি: মোবাইলে তোলা বাঁকা বা অস্পষ্ট ছবি, হাতে আঁকা চিত্র, এক page-এ অনেক চিত্র।
- matplotlib mathtext `pmatrix` ও `cases` আঁকতে পারে না। ভগ্নাংশ, integral, vector, কোণ পারে।

## ৩. প্রস্তাবিত design

### Data

- `qtype = "cq"`। `questions.text` = উদ্দীপক।
- নতুন column `questions.parts` (JSON, nullable): `[{"label": "ক", "text": "...", "marks": 1, "answer": null}]`। অংশ ২ থেকে ৬টা। প্রশ্নের `marks` = অংশগুলোর যোগফল।
- নতুন column `ocr_imports.mode` (`general` | `cq`, default `general`)।
- Alembic migration, শুধু column যোগ: `parts` (ধাপ ২-এ হয়েছে), `mode` (ধাপ ৩-এ)। পুরনো data অপরিবর্তিত।
- ছবি: `Backend/backend/uploaded_media/<uuid>.png` (gitignore)। লেখার ভেতরে `![](media:<uuid>.png)`। উদ্দীপক, অংশ, option, উত্তর সব জায়গায় চলে।
- সারণি: লেখার ভেতরে Markdown pipe table। Cell-এ `$...$` চলে।

### Backend

| File | পরিবর্তন |
|---|---|
| `models/question.py`, `models/ocr_import.py`, নতুন migration | `parts`, `mode` |
| `schemas/question.py` | `cq` ধরন, parts যাচাই, marks যোগফল, `num_cq`, উত্তর দেওয়ার সংখ্যা |
| নতুন `api/v1/media.py` | ছবি upload ও serve; ধরন, আকার ও file নাম যাচাই |
| `api/v1/ocr.py` | `mode` নেওয়া; page ছবি দেওয়া; হাতে crop |
| `services/ocr_service.py` | আলাদা CQ prompt; চিত্র কেটে রাখা; দুই page-এর CQ জোড়া |
| `workers/ocr_worker.py` | `mode` অনুযায়ী prompt |
| নতুন content parser (`math_render.py`-র পাশে) | লেখা → অনুচ্ছেদ, সারণি, ছবি; PDF ও Word দুটোই ব্যবহার করবে |
| `services/paper_service.py` | CQ section, অংশ ও নম্বর, ছবি, সারণি, answer key |
| `api/v1/questions.py` | Word export-এ ছবি, সারণি, CQ; JSON import-এ `parts` |
| `services/search_service.py` | CQ অংশ index; ছবির token বাদ |
| `services/llm_service.py`, `rag_service.py` | (ধাপ ৪) CQ বানানোর আলাদা prompt |

### Frontend

| File | পরিবর্তন |
|---|---|
| `ui.jsx` (`RichText`, `QuestionView`), `constants.js` | ছবি, সারণি, CQ দেখানো |
| `OcrTab.jsx` | upload-এর আগে ধরন বাছাই; CQ review; চিত্র দেখা, বদলানো, হাতে কাটা |
| `QuestionBankTab.jsx` | CQ form; ছবি যোগ; সারণি preview; filter |
| `PaperTab.jsx` | CQ সংখ্যা, কয়টার উত্তর দিতে হবে |
| `ChatTab.jsx` | (ধাপ ৪) CQ দেখানো ও save |

### LaTeX, matplotlib, PDF, Word

- LaTeX: browser-এ KaTeX আগের মতো।
- matplotlib: শুধু ফর্মুলার জন্য। চিত্র মূল page থেকে কাটা হবে, সারণি আঁকবে PDF/Word নিজে।
- PDF: reportlab `Table` ও ছবি; চওড়া হলে page অনুযায়ী ছোট হবে।
- Word: আসল Word table ও picture।
- নতুন dependency লাগবে না (প্রস্তাবিত option-গুলো নিলে)।

## ৪. ধাপ

1. ছবি ও সারণি: রাখা, দেখানো, Question Bank-এ যোগ, PDF/Word।
2. CQ ধরন: migration, Question Bank form, paper, Word, search।
3. Scan: ধরন বাছাই, CQ prompt, auto crop ও হাতে crop, review।
4. AI দিয়ে CQ বানানো।

প্রতিটা ধাপে unit test, আলাদা test database-এ browser যাচাই। Commit শুধু বললে।

## ৫. সিদ্ধান্ত দরকার (★ = প্রস্তাব)

**CQ কীভাবে রাখা হবে (সিদ্ধান্ত বাকি):** ★ক) আলাদা `cq` ধরন, এক CQ = এক সারি, `parts`। খ) এখনকার মতো `short`/`broad`, সাথে উদ্দীপক ও group; অংশ আলাদা করে খোঁজা যাবে, কিন্তু paper-এ একসাথে রাখার বাড়তি logic ও নতুন table লাগবে। গ) `broad`-এর ভেতরে `parts`; আসল broad আর CQ মিশে যাবে।

পটভূমি: `short`/`broad` প্রথম থেকেই সাধারণ ধরন (`a532e5f`, ২২ অক্টোবর ২০২৬), OCR আসার আগে। Gemini migration (`f17541a`, ১৪ নভেম্বর) CQ-কে এদুটোতে ভাগ করার নিয়ম যোগ করে।

1. **ধরন বাছাই ও মিশ্র paper:** ★ক) "সাধারণ (MCQ/Short/Broad)" ও "সৃজনশীল (CQ)", এক upload-এ এক ধরন। খ) তৃতীয় "মিশ্র" option (ভুল বেশি হওয়ার ঝুঁকি)।
2. **পুরনো prompt: ঠিক হয়েছে (ক)।** MCQ-তেও চিত্র ও সারণি থাকে, তাই বর্তমান prompt-এ চিত্র ও সারণির নিয়ম যোগ হবে (প্রশ্ন ও option দুই জায়গায়)। বাকি নিয়ম অপরিবর্তিত। চিত্র/সারণি/LaTeX-এর নিয়ম code-এ একবার লিখে দুই prompt-এ ব্যবহার হবে।
3. **চিত্র নেওয়া:** ★ক) auto crop + হাতে ঠিক করা। খ) শুধু হাতে। গ) পুরো page জুড়ে দেওয়া।
4. **ছবি কোথায়:** ★ক) folder + লেখার ভেতরে token। খ) database-এ। গ) folder + আলাদা column, ছবি সবসময় লেখার নিচে।
5. **সারণি:** ★ক) Markdown table; merged cell হবে না, জটিল হলে ছবি হিসেবে কাটা। খ) আলাদা grid editor (কাজ অনেক বেশি)। গ) সবসময় ছবি (edit করা যাবে না)।
6. **CQ নম্বর ছাপা না থাকলে:** ★ক) অংশ ৪টা হলে ১,২,৩,৪; ৩টা হলে ২,৪,৪; অন্য হলে ফাঁকা; teacher ঠিক করবেন। খ) সবসময় ফাঁকা।
7. **CQ দুই page-এ ভাগ হলে:** ★ক) উদ্দীপক ছাড়া অংশ আগের CQ-তে জোড়া + হাতে জোড়ার বাটন। খ) পুরো PDF এক request-এ (ধীর, timeout ঝুঁকি)। গ) শুধু হাতে।
8. **Paper-এ "যেকোনো ৫টির উত্তর দাও":** ★ক) সংখ্যা দেওয়ার ঘর; পূর্ণমান সেই অনুযায়ী (সব CQ-র নম্বর সমান ধরে)। খ) সব CQ-র যোগফলই পূর্ণমান।
9. **AI দিয়ে CQ বানানো:** ★ক) ধাপ ৪ হিসেবে। খ) আপাতত বাদ।
10. **Matrix / `cases` ফর্মুলা PDF-Word-এ:** ★ক) review-এ সতর্ক করা, দরকারে ছবি হিসেবে কাটা। খ) PDF headless Chromium দিয়ে বানানো (বড় পরিবর্তন, নতুন ভারী dependency, Word তাতে ঠিক হবে না)। গ) পুরো TeX install (কয়েক GB, sudo লাগবে)।

## ৬. ধরে নেওয়া সীমা

- CQ অংশ কখনো shuffle হবে না, শুধু CQ-র ক্রম।
- প্রশ্ন বা scan মুছলেও কাটা ছবি থাকবে (অন্য প্রশ্ন একই ছবি ব্যবহার করতে পারে)।
- CSV import-এ CQ ও ছবি থাকবে না।
- Review-এ দেবনাগরী অক্ষর পেলে সতর্কতা দেখানো হবে।
- আগে ভেঙে save হওয়া CQ নিজে থেকে জোড়া লাগবে না।
- Login নেই, তাই ছবিও যে কেউ দেখতে পারবে।

## ৭. আপনার sample (`~/Downloads/Questions`) দিয়ে বর্তমান scan-এর ফল (ধাপ ৩-এ ঠিক করতে হবে)

- `math cq 5.jpeg`: ৪টা CQ ভেঙে ১২টা `short`/`broad`; সারণি সাধারণ লাইনে পরিণত।
- `math cq 1.jpeg`: ১১টা CQ ভেঙে ৩৩টা প্রশ্ন, উদ্দীপক বারবার।
- `math 6.jpeg` (MCQ): ১৬টা প্রশ্ন; ২৭টা লেখা/option-এ LaTeX `$` ছাড়া এসেছে (কাঁচা `\frac` দেখায়); চিত্রের জায়গায় `[চিত্র]`।
  Prompt-এ `$` বাধ্যতামূলক করতে হবে, আর code-এও `$` না থাকলে ধরতে হবে।
- দেওয়া sample-এ বাংলা CQ-র কোনো page নেই।

## ৮. ধাপ ৩-এর পর একই sample-এ ফল

- `math cq 5`: ১২টার বদলে ৪টা CQ; সারণি table আকারে।
- `math cq 1`: ৩৩টার বদলে ১১টা CQ; `math cq 4`: ৯টা CQ।
- `math 6`: ১৬টা MCQ, ৪টা চিত্র নিজে কাটা, `$` ছাড়া LaTeX শূন্য।
- সীমা: ছবি তোলা page-এ auto crop-এ label কাটা পড়ে বা পাশের লেখা ঢোকে; বাংলা ৪ প্রায়ই 8 পড়ে
  (২+৮+৮ নিজে ঠিক হয়, অন্য ক্ষেত্রে সতর্কতা দেখায়); একই ছবির ফল প্রতিবার হুবহু এক হয় না।
- আসল বাংলা CQ page দিয়ে এখনো যাচাই হয়নি (শুধু বানানো page)।
