import { useEffect, useState, useRef } from "react";
import { api } from "../api";
import { Alert, Button, Card, Field, QuestionView, RichText, Toast } from "./ui";
import { CQ_PRESETS, inputClass } from "./constants";
import { FIGURE_MISSING, cleanParts, imageNames, placeFigure, presetParts, replaceImage, totalMarks } from "./content";
import { CQParts, CropDialog, TextTools } from "./editors";

const SCAN_MODES = [
  ["general", "সাধারণ (MCQ / Short / Broad)"],
  ["cq", "সৃজনশীল (CQ)"],
];

const allText = (q) => [q.text, q.optionsText, ...(q.parts || []).flatMap((p) => [p.text, p.answer])].join("\n");

// Things the teacher should look at before saving
function warnings(q) {
  const text = allText(q);
  return [
    // Devanagari letters; the danda marks (U+0964, U+0965) are also used in Bangla
    /[\u0900-\u0963\u0966-\u097F]/.test(text) && "হিন্দি অক্ষর ঢুকে গেছে, বানান মিলিয়ে নিন।",
    /\\begin\{/.test(text) && "Matrix বা cases ফর্মুলা PDF/Word-এ ছাপা হবে না; পাতা থেকে ছবি হিসেবে কেটে দিন।",
    text.includes(FIGURE_MISSING) && "একটি চিত্র কাটা যায়নি; \"পাতা থেকে ছবি কাটুন\" দিয়ে যোগ করুন।",
    q.qtype === "cq" && totalMarks(q.parts) !== 10 && `মোট নম্বর ${totalMarks(q.parts)}, সাধারণত ১০ হয়; ৪-কে 8 পড়ল কিনা মিলিয়ে নিন।`,
    q.marks_fixed && "৪ নম্বর 8 হিসেবে পড়া হয়েছিল; 4 করে দেওয়া হয়েছে, পাতার সাথে মিলিয়ে নিন।",
    q.marks_guessed && "কিছু নম্বর পাতায় পাওয়া যায়নি, সাধারণ নিয়মে বসানো হয়েছে; মিলিয়ে নিন।",
  ].filter(Boolean);
}

function SubjectCombobox({ value, onChange, topics = [] }) {
  const [open, setOpen] = useState(false);
  const containerRef = useRef(null);

  useEffect(() => {
    function handleClickOutside(e) {
      if (containerRef.current && !containerRef.current.contains(e.target)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  const filtered = topics.filter((t) =>
    t.toLowerCase().includes((value || "").toLowerCase())
  );

  return (
    <div ref={containerRef} className="relative">
      <div className="relative">
        <input
          type="text"
          className={`${inputClass} pr-8`}
          value={value}
          onChange={(e) => {
            onChange(e.target.value);
            setOpen(true);
          }}
          onFocus={() => {
            if (topics.length > 0) setOpen(true);
          }}
          placeholder="যেমন: বাংলা"
          required
        />
        {topics.length > 0 && (
          <button
            type="button"
            onClick={() => setOpen((prev) => !prev)}
            className="absolute right-1.5 top-1/2 -translate-y-1/2 text-gray-400 hover:text-gray-600 text-xs p-1.5 focus:outline-none"
            title="পূর্ববর্তী বিষয়ের তালিকা"
          >
            ▼
          </button>
        )}
      </div>

      {open && topics.length > 0 && (
        <div className="absolute left-0 right-0 top-full mt-1.5 z-50 max-h-48 overflow-y-auto bg-white border border-gray-300 rounded-lg shadow-xl py-1">
          {filtered.length > 0 ? (
            filtered.map((t) => (
              <button
                key={t}
                type="button"
                className={`w-full text-left px-3 py-2 text-sm hover:bg-blue-50 transition-colors ${
                  value === t ? "bg-blue-50 font-semibold text-blue-700" : "text-gray-700"
                }`}
                onClick={() => {
                  onChange(t);
                  setOpen(false);
                }}
              >
                {t}
              </button>
            ))
          ) : (
            <div className="px-3 py-2 text-xs text-gray-400 italic">
              নতুন বিষয় হিসেবে যোগ হবে: "{value}"
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export default function OcrTab({ onSaved }) {
  const [file, setFile] = useState(null);
  const [subject, setSubject] = useState("বাংলা");
  const [mode, setMode] = useState("general");
  const [cropping, setCropping] = useState(null); // { page, change } while cutting a picture
  const [availableTopics, setAvailableTopics] = useState([]);
  const [imports, setImports] = useState([]);
  const [current, setCurrent] = useState(null);
  const [candidates, setCandidates] = useState([]);
  const [cardErrors, setCardErrors] = useState({});
  const [toast, setToast] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const activeImportId = current?.id;
  const activeImportStatus = current?.status;

  useEffect(() => {
    // 1. Load imports (do NOT auto-select finished jobs so initial view is clean)
    api.listOcrImports().then((items) => {
      setImports(items);
      const activeJob = items.find((it) => ["queued", "processing"].includes(it.status));
      if (activeJob) {
        api.getOcrImport(activeJob.id).then((row) => {
          showImport(row);
          setMessage(`OCR চলছে (${row.processed_pages}/${row.total_pages} পৃষ্ঠা)...`);
        }).catch(() => {});
      }
    }).catch(() => {});

    // 2. Load previously used topics only from teacher's database
    api.listTopics().then((res) => {
      if (Array.isArray(res)) {
        const cleanTopics = res.filter(Boolean);
        setAvailableTopics(cleanTopics);
        if (cleanTopics.length > 0) {
          setSubject(cleanTopics[0]);
        }
      }
    }).catch(() => {});
  }, []);

  useEffect(() => {
    if (!activeImportId || !["queued", "processing"].includes(activeImportStatus)) return;
    let active = true;
    let timer;
    let controller;
    async function poll() {
      controller = new AbortController();
      try {
        const row = await api.getOcrImport(activeImportId, controller.signal);
        if (!active) return;
        setError("");

        // Keep "আগের স্ক্যান" buttons updated in real-time
        setImports((prev) =>
          prev.map((item) =>
            item.id === row.id
              ? { ...item, status: row.status, processed_pages: row.processed_pages, total_pages: row.total_pages }
              : item
          )
        );

        if (row.status === "completed") {
          showImport(row);
          setMessage("OCR সফলভাবে সম্পন্ন হয়েছে! নিচে প্রশ্নগুলো দেখে নিন এবং সংশোধন করুন।");
          setToast({ message: "OCR সফলভাবে সম্পন্ন হয়েছে! নিচে প্রশ্নগুলো দেখুন।", kind: "success" });
        } else if (row.status === "processing") {
          setCurrent(row);
          setMessage(`OCR চলছে (${row.processed_pages}/${row.total_pages} পৃষ্ঠা)... অনুগ্রহ করে অপেক্ষা করুন।`);
        } else if (row.status === "failed") {
          setCurrent(row);
          setMessage("");
          setError(row.error || "OCR ব্যর্থ হয়েছে।");
          setToast({ message: row.error || "OCR ব্যর্থ হয়েছে।", kind: "error" });
        } else {
          setCurrent(row);
        }

        if (!["queued", "processing"].includes(row.status)) {
          api.listOcrImports().then((items) => { if (active) setImports(items); }).catch(() => {});
          return;
        }
      } catch (err) {
        if (active && err.name !== "AbortError") setError(err.message);
      }
      if (active) timer = setTimeout(poll, 5000);
    }
    timer = setTimeout(poll, 5000);
    return () => { active = false; clearTimeout(timer); controller?.abort(); };
  }, [activeImportId, activeImportStatus]);

  function showImport(row) {
    setCurrent(row);
    setCardErrors({});
    setCandidates((row.candidates || []).map((q, i) => ({
      ...q,
      key: i,
      selected: true,
      optionsText: (q.options || []).join("\n"),
      answer: q.answer || null,
      parts: q.qtype === "cq" ? q.parts.map((p) => ({ ...p, marks: p.marks ?? "", answer: p.answer || "" })) : undefined,
    })));
    setImports((prev) =>
      prev.map((item) =>
        item.id === row.id
          ? { ...item, status: row.status, processed_pages: row.processed_pages, total_pages: row.total_pages }
          : item
      )
    );
  }

  function handleFileSelect(selectedFile) {
    setFile(selectedFile);
    // Instantly reset selection & messages so screen is clean for the new upload
    setCurrent(null);
    setCandidates([]);
    setCardErrors({});
    setError("");
    setMessage("");
  }

  function handleToggleImport(id) {
    if (current?.id === id) {
      // Toggle off / deselect
      setCurrent(null);
      setCandidates([]);
      setCardErrors({});
      setError("");
      setMessage("");
    } else {
      openImport(id);
    }
  }

  async function upload(e) {
    e.preventDefault();
    setBusy(true); setError(""); setMessage(""); setCardErrors({});
    try {
      const row = await api.createOcrImport(file, subject.trim(), mode);
      showImport(row);
      setMessage("ফাইল গ্রহণ করা হয়েছে। OCR শুরু হওয়ার অপেক্ষায় আছে...");
      const updatedList = await api.listOcrImports();
      setImports(updatedList);
    } catch (err) {
      setError(err.message);
      setToast({ message: err.message, kind: "error" });
    } finally {
      setBusy(false);
    }
  }

  async function openImport(id) {
    setError("");
    setMessage("");
    setCardErrors({});
    try {
      const row = await api.getOcrImport(id);
      showImport(row);
      if (row.status === "completed") {
        setMessage("OCR সম্পন্ন হয়েছে। নিচে প্রশ্নগুলো দেখে নিন।");
      } else if (["queued", "processing"].includes(row.status)) {
        setMessage(`OCR চলছে (${row.processed_pages}/${row.total_pages} পৃষ্ঠা)...`);
      }
    } catch (err) {
      setError(err.message);
      setToast({ message: err.message, kind: "error" });
    }
  }

  async function deleteImport() {
    const { id, filename } = current;
    if (!confirm(`"${filename}" স্ক্যানের ফাইল ও OCR ফলাফল স্থায়ীভাবে মুছে যাবে। Question Bank-এ save করা প্রশ্ন থেকে যাবে। মুছবেন?`)) return;
    setBusy(true); setError("");
    try {
      await api.deleteOcrImport(id);
      setImports((prev) => prev.filter((item) => item.id !== id));
      setCurrent(null);
      setCandidates([]);
      setCardErrors({});
      setMessage("");
      setToast({ message: "স্ক্যানটি মুছে ফেলা হয়েছে।", kind: "success" });
    } catch (err) {
      setError(err.message);
      setToast({ message: err.message, kind: "error" });
    } finally {
      setBusy(false);
    }
  }

  function update(key, field, value) {
    setCandidates((items) =>
      items.map((q) => {
        if (q.key !== key) return q;
        const updated = { ...q, [field]: value };
        if (field === "qtype" && value === "cq" && !q.parts?.length) updated.parts = presetParts(CQ_PRESETS[0]);
        // Clear error if now valid
        if (cardErrors[key]) {
          if (field === "qtype" && value !== "mcq") {
            setCardErrors((prev) => { const n = { ...prev }; delete n[key]; return n; });
          } else if (field === "optionsText") {
            const count = value.split("\n").map((o) => o.trim()).filter(Boolean).length;
            if (count >= 2) {
              setCardErrors((prev) => { const n = { ...prev }; delete n[key]; return n; });
            }
          }
        }
        return updated;
      })
    );
  }

  // `change` gets the latest card, so a slow upload does not undo typing
  function editCandidate(key, change) {
    setCandidates((items) => items.map((q) => (q.key === key ? { ...q, ...change(q) } : q)));
    setCardErrors((prev) => { const n = { ...prev }; delete n[key]; return n; });
  }

  const cutFor = (q) => (change) => setCropping({ page: q.page, change });

  function recut(q, name) {
    setCropping({
      page: q.page,
      done: (token) => setCandidates((items) => {
        // the answer may be the very option that holds the picture, so swap both
        return items.map((card) => replaceImage(card, name, token));
      }),
    });
  }

  // A question split by a page break that the scan did not join by itself
  function joinWithPrevious(index) {
    setCandidates((items) => {
      const previous = items[index - 1];
      const next = items[index];
      const joined = {
        ...previous,
        text: [previous.text, next.text].filter((t) => t.trim()).join("\n"),
        parts: [...previous.parts, ...next.parts],
        marks_guessed: previous.marks_guessed || next.marks_guessed,
        marks_fixed: previous.marks_fixed || next.marks_fixed,
      };
      return [...items.slice(0, index - 1), joined, ...items.slice(index + 1)];
    });
    setCardErrors({});
  }

  function addCandidate() {
    setCandidates((items) => [
      ...items,
      {
        key: Date.now(),
        page: current?.total_pages || 1,
        text: "",
        qtype: current?.mode === "cq" ? "cq" : "short",
        parts: current?.mode === "cq" ? presetParts(CQ_PRESETS[0]) : undefined,
        optionsText: "",
        selected: true,
        answer: null,
      },
    ]);
  }

  function removeCandidate(key) {
    setCandidates((items) => items.filter((q) => q.key !== key));
    setCardErrors((prev) => { const n = { ...prev }; delete n[key]; return n; });
  }

  async function save() {
    const selected = candidates.filter((q) => q.selected && (q.text.trim() || (q.qtype === "cq" && cleanParts(q.parts).length)));
    if (!selected.length) {
      const msg = "Save করার জন্য অন্তত একটি প্রশ্ন বেছে নিন।";
      setError(msg);
      setToast({ message: msg, kind: "warning" });
      return;
    }

    // Client-side pre-validation: check every MCQ for at least 2 options
    const newErrors = {};
    let firstErrorCandidate = null;
    let firstErrorIndex = -1;

    for (let i = 0; i < selected.length; i++) {
      const q = selected[i];
      if (q.qtype === "cq") {
        const parts = cleanParts(q.parts);
        const problem = !q.text.trim() ? "উদ্দীপক লিখুন (অথবা আগের প্রশ্নের সাথে জোড়া লাগান)।"
          : parts.length < 2 || parts.length > 6 ? "CQ-তে ২ থেকে ৬টি অংশ থাকতে হবে।"
          : parts.some((p) => !p.text || !(p.marks > 0)) ? "প্রতিটি অংশে লেখা ও নম্বর দিন।"
          : "";
        if (problem) {
          newErrors[q.key] = problem;
          if (!firstErrorCandidate) {
            firstErrorCandidate = q;
            firstErrorIndex = candidates.findIndex((c) => c.key === q.key);
          }
        }
      }
      if (q.qtype === "mcq") {
        const validOptions = (q.optionsText || "").split("\n").map((o) => o.trim()).filter(Boolean);
        if (validOptions.length < 2) {
          newErrors[q.key] = "MCQ প্রশ্নের জন্য অন্তত ২টি অপশন থাকা আবশ্যক (প্রতি লাইনে একটি লিখুন)।";
          if (!firstErrorCandidate) {
            firstErrorCandidate = q;
            firstErrorIndex = candidates.findIndex((c) => c.key === q.key);
          }
        }
      }
    }

    if (firstErrorCandidate) {
      setCardErrors(newErrors);
      const friendlyNum = firstErrorIndex >= 0 ? firstErrorIndex + 1 : "চিহ্নিত";
      const errorMsg = `প্রশ্ন ${friendlyNum}-এ সমস্যা: ${newErrors[firstErrorCandidate.key]}`;
      setError(errorMsg);
      setToast({ message: errorMsg, kind: "error" });
      const el = document.getElementById(`ocr-candidate-${firstErrorCandidate.key}`);
      if (el) {
        el.scrollIntoView({ behavior: "smooth", block: "center" });
      }
      return;
    }

    setCardErrors({});
    const questions = selected.map((q) => ({
      text: q.text.trim(),
      qtype: q.qtype,
      options: q.qtype === "mcq" ? q.optionsText.split("\n").map((o) => o.trim()).filter(Boolean) : null,
      answer: q.qtype !== "cq" && q.answer ? q.answer.trim() : null,
      parts: q.qtype === "cq" ? cleanParts(q.parts) : null,
      marks: q.qtype === "cq" ? totalMarks(q.parts) : q.marks || (q.qtype === "mcq" ? 1 : 2),
      difficulty: q.difficulty || "medium",
      topic: current?.subject || subject,
    }));

    setBusy(true); setError("");
    try {
      await api.acceptOcrQuestions(current.id, questions);
      setToast({ message: `${questions.length}টি প্রশ্ন সফলভাবে Question Bank-এ সংরক্ষিত হয়েছে!`, kind: "success" });
      onSaved();
    } catch (err) {
      // Humanize backend 422 errors like 'questions.8: Value error...'
      const match = err.message.match(/questions\.(\d+):/);
      if (match && selected[Number(match[1])]?.qtype === "mcq") {
        const qIdx = parseInt(match[1], 10);
        const badQ = selected[qIdx];
        const actualNum = candidates.findIndex((c) => c.key === badQ?.key) + 1 || qIdx + 1;
        const friendlyMsg = `প্রশ্ন ${actualNum}-এ ত্রুটি: MCQ প্রশ্নের জন্য অন্তত ২টি অপশন থাকা বাধ্যতামূলক।`;
        if (badQ) {
          setCardErrors((prev) => ({ ...prev, [badQ.key]: "MCQ প্রশ্নের জন্য অন্তত ২টি অপশন দিন।" }));
          document.getElementById(`ocr-candidate-${badQ.key}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
        }
        setError(friendlyMsg);
        setToast({ message: friendlyMsg, kind: "error" });
      } else {
        setError(err.message);
        setToast({ message: err.message, kind: "error" });
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      {cropping && current && (
        <CropDialog
          importId={current.id}
          pageCount={current.total_pages}
          initialPage={cropping.page}
          onClose={() => setCropping(null)}
          onDone={(token) => {
            if (cropping.done) cropping.done(token);
            else cropping.change((old) => placeFigure(old, token));
            setCropping(null);
          }}
        />
      )}
      {toast && (
        <Toast
          message={toast.message}
          kind={toast.kind}
          duration={5000}
          onClose={() => setToast(null)}
        />
      )}

      <Card title="ছবি বা PDF থেকে প্রশ্ন" subtitle="বাংলা ও ইংরেজি OCR; সংরক্ষণের আগে সব প্রশ্ন দেখে নিন">
        <form onSubmit={upload} className="grid md:grid-cols-[1fr_13.5rem_auto] gap-3 items-end">
          <Field label="Question image / PDF (20 MB, PDF সর্বোচ্চ 30 পৃষ্ঠা)">
            <div className="border border-dashed border-gray-300 rounded-lg p-2 bg-gray-50/60 hover:bg-gray-50 hover:border-blue-400 transition-colors">
              <input
                type="file"
                accept=".pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff"
                onChange={(e) => handleFileSelect(e.target.files?.[0] || null)}
                required
                className="block w-full text-sm text-gray-500
                  file:mr-3 file:py-1.5 file:px-3 file:rounded-md file:border-0
                  file:text-xs file:font-semibold file:bg-blue-600 file:text-white
                  hover:file:bg-blue-700 file:cursor-pointer cursor-pointer focus:outline-none"
              />
              {!file ? (
                <span className="block text-xs text-gray-400 mt-1 pl-1">
                  কোনো ফাইল নির্বাচন করা হয়নি (PDF বা ছবি নির্বাচন করুন)
                </span>
              ) : (
                <span className="block text-xs text-blue-700 font-medium mt-1 pl-1 truncate">
                  নির্বাচিত ফাইল: {file.name} ({(file.size / (1024 * 1024)).toFixed(2)} MB)
                </span>
              )}
            </div>
          </Field>
          <Field label="বিষয়">
            <SubjectCombobox
              value={subject}
              onChange={setSubject}
              topics={availableTopics}
            />
          </Field>
          <Button type="submit" disabled={!file || !subject.trim()} loading={busy} className="h-[42px]">
            OCR করুন
          </Button>
          <fieldset className="md:col-span-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
            <legend className="sr-only">প্রশ্নের ধরন</legend>
            <span className="text-xs font-medium text-gray-600" aria-hidden="true">প্রশ্নের ধরন:</span>
            {SCAN_MODES.map(([value, label]) => (
              <label key={value} className="flex items-center gap-2 cursor-pointer">
                <input type="radio" name="scan-mode" value={value} checked={mode === value} onChange={() => setMode(value)} className="accent-purple-600" />
                {label}
              </label>
            ))}
          </fieldset>
        </form>
        <p className="text-xs text-gray-500 mt-3">
          পরিষ্কার, সোজা ছবি ভালো ফল দেয়। গণিতের সূত্র OCR-এ ভুল হতে পারে; $...$ দিয়ে LaTeX লিখে browser preview দেখুন।
        </p>
        <div className="mt-3 space-y-2">
          <Alert kind="error">{error}</Alert>
          {message && current && (
            <Alert kind={current?.status === "completed" ? "success" : "info"}>
              <div className="flex items-center gap-2">
                {["queued", "processing"].includes(current?.status) && (
                  <span className="inline-block w-2.5 h-2.5 rounded-full bg-blue-500 animate-ping mr-1" />
                )}
                <span>{message}</span>
              </div>
            </Alert>
          )}
        </div>
      </Card>

      {imports.length > 0 && (
        <Card title="আগের স্ক্যান" subtitle="যেকোনো স্ক্যানে ক্লিক করে ফলাফল দেখুন; আবার ক্লিক করলে বন্ধ হবে">
          <div className="flex flex-wrap gap-2">
            {imports.map((row) => {
              const isSelected = current?.id === row.id;
              const statusColor =
                row.status === "completed"
                  ? "bg-green-100 text-green-800 border-green-300"
                  : row.status === "processing"
                    ? "bg-blue-100 text-blue-800 border-blue-300 animate-pulse"
                    : row.status === "failed"
                      ? "bg-red-100 text-red-800 border-red-300"
                      : "bg-amber-100 text-amber-800 border-amber-300";
              const statusLabel =
                row.status === "completed"
                  ? "সম্পন্ন"
                  : row.status === "processing"
                    ? "চলছে"
                    : row.status === "failed"
                      ? "ব্যর্থ"
                      : "অপেক্ষায়";

              return (
                <button
                  key={row.id}
                  onClick={() => handleToggleImport(row.id)}
                  title={isSelected ? "ক্লিক করে নির্বাচন বন্ধ করুন" : "ফলাফল দেখতে ক্লিক করুন"}
                  className={`border rounded-lg px-3 py-2 text-sm flex items-center gap-2 transition-all ${
                    isSelected
                      ? "border-purple-600 bg-purple-50 shadow-xs ring-2 ring-purple-300"
                      : "border-gray-200 hover:bg-gray-50 text-gray-700"
                  }`}
                >
                  <span className="font-medium truncate max-w-[200px]" title={row.filename}>
                    {row.filename}
                  </span>
                  <span className="text-gray-400">·</span>
                  <span className="text-xs text-gray-500">{row.subject}</span>
                  {row.mode === "cq" && <span className="text-xs font-semibold text-purple-700">CQ</span>}
                  <span className="text-gray-400">·</span>
                  <span className="text-xs text-gray-600">
                    {row.processed_pages}/{row.total_pages} page
                  </span>
                  <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${statusColor}`}>
                    {statusLabel}
                  </span>
                </button>
              );
            })}
          </div>
        </Card>
      )}

      {current && (
        <>
          <Card
            title={`OCR: ${current.filename}`}
            actions={
              <button
                type="button"
                onClick={() => {
                  setCurrent(null);
                  setCandidates([]);
                  setCardErrors({});
                  setMessage("");
                  setError("");
                }}
                className="text-white/80 hover:text-white text-xs bg-white/20 hover:bg-white/30 px-2.5 py-1 rounded transition-colors"
              >
                ✕ বন্ধ করুন
              </button>
            }
          >
            <p className="text-sm">
              {current.status === "queued"
                ? "অপেক্ষায় আছে"
                : current.status === "processing"
                  ? "OCR চলছে"
                  : current.status === "completed"
                    ? "OCR সম্পন্ন"
                    : "OCR ব্যর্থ হয়েছে"} · {current.processed_pages}/{current.total_pages} পৃষ্ঠা
            </p>
            {current.status === "queued" && (
              <p className="text-xs text-gray-500 mt-2">
                OCR worker চালু হলে কাজ শুরু হবে। দীর্ঘ সময় অপেক্ষায় থাকলে সার্ভার পরিচালনাকারীকে জানান।
              </p>
            )}
            {current.status !== "processing" && (
              <Button type="button" variant="danger" loading={busy} onClick={deleteImport} className="my-3">
                স্ক্যান ও ফাইল মুছুন
              </Button>
            )}
            {current.status === "failed" && <Alert>{current.error || "OCR করা যায়নি। আবার চেষ্টা করুন।"}</Alert>}
          </Card>

          <Card title="Original file">
            {current.filename.toLowerCase().endsWith(".pdf") ? (
              <iframe title="Original question PDF" src={api.ocrFileUrl(current.id)} className="w-full h-96 border rounded" />
            ) : (
              <img alt="Original question sheet" src={api.ocrFileUrl(current.id)} className="max-h-96 mx-auto object-contain" />
            )}
          </Card>

          {current.status === "completed" && (
            <>
              <Card title={`Review: ${current.filename}`} subtitle="Question bank-এ যাওয়ার আগে লেখা, option ও সূত্র ঠিক করুন">
                <div className="space-y-4">
                  <div className="flex justify-between items-center">
                    <span className="text-sm text-gray-500">{candidates.length} টি সম্ভাব্য প্রশ্ন পাওয়া গেছে</span>
                    <Button variant="secondary" onClick={addCandidate}>+ প্রশ্ন যোগ করুন</Button>
                  </div>

                  {current.pages.filter((page) => page.unplaced_figures > 0).map((page) => (
                    <Alert key={page.page} kind="info">
                      পৃষ্ঠা {page.page}-এ {page.unplaced_figures}টি চিত্র কোনো প্রশ্নে বসানো হয়নি; দরকার হলে প্রশ্নের নিচে পাতা থেকে কেটে যোগ করুন।
                    </Alert>
                  ))}

                  {candidates.map((q, index) => {
                    const hasError = !!cardErrors[q.key];
                    return (
                      <div
                        key={q.key}
                        id={`ocr-candidate-${q.key}`}
                        className={`border rounded-xl p-4 space-y-2 relative bg-white transition-all ${
                          hasError
                            ? "border-red-500 ring-2 ring-red-200 bg-red-50/10 shadow-sm"
                            : "border-gray-200"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-3 flex-wrap">
                          <label className="text-sm font-semibold flex items-center">
                            <input
                              type="checkbox"
                              className="mr-2 h-4 w-4 accent-purple-600"
                              checked={q.selected}
                              onChange={(e) => update(q.key, "selected", e.target.checked)}
                            />
                            পৃষ্ঠা {q.page} · প্রশ্ন {index + 1}
                          </label>
                          <div className="flex items-center gap-2">
                            <select
                              className={inputClass}
                              value={q.qtype}
                              onChange={(e) => update(q.key, "qtype", e.target.value)}
                            >
                              <option value="short">Short</option>
                              <option value="broad">Broad</option>
                              <option value="mcq">MCQ</option>
                              <option value="true_false">True/False</option>
                              <option value="cq">CQ</option>
                            </select>
                            <button
                              type="button"
                              onClick={() => removeCandidate(q.key)}
                              className="text-red-500 hover:text-red-700 text-xs px-2 py-1 rounded border border-red-200 hover:bg-red-50"
                              title="Remove this question"
                            >
                              Delete
                            </button>
                          </div>
                        </div>

                        {imageNames(allText(q)).length > 0 && (
                          <div className="flex flex-wrap gap-3">
                            {imageNames(allText(q)).map((name) => (
                              <figure key={name} className="flex flex-col items-center gap-1 border border-gray-200 rounded-lg p-2">
                                <img src={api.mediaUrl(name)} alt="Cut figure" className="max-h-24 max-w-40 object-contain" />
                                <button type="button" className="text-xs text-blue-600 hover:underline" onClick={() => recut(q, name)}>✂ আবার কাটুন</button>
                              </figure>
                            ))}
                          </div>
                        )}

                        {warnings(q).map((warning) => (
                          <p key={warning} className="bg-amber-50 border border-amber-300 text-amber-900 text-xs px-3 py-2 rounded-lg">⚠️ {warning}</p>
                        ))}

                        {hasError && (
                          <div className="bg-red-50 border border-red-300 text-red-800 text-xs px-3 py-2 rounded-lg flex items-center justify-between gap-2">
                            <span>⚠️ {cardErrors[q.key]}</span>
                            {q.qtype === "mcq" && (
                              <button
                                type="button"
                                onClick={() => update(q.key, "qtype", "short")}
                                className="bg-white border border-red-300 hover:bg-red-50 px-2 py-1 rounded font-semibold text-red-700 text-xs shrink-0"
                              >
                                Short প্রশ্নে রূপান্তর করুন
                              </button>
                            )}
                          </div>
                        )}

                        <div>
                          <Field label={q.qtype === "cq" ? "উদ্দীপক" : "প্রশ্ন"}>
                            <textarea
                              className={inputClass}
                              rows={q.text.includes("\n") ? 6 : 3}
                              value={q.text}
                              onChange={(e) => update(q.key, "text", e.target.value)}
                            />
                          </Field>
                          <TextTools
                            change={(fn) => editCandidate(q.key, (card) => ({ text: fn(card.text) }))}
                            onError={setError}
                            onCut={cutFor(q)}
                          />
                        </div>

                        {q.qtype === "cq" && (
                          <>
                            {index > 0 && candidates[index - 1].qtype === "cq" && (
                              <button type="button" className="text-sm text-purple-700 hover:underline" onClick={() => joinWithPrevious(index)}>
                                ↑ আগের CQ-র সাথে জোড়া লাগান
                              </button>
                            )}
                            <CQParts
                              parts={q.parts}
                              onChange={(fn) => editCandidate(q.key, (card) => ({ parts: fn(card.parts), marks_guessed: false, marks_fixed: false }))}
                              onError={setError}
                              onCut={cutFor(q)}
                            />
                          </>
                        )}

                        {q.qtype === "mcq" && (
                          <div className="space-y-2">
                            <Field label="Options (one per line)">
                              <textarea
                                className={`${inputClass} ${hasError ? "border-red-400 ring-1 ring-red-300" : ""}`}
                                rows={4}
                                value={q.optionsText}
                                onChange={(e) => update(q.key, "optionsText", e.target.value)}
                                placeholder="ক) অপশন ১&#10;খ) অপশন ২&#10;গ) অপশন ৩&#10;ঘ) অপশন ৪"
                              />
                            </Field>
                            {q.optionsText.split("\n").map((o) => o.trim()).filter(Boolean).length > 0 && (
                              <div className="space-y-1">
                                <span className="text-xs font-semibold text-gray-600">সঠিক উত্তর নির্বাচন করুন (ঐচ্ছিক):</span>
                                <div className="grid sm:grid-cols-2 gap-2">
                                  {q.optionsText.split("\n").map((o) => o.trim()).filter(Boolean).map((opt, optIdx) => (
                                    <label
                                      key={optIdx}
                                      className={`flex items-start gap-2 text-sm rounded-lg border p-2.5 cursor-pointer transition-colors ${
                                        q.answer === opt
                                          ? "bg-blue-50 border-blue-400 text-blue-950 ring-1 ring-blue-300"
                                          : "bg-gray-50 border-gray-200 hover:bg-gray-100 text-gray-800"
                                      }`}
                                    >
                                      <input
                                        type="radio"
                                        name={`answer-${q.key}`}
                                        checked={q.answer === opt}
                                        onChange={() => update(q.key, "answer", opt)}
                                        className="mt-0.5 accent-blue-600"
                                      />
                                      <span className="flex-1 break-words">
                                        <RichText text={opt} />
                                      </span>
                                    </label>
                                  ))}
                                </div>
                              </div>
                            )}
                          </div>
                        )}

                        {q.qtype === "cq" ? (
                          <div className="text-sm bg-gray-50 p-3 rounded-lg border border-gray-200">
                            <p className="text-xs text-gray-500 mb-1">Preview · মোট {totalMarks(q.parts)} নম্বর</p>
                            <QuestionView q={{ qtype: "cq", text: q.text, parts: q.parts }} />
                          </div>
                        ) : (
                        <div className="text-sm bg-gray-50 p-3 rounded-lg border border-gray-200 space-y-1.5">
                          <div className="font-medium text-gray-900"><RichText text={q.text} /></div>
                          {q.qtype === "mcq" && q.optionsText && (
                            <ol className="ml-5 text-sm text-gray-700 list-[lower-alpha] space-y-1">
                              {q.optionsText.split("\n").map((o) => o.trim()).filter(Boolean).map((opt, optIdx) => (
                                <li key={optIdx} className={q.answer === opt ? "font-semibold text-green-700" : ""}>
                                  <RichText text={opt} />
                                  {q.answer === opt && <span className="ml-2 text-xs text-green-600 font-normal">✓ (সঠিক উত্তর)</span>}
                                </li>
                              ))}
                            </ol>
                          )}
                        </div>
                        )}
                      </div>
                    );
                  })}

                  <div className="flex gap-3">
                    <Button onClick={save} loading={busy}>নির্বাচিত প্রশ্ন Question Bank-এ রাখুন</Button>
                    <Button variant="secondary" onClick={addCandidate}>+ প্রশ্ন যোগ করুন</Button>
                  </div>
                </div>
              </Card>

              <Card title="পুরো extracted text" subtitle="কোনো প্রশ্ন বাদ পড়লে এখান থেকে কপি করে Question Bank-এ যোগ করুন">
                <div className="space-y-4">
                  {current.pages.map((page) => (
                    <div key={page.page}>
                      <div className="flex justify-between text-sm font-semibold mb-1">
                        <span>
                          পৃষ্ঠা {page.page} · {page.method === "gemini_vision" ? "Gemini Vision" : page.method === "tesseract" ? "Tesseract fallback" : page.method}
                        </span>
                        <button className="text-blue-600 text-xs hover:underline" onClick={() => navigator.clipboard.writeText(page.text)}>
                          Copy text
                        </button>
                      </div>
                      {page.method === "failed" && <Alert>{page.error || "এই পৃষ্ঠার লেখা পড়া যায়নি।"}</Alert>}
                      <pre className="whitespace-pre-wrap text-sm bg-gray-50 border rounded p-3 max-h-80 overflow-auto">{page.text}</pre>
                    </div>
                  ))}
                </div>
              </Card>
            </>
          )}
        </>
      )}
    </div>
  );
}
