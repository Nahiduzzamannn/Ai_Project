import { useEffect, useState } from "react";
import { api } from "./api";
import { Badge } from "./components/ui";
import DocumentsTab from "./components/DocumentsTab";
import ChatTab from "./components/ChatTab";
import QuestionBankTab from "./components/QuestionBankTab";
import PaperTab from "./components/PaperTab";
import AiKeyDialog from "./components/AiKeyDialog";
import OcrTab from "./components/OcrTab";
import LoginScreen from "./components/LoginScreen";

const TABS = [
  { id: "documents", label: "1. Documents", needsModel: true },
  { id: "chapters", label: "2. AI Question Chat", needsModel: true },
  { id: "ocr", label: "3. Scan questions" },
  { id: "bank", label: "4. Question Bank" },
  { id: "paper", label: "5. Question Paper" },
];

export default function App() {
  const [tab, setTab] = useState("documents");
  const [health, setHealth] = useState(null);
  const [documents, setDocuments] = useState([]);
  // Question IDs picked in the bank, used by the paper builder
  const [selectedIds, setSelectedIds] = useState([]);
  const [showKeyDialog, setShowKeyDialog] = useState(false);
  // null while we ask the server whether a password is needed
  const [locked, setLocked] = useState(null);

  function refreshDocuments() {
    return api.listDocuments().then(setDocuments).catch(() => setDocuments([]));
  }

  useEffect(() => {
    api.authStatus().then((s) => setLocked(s.required && !s.ok)).catch(() => setLocked(false));
    const lock = () => setLocked(true);
    window.addEventListener("auth-required", lock);
    return () => window.removeEventListener("auth-required", lock);
  }, []);

  useEffect(() => {
    if (locked !== false) return;
    api.health().then(setHealth).catch(() => setHealth({ status: "down" }));
    api.listDocuments().then(setDocuments).catch(() => setDocuments([]));
  }, [locked]);

  // A small server can turn the embedding model off; the tabs that need it then go away
  const tabs = TABS.filter((t) => !t.needsModel || health?.embeddings !== false);
  const current = tabs.some((t) => t.id === tab) ? tab : "ocr";

  if (locked === null) return null;
  if (locked) return <LoginScreen onDone={() => setLocked(false)} />;

  return (
    <div className="min-h-screen bg-linear-to-br from-blue-50 via-indigo-50 to-purple-50">
      <header className="bg-white shadow-sm border-b border-gray-200">
        <div className="max-w-6xl mx-auto px-4 sm:px-6 py-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl sm:text-3xl font-bold text-transparent bg-clip-text bg-linear-to-r from-blue-600 to-purple-600">
              AI Question Generator
            </h1>
            <p className="text-sm text-gray-500 mt-1">
              PDF → chapter search → AI questions → question bank → shuffled question papers
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {health?.status === "ok" ? (
              <>
                <Badge color="green">API online</Badge>
                <Badge color={health.elasticsearch ? "green" : "amber"}>
                  Elasticsearch {health.elasticsearch ? "on" : "off (Postgres fallback)"}
                </Badge>
                <button onClick={() => setShowKeyDialog(true)} title="Set the AI API key">
                  <Badge color={health.ai_agent?.configured ? "green" : "red"}>
                    AI: {health.ai_agent?.configured ? health.ai_agent.model : "no API key — click to set"}
                  </Badge>
                </button>
              </>
            ) : health ? (
              <Badge color="red">API offline ({api.base})</Badge>
            ) : null}
            {api.hasToken() && (
              <button onClick={api.logout} className="text-sm text-gray-500 hover:text-gray-800 underline">Log out</button>
            )}
          </div>
        </div>
        <nav className="max-w-6xl mx-auto px-4 sm:px-6 flex gap-1 overflow-x-auto">
          {tabs.map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={`px-4 py-2 text-sm font-medium border-b-2 whitespace-nowrap transition-colors ${
                current === t.id
                  ? "border-purple-600 text-purple-700"
                  : "border-transparent text-gray-500 hover:text-gray-800"
              }`}
            >
              {t.label}
              {t.id === "paper" && selectedIds.length > 0 && (
                <span className="ml-2 text-xs bg-purple-600 text-white rounded-full px-2">
                  {selectedIds.length}
                </span>
              )}
            </button>
          ))}
        </nav>
      </header>

      <main className="max-w-6xl mx-auto px-4 sm:px-6 py-8">
        {current === "documents" && (
          <DocumentsTab documents={documents} onChanged={refreshDocuments} />
        )}
        {current === "chapters" && (
          <ChatTab documents={documents} onNeedKey={() => setShowKeyDialog(true)} />
        )}
        {current === "bank" && (
          <QuestionBankTab
            documents={documents}
            selectedIds={selectedIds}
            setSelectedIds={setSelectedIds}
            onMakePaper={() => setTab("paper")}
          />
        )}
        {current === "ocr" && <OcrTab onSaved={() => setTab("bank")} />}
        {current === "paper" && (
          <PaperTab
            documents={documents}
            selectedIds={selectedIds}
            setSelectedIds={setSelectedIds}
          />
        )}
      </main>

      {showKeyDialog && (
        <AiKeyDialog
          onClose={() => setShowKeyDialog(false)}
          onSaved={() => {
            setShowKeyDialog(false);
            api.health().then(setHealth).catch(() => {});
          }}
        />
      )}

      <footer className="max-w-6xl mx-auto px-6 pb-8 text-center text-gray-500 text-sm">
        Powered by FastAPI, pgvector, Elasticsearch & React.
      </footer>
    </div>
  );
}
