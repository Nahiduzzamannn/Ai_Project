const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";
const V1 = `${API_BASE}/api/v1`;

// The shared password gives a token; pages send it as a header, <img>/<iframe>/links as ?token=
const TOKEN_KEY = "auth_token";
const getToken = () => {
  try { return localStorage.getItem(TOKEN_KEY) || ""; } catch { return ""; }
};
function setToken(token) {
  try { token ? localStorage.setItem(TOKEN_KEY, token) : localStorage.removeItem(TOKEN_KEY); } catch { /* private mode */ }
}
const withToken = (url) => (getToken() ? `${url}${url.includes("?") ? "&" : "?"}token=${getToken()}` : url);

async function authFetch(url, options = {}) {
  const token = getToken();
  const headers = token ? { ...options.headers, Authorization: `Bearer ${token}` } : options.headers;
  const res = await fetch(url, { ...options, headers });
  if (res.status === 401) {
    setToken("");
    window.dispatchEvent(new Event("auth-required"));
  }
  return res;
}

async function request(path, options = {}) {
  const res = await authFetch(`${V1}${path}`, options);
  const isJson = res.headers.get("content-type")?.includes("application/json");
  const data = isJson ? await res.json() : await res.text();
  if (!res.ok) {
    let msg = data?.detail ?? data ?? `Request failed (${res.status})`;
    if (Array.isArray(msg)) msg = msg.map((d) => `${d.loc?.slice(1).join(".")}: ${d.msg}`).join("; ");
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return data;
}

const json = (method, body) => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

function query(params) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") qs.append(k, v);
  });
  const s = qs.toString();
  return s ? `?${s}` : "";
}

export const api = {
  base: API_BASE,
  health: () => request("/health"),
  authStatus: () => request("/auth/status"),
  login: async (password) => setToken((await request("/auth/login", json("POST", { password }))).token),
  logout: () => {
    setToken("");
    window.dispatchEvent(new Event("auth-required"));
  },
  hasToken: () => Boolean(getToken()),
  setLlmKey: (body) => request("/settings/llm", json("POST", body)),

  // Documents
  listDocuments: () => request("/documents"),
  uploadDocument: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/documents/upload", { method: "POST", body: fd });
  },
  deleteDocument: (id) => request(`/documents/${id}`, { method: "DELETE" }),
  reindexDocument: (id) => request(`/documents/${id}/reindex`, { method: "POST" }),

  // Chapters
  listChapters: (docId) => request(`/documents/${docId}/chapters`),
  createChapter: (docId, body) => request(`/documents/${docId}/chapters`, json("POST", body)),
  deleteChapter: (id) => request(`/chapters/${id}`, { method: "DELETE" }),
  getChapter: (id) => request(`/chapters/${id}`),
  searchChapters: (params) => request(`/chapters/search${query(params)}`),
  generateQuestions: (id, body) => request(`/chapters/${id}/generate-questions`, json("POST", body)),

  // RAG chat: { messages, chapter_id?, document_id? } -> { reply, questions, sources }
  chat: (body) => request("/chat", json("POST", body)),

  // Question bank
  listQuestions: (params) => request(`/questions${query(params)}`),
  listTopics: () => request("/questions/topics"),
  createQuestion: (body) => request("/questions", json("POST", body)),
  createQuestions: (items) => request("/questions/bulk", json("POST", items)),
  updateQuestion: (id, body) => request(`/questions/${id}`, json("PUT", body)),
  deleteQuestion: (id) => request(`/questions/${id}`, { method: "DELETE" }),
  uploadQuestions: (file, topic) => {
    const fd = new FormData();
    fd.append("file", file);
    return request(`/questions/upload${query({ topic })}`, { method: "POST", body: fd });
  },
  createOcrImport: (file, subject, mode) => {
    const fd = new FormData();
    fd.append("file", file);
    fd.append("subject", subject);
    fd.append("mode", mode);
    return request("/ocr/imports", { method: "POST", body: fd });
  },
  listOcrImports: () => request("/ocr/imports"),
  getOcrImport: (id, signal) => request(`/ocr/imports/${id}`, { signal }),
  ocrFileUrl: (id) => withToken(`${V1}/ocr/imports/${id}/file`),
  ocrPageUrl: (id, page) => withToken(`${V1}/ocr/imports/${id}/pages/${page}`),
  cropOcrPage: (id, page, box) => request(`/ocr/imports/${id}/pages/${page}/crop`, json("POST", box)),
  deleteOcrImport: (id) => request(`/ocr/imports/${id}`, { method: "DELETE" }),
  acceptOcrQuestions: (id, questions) => request(`/ocr/imports/${id}/questions`, json("POST", { questions })),
  exportWord: async (questionIds) => {
    const res = await authFetch(`${V1}/questions/word`, json("POST", { question_ids: questionIds }));
    if (!res.ok) throw new Error((await res.json()).detail || `Request failed (${res.status})`);
    return await res.blob();
  },
  get templateUrl() {
    return withToken(`${V1}/questions/template.csv`);
  },

  // Pictures used inside questions
  uploadImage: (file) => {
    const fd = new FormData();
    fd.append("file", file);
    return request("/media", { method: "POST", body: fd });
  },
  mediaUrl: (name) => withToken(`${V1}/media/${name}`),

  // Question paper -> returns { blob, filename, seed }
  buildPaper: async (body) => {
    const res = await authFetch(`${V1}/questions/paper`, json("POST", body));
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || `Request failed (${res.status})`);
    }
    const disposition = res.headers.get("content-disposition") || "";
    const filename = disposition.match(/filename="(.+?)"/)?.[1] || "question_paper.pdf";
    return { blob: await res.blob(), filename, seed: res.headers.get("x-paper-seed") };
  },
};
