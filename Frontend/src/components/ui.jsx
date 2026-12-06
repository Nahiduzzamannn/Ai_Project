import { useEffect } from "react";
import katex from "katex";
import "katex/dist/katex.min.css";
import { api } from "../api";
import { IMAGE_SPLIT, splitTables } from "./content";

function Formulas({ text }) {
  return text.split(/(\$\$[\s\S]+?\$\$|\$[^$\n]+\$)/g).map((part, index) => {
    if (part.startsWith("$") && part.endsWith("$")) {
      const displayMode = part.startsWith("$$");
      const formula = part.slice(displayMode ? 2 : 1, displayMode ? -2 : -1);
      try {
        return <span key={index} dangerouslySetInnerHTML={{ __html: katex.renderToString(formula, { displayMode, throwOnError: false, trust: false, strict: "ignore" }) }} />;
      } catch { return <span key={index}>{part}</span>; }
    }
    return <span key={index}>{part}</span>;
  });
}

function Inline({ text }) {
  // split() with one capture group puts the picture names at the odd positions
  return text.split(IMAGE_SPLIT).map((part, index) =>
    index % 2
      ? <img key={index} src={api.mediaUrl(part)} alt="Question figure" className="inline-block align-top max-w-full max-h-72 my-1" />
      : <Formulas key={index} text={part} />
  );
}

const TEXT_STYLE = "whitespace-pre-wrap font-[Nirmala_UI,SolaimanLipi,sans-serif]";

export function RichText({ text = "" }) {
  const blocks = splitTables(text);
  if (!blocks.some((b) => b.rows)) return <span className={TEXT_STYLE}><Inline text={text} /></span>;
  return (
    <div className={TEXT_STYLE}>
      {blocks.map((block, i) => block.rows ? (
        <div key={i} className="overflow-x-auto overflow-y-hidden my-2 pb-1">
          <table className="border-collapse">
            <tbody>
              {block.rows.map((row, r) => (
                <tr key={r} className={r === 0 ? "font-semibold bg-gray-50" : ""}>
                  {row.map((cell, c) => <td key={c} className="border border-gray-300 px-2 py-1 align-top"><Inline text={cell} /></td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <div key={i}><Inline text={block.text} /></div>)}
    </div>
  );
}

export function Card({ title, subtitle, actions, children, className = "" }) {
  return (
    <section className={`bg-white rounded-2xl shadow-lg border border-gray-100 ${className}`}>
      {title && (
        <div className="bg-linear-to-r from-blue-500 to-purple-600 rounded-t-2xl px-6 py-4 flex items-center justify-between gap-4 flex-wrap">
          <div>
            <h2 className="text-lg font-semibold text-white">{title}</h2>
            {subtitle && <p className="text-blue-50 text-sm mt-0.5">{subtitle}</p>}
          </div>
          {actions}
        </div>
      )}
      <div className="p-6">{children}</div>
    </section>
  );
}

const BUTTON_STYLES = {
  primary:
    "bg-linear-to-r from-blue-500 to-purple-600 text-white hover:from-blue-600 hover:to-purple-700 disabled:from-gray-300 disabled:to-gray-400",
  secondary: "bg-white text-gray-700 border border-gray-300 hover:bg-gray-50 disabled:text-gray-400",
  danger: "bg-white text-red-600 border border-red-200 hover:bg-red-50 disabled:text-gray-400",
};

export function Button({ variant = "primary", loading, children, className = "", ...props }) {
  return (
    <button
      {...props}
      disabled={loading || props.disabled}
      className={`inline-flex items-center justify-center gap-2 font-semibold text-sm px-4 py-2 rounded-lg transition-colors disabled:cursor-not-allowed ${BUTTON_STYLES[variant]} ${className}`}
    >
      {loading && <Spinner />}
      {children}
    </button>
  );
}

export function Spinner() {
  return (
    <svg className="animate-spin h-4 w-4" fill="none" viewBox="0 0 24 24">
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
    </svg>
  );
}

export function Alert({ kind = "error", children, onClose }) {
  if (!children) return null;
  const styles =
    kind === "error"
      ? "bg-red-50 border-red-500 text-red-800"
      : kind === "success"
        ? "bg-green-50 border-green-500 text-green-800"
        : "bg-blue-50 border-blue-500 text-blue-800";
  return (
    <div className={`border-l-4 p-3 rounded-lg text-sm flex justify-between gap-4 ${styles}`}>
      <div className="whitespace-pre-wrap">{children}</div>
      {onClose && (
        <button onClick={onClose} className="opacity-60 hover:opacity-100" aria-label="Dismiss">
          ✕
        </button>
      )}
    </div>
  );
}

export function Toast({ kind = "error", message, onClose, duration = 5000 }) {
  useEffect(() => {
    if (!message || !duration) return;
    const timer = setTimeout(() => {
      onClose?.();
    }, duration);
    return () => clearTimeout(timer);
  }, [message, duration, onClose]);

  if (!message) return null;

  const styles =
    kind === "error"
      ? "bg-red-600 text-white shadow-lg shadow-red-200"
      : kind === "success"
        ? "bg-green-600 text-white shadow-lg shadow-green-200"
        : kind === "warning"
          ? "bg-amber-600 text-white shadow-lg shadow-amber-200"
          : "bg-blue-600 text-white shadow-lg shadow-blue-200";

  const icon =
    kind === "error" ? "⚠️" : kind === "success" ? "✅" : kind === "warning" ? "⚠️" : "ℹ️";

  return (
    <div className="fixed top-5 right-5 z-50 max-w-sm sm:max-w-md pointer-events-auto transition-all">
      <div className={`flex items-start gap-3 px-4 py-3 rounded-xl shadow-xl text-sm font-medium ${styles}`}>
        <span className="text-base select-none">{icon}</span>
        <div className="flex-1 whitespace-pre-wrap leading-snug">{message}</div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="text-white/80 hover:text-white transition-opacity ml-1 text-sm font-bold p-0.5"
            aria-label="Close"
          >
            ✕
          </button>
        )}
      </div>
    </div>
  );
}

export function Field({ label, children, className = "" }) {
  return (
    <label className={`block ${className}`}>
      <span className="block text-xs font-medium text-gray-600 mb-1">{label}</span>
      {children}
    </label>
  );
}

export function Badge({ children, color = "gray" }) {
  const colors = {
    gray: "bg-gray-100 text-gray-700",
    blue: "bg-blue-100 text-blue-700",
    purple: "bg-purple-100 text-purple-700",
    green: "bg-green-100 text-green-700",
    amber: "bg-amber-100 text-amber-800",
    red: "bg-red-100 text-red-700",
  };
  return (
    <span className={`inline-block text-xs font-medium px-2 py-0.5 rounded-full ${colors[color]}`}>
      {children}
    </span>
  );
}

export function QuestionView({ q }) {
  return (
    <div>
      <div className="text-gray-900"><RichText text={q.text} /></div>
      {q.options && q.qtype === "mcq" && (
        <ol className="mt-1 ml-5 text-sm text-gray-700 list-[lower-alpha]">
          {q.options.map((o, i) => (
            <li key={i} className={o === q.answer ? "font-semibold text-green-700" : ""}>
              <RichText text={o} />
            </li>
          ))}
        </ol>
      )}
      {q.parts?.length > 0 && (
        <ol className="mt-2 space-y-1 text-sm text-gray-700">
          {q.parts.map((part, i) => (
            <li key={i} className="flex gap-2">
              <span className="font-semibold shrink-0">({part.label})</span>
              <div className="flex-1 min-w-0">
                <RichText text={part.text} />
                {part.answer && (
                  <div className="text-green-700">
                    <span className="font-semibold">Answer:</span> <RichText text={part.answer} />
                  </div>
                )}
              </div>
              <span className="text-xs text-gray-500 shrink-0">[{part.marks}]</span>
            </li>
          ))}
        </ol>
      )}
      {q.answer && q.qtype !== "mcq" && (
        <div className="mt-1 text-sm text-green-700">
          <span className="font-semibold">Answer:</span> <RichText text={q.answer} />
        </div>
      )}
    </div>
  );
}
