// Question text may hold $formulas$, Markdown pipe tables and pictures written as
// ![](media:<name>.png). Mirrors Backend/backend/app/services/content.py.

export const IMAGE_SPLIT = /!\[[^\]\n]*\]\(media:([0-9a-f]{32}\.png)\)/g;
const SEPARATOR = /^\|[\s:|-]*-[\s:|-]*$/;
const PIPE_OR_FORMULA = /\$\$[\s\S]+?\$\$|\$[^$\n]+\$|\|/g;

export const TABLE_TEMPLATE = "| Column 1 | Column 2 |\n|---|---|\n|  |  |";

function cells(line) {
  const row = line.trim();
  const out = [];
  let start = 0;
  for (const match of row.matchAll(PIPE_OR_FORMULA)) {
    if (match[0] !== "|") continue;
    out.push(row.slice(start, match.index));
    start = match.index + 1;
  }
  out.push(row.slice(start));
  if (row.endsWith("|")) out.pop();
  return out.slice(1).map((cell) => cell.trim());
}

// -> [{ text }, { rows }] in reading order
export function splitTables(text) {
  const lines = text.split("\n");
  const blocks = [];
  let plain = [];
  const flush = () => {
    const joined = plain.join("\n").trim();
    if (joined) blocks.push({ text: joined });
    plain = [];
  };
  for (let i = 0; i < lines.length;) {
    if (!(lines[i].trimStart().startsWith("|") && SEPARATOR.test((lines[i + 1] || "").trim()))) {
      plain.push(lines[i++]);
      continue;
    }
    flush();
    const rows = [cells(lines[i])];
    for (i += 2; i < lines.length && lines[i].trimStart().startsWith("|"); i++) rows.push(cells(lines[i]));
    const width = Math.max(1, ...rows.map((r) => r.length));
    blocks.push({ rows: rows.map((r) => [...r, ...Array(width - r.length).fill("")]) });
  }
  if (!blocks.some((b) => b.rows)) return [{ text }];
  flush();
  return blocks;
}

export const appendLine = (text, piece) => (text.trim() ? `${text.trimEnd()}\n${piece}` : piece);
