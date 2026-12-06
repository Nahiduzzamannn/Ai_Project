// Inputs shared by the Question Bank form and the scan review.
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { Alert, Button, Field } from "./ui";
import { CQ_LABELS, CQ_PRESETS, inputClass } from "./constants";
import { TABLE_TEMPLATE, appendLine, newPart } from "./content";

const linkClass = "text-sm text-blue-600 hover:underline";

export function ImageButton({ onToken, onError }) {
  const [busy, setBusy] = useState(false);

  async function pick(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true);
    try {
      const { name } = await api.uploadImage(file);
      onToken(`![](media:${name})`);
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <label className={`${linkClass} cursor-pointer shrink-0 rounded focus-within:ring-2 focus-within:ring-blue-400`}>
      {busy ? "Uploading..." : "+ Image"}
      <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" disabled={busy} onChange={pick} />
    </label>
  );
}

// "+ Image", "+ Table" and, where there is a scanned page, "cut from page".
// `change(fn)` replaces the text with fn(latest text).
export function TextTools({ change, onError, onCut }) {
  const add = (piece) => change((old) => appendLine(old, piece));
  return (
    <div className="flex flex-wrap gap-4 mt-1">
      <ImageButton onToken={add} onError={onError} />
      <button type="button" className={linkClass} onClick={() => add(TABLE_TEMPLATE)}>+ Table</button>
      {onCut && <button type="button" className={linkClass} onClick={() => onCut(change)}>✂ পাতা থেকে ছবি কাটুন</button>}
    </div>
  );
}

// `onChange(fn)` replaces the parts with fn(latest parts).
export function CQParts({ parts, onChange, onError, onCut }) {
  const editPart = (i, key, change) =>
    onChange((list) => list.map((p, n) => (n === i ? { ...p, [key]: change(p[key]) } : p)));
  const typed = (i, key) => (e) => editPart(i, key, () => e.target.value);

  function applyPreset(marks) {
    const lost = parts.slice(marks.length).some((p) => p.text.trim() || p.answer.trim());
    if (lost && !confirm(`Remove the parts after ${CQ_LABELS[marks.length - 1]} and their text?`)) return;
    onChange((list) => marks.map((m, i) => ({ ...(list[i] || newPart(CQ_LABELS[i])), marks: m })));
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2 text-xs text-gray-600">
        Usual marks:
        {CQ_PRESETS.map((marks) => (
          <button type="button" key={marks.join()} onClick={() => applyPreset(marks)} className="px-2 py-1 rounded-full border border-gray-300 hover:bg-gray-50">
            {marks.join(" + ")}
          </button>
        ))}
      </div>
      {parts.map((part, i) => (
        <fieldset key={i} className="border border-gray-200 rounded-lg p-3 space-y-2">
          <div className="flex items-end gap-2">
            <Field label="Label" className="w-16"><input className={inputClass} value={part.label} onChange={typed(i, "label")} maxLength={10} /></Field>
            <Field label="Marks" className="w-20"><input type="number" min="0.5" step="0.5" required className={inputClass} value={part.marks} onChange={typed(i, "marks")} /></Field>
            {parts.length > 2 && (
              <button type="button" className="ml-auto text-sm text-red-600 hover:underline" onClick={() => onChange((list) => list.filter((_, n) => n !== i))}>
                Remove part
              </button>
            )}
          </div>
          <div>
            <Field label={`Part (${part.label || CQ_LABELS[i] || i + 1})`}>
              <textarea className={inputClass} rows={2} value={part.text} onChange={typed(i, "text")} />
            </Field>
            <TextTools change={(fn) => editPart(i, "text", fn)} onError={onError} onCut={onCut} />
          </div>
          <div>
            <Field label="Answer (optional, used in the answer key)">
              <textarea className={inputClass} rows={1} value={part.answer} onChange={typed(i, "answer")} />
            </Field>
            <ImageButton onToken={(token) => editPart(i, "answer", (old) => appendLine(old, token))} onError={onError} />
          </div>
        </fieldset>
      ))}
      {parts.length < CQ_LABELS.length && (
        <button type="button" className={linkClass} onClick={() => onChange((list) => [...list, newPart(CQ_LABELS[list.length])])}>
          + Add part
        </button>
      )}
    </div>
  );
}

const clamp = (value) => Math.min(1, Math.max(0, value));

// Drag a rectangle on a scanned page to store that area as a picture.
export function CropDialog({ importId, pageCount, initialPage, onDone, onClose }) {
  const [page, setPage] = useState(initialPage);
  const [box, setBox] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const start = useRef(null);

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  function point(e) {
    const rect = e.currentTarget.getBoundingClientRect();
    return [clamp((e.clientX - rect.left) / rect.width), clamp((e.clientY - rect.top) / rect.height)];
  }

  function move(e) {
    if (!start.current) return;
    const [x, y] = point(e);
    const [sx, sy] = start.current;
    setBox({ x0: Math.min(x, sx), y0: Math.min(y, sy), x1: Math.max(x, sx), y1: Math.max(y, sy) });
  }

  async function cut() {
    setBusy(true);
    setErr("");
    try {
      const { name } = await api.cropOcrPage(importId, page, box);
      onDone(`![](media:${name})`);
    } catch (e) {
      setErr(e.message);
      setBusy(false);
    }
  }

  const percent = (value) => `${value * 100}%`;
  return (
    <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4" role="dialog" aria-modal="true" aria-label="পাতা থেকে ছবি কাটুন">
      <div className="bg-white rounded-xl p-4 max-w-3xl w-full max-h-full flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-sm font-semibold">ছবির চারপাশে টেনে একটি বাক্স আঁকুন</p>
          {pageCount > 1 && (
            <label className="text-sm flex items-center gap-2">
              পৃষ্ঠা
              <select className="border border-gray-300 rounded px-2 py-1" value={page} onChange={(e) => { setPage(Number(e.target.value)); setBox(null); }}>
                {Array.from({ length: pageCount }, (_, i) => <option key={i} value={i + 1}>{i + 1}</option>)}
              </select>
            </label>
          )}
        </div>
        <div className="overflow-auto min-h-0">
          <div
            className="relative select-none touch-none cursor-crosshair"
            onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); start.current = point(e); setBox(null); }}
            onPointerMove={move}
            onPointerUp={() => { start.current = null; }}
          >
            <img src={api.ocrPageUrl(importId, page)} alt={`Scanned page ${page}`} className="w-full block" draggable={false} />
            {box && (
              <div className="absolute border-2 border-blue-600 bg-blue-500/20 pointer-events-none"
                style={{ left: percent(box.x0), top: percent(box.y0), width: percent(box.x1 - box.x0), height: percent(box.y1 - box.y0) }} />
            )}
          </div>
        </div>
        <Alert>{err}</Alert>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>বাতিল</Button>
          <Button type="button" onClick={cut} loading={busy} disabled={!box}>কেটে যোগ করুন</Button>
        </div>
      </div>
    </div>
  );
}
