// Phase 1 shell: pick identity + file, sanitise in the tab, show the tokenised
// preview. No network calls — pdf.js worker, sanitiser and page are all local.
import { extractText } from "./extract.js";
import {
  sanitise,
  loadIdentities,
  maskUnclassified,
  unmatchedIdentities,
  unclassifiedExcerpts,
  reportLines,
  suggestedEntries,
  MIN_OFFSET_DAYS,
  MAX_OFFSET_DAYS,
} from "./sanitise.js";
import { buildProfile } from "./audit.js";
import { parseStatement } from "./statements.js";
import { buildReport } from "./report.js";

const $ = (id) => document.getElementById(id);
const OFFSET_KEY = "perks.date_offset_days";
let pendingFiles = [];
let sessionOffset = null;
const sessionMapping = {}; // stable tokens across files in this tab only
let bundlePromise = null;

function loadBundle() {
  if (!bundlePromise) {
    bundlePromise = fetch("./data/bundle.json").then((r) => {
      if (!r.ok) throw new Error(`card bundle HTTP ${r.status}`);
      return r.json();
    });
  }
  return bundlePromise;
}

function randBelow(n) {
  const limit = Math.floor(0x100000000 / n) * n;
  const buf = new Uint32Array(1);
  let v;
  do {
    crypto.getRandomValues(buf);
    v = buf[0];
  } while (v >= limit);
  return v % n;
}

function offsetForSession() {
  if (sessionOffset !== null) return sessionOffset;
  // ?offset=N lets a user replay the same shift as the Python run for a
  // parity check; without it the offset is minted once per tab session.
  const param = new URLSearchParams(location.search).get("offset");
  if (param !== null && /^-?\d+$/.test(param) && Number(param) !== 0) {
    sessionOffset = Number(param);
    return sessionOffset;
  }
  try {
    const stored = sessionStorage.getItem(OFFSET_KEY);
    if (stored) {
      sessionOffset = Number(stored);
      return sessionOffset;
    }
  } catch { /* storage blocked — keep it in memory only */ }
  const days = MIN_OFFSET_DAYS + randBelow(MAX_OFFSET_DAYS - MIN_OFFSET_DAYS + 1);
  sessionOffset = randBelow(2) ? -days : days;
  try { sessionStorage.setItem(OFFSET_KEY, String(sessionOffset)); } catch { /* ignore */ }
  return sessionOffset;
}

function identityText() {
  const lines = [];
  const name = $("name").value.trim();
  if (name) lines.push(`person: ${name}`);
  for (const raw of $("address").value.split(/\r?\n/)) {
    const line = raw.trim();
    if (line) lines.push(`address: ${line}`);
  }
  return lines.join("\n");
}

function setFiles(list) {
  pendingFiles = [...list].filter(Boolean);
  $("go").disabled = pendingFiles.length === 0;
  const total = pendingFiles.reduce((n, f) => n + f.size, 0);
  $("fileinfo").textContent = pendingFiles.length === 1
    ? `${pendingFiles[0].name} (${(pendingFiles[0].size / 1024).toFixed(0)} KB) — stays in this tab`
    : pendingFiles.length
      ? `${pendingFiles.length} files (${(total / 1024).toFixed(0)} KB) — stay in this tab`
      : "";
}

function show(text, cls) {
  const el = $("verdict");
  el.textContent = text;
  el.className = `status ${cls || ""}`;
}

async function onGo() {
  const files = pendingFiles.slice();
  if (!files.length) return;
  const identities = loadIdentities(identityText());
  const live = Object.values(identities).reduce((n, v) => n + v.length, 0);
  if (live === 0) {
    $("result").hidden = false;
    $("plan").hidden = true;
    show("Refused: no identity entries. With no identity list, names and addresses pass through untouched and the output still looks sanitised.", "bad");
    $("report").textContent = "";
    $("preview").textContent = "";
    return;
  }
  $("go").disabled = true;
  $("plan").hidden = true;
  show(`Reading ${files.length} file(s) in this tab…`, "");
  try {
    const offset = offsetForSession();
    const mapping = sessionMapping;
    const noun = live === 1 ? "entry" : "entries";
    const done = [];
    for (const file of files) {
      const extracted = await extractText(file);
      if (!extracted.text.trim()) {
        done.push({ name: file.name, text: "", report: [], unclassified: [], blank: extracted.blank, pages: extracted.pages, empty: true });
        continue;
      }
      const [cleaned, report, unclassified] = sanitise(extracted.text, mapping, identities, offset);
      const stem = sanitise(file.name.replace(/\.[^.]+$/, ""), mapping, identities, offset)[0];
      const excerpts = unclassifiedExcerpts(cleaned, unclassified);
      const lines = reportLines(stem, live, noun, unmatchedIdentities(extracted.text, identities), report, unclassified, excerpts);
      done.push({ name: file.name, text: cleaned, report: lines, unclassified, blank: extracted.blank, pages: extracted.pages, empty: false });
    }
    const many = done.length > 1;
    $("result").hidden = false;
    $("report").textContent = done.filter((f) => f.report.length)
      .map((f) => (many ? `# ${f.name}\n` : "") + f.report.join("\n")).join("\n\n");

    const bad = done.find((f) => f.unclassified.length);
    if (bad) {
      show(`NOT sanitised: ${bad.name} has ${bad.unclassified.length} value(s) that could not be classified. Nothing here is trusted — no report was built; the preview is masked.`, "bad");
      $("previewtitle").textContent = "Preview (masked review copy — not to be shared)";
      $("preview").textContent = maskUnclassified(bad.text, bad.unclassified);
      $("report").textContent += "\n\nAdd these as identity lines (category: value), then run again:\n" +
        suggestedEntries(bad.unclassified).map((l) => `  ${l}`).join("\n");
      return;
    }
    const ok = done.filter((f) => !f.empty);
    const empty = done.filter((f) => f.empty);
    const blanks = done.reduce((n, f) => n + (f.blank || 0), 0);
    const notes = [];
    if (blanks) notes.push(`${blanks} page(s) yielded no text — probably scans; those pages were NOT sanitised`);
    if (empty.length) notes.push(`${empty.length} file(s) unreadable and skipped: ${empty.map((f) => f.name).join(", ")}`);
    show(`Sanitised ${ok.length} file(s).${notes.length ? " " + notes.join("; ") + "." : ""} Check the preview before sharing — the tokens are all that leave this tab.`, notes.length ? "warn" : "ok");
    $("previewtitle").textContent = "Preview (sanitised text)";
    $("preview").textContent = ok.length === 1
      ? ok[0].text
      : ok.map((f) => `=== ${f.name} ===\n${f.text}`).join("\n\n");

    try {
      const bundle = await loadBundle();
      const statements = ok.map((f) => ({ name: f.name, text: f.text }));
      const profile = buildProfile(statements, bundle.ledger, parseStatement);
      $("planreport").textContent = buildReport(bundle, statements, profile);
    } catch (err) {
      $("planreport").textContent = `Could not build the report: ${err && err.message ? err.message : err}`;
    }
    $("plan").hidden = false;
  } catch (err) {
    $("result").hidden = false;
    show(`Could not read that file: ${err && err.message ? err.message : err}`, "bad");
  } finally {
    $("go").disabled = pendingFiles.length === 0;
  }
}

$("file").addEventListener("change", (e) => setFiles(e.target.files));
const drop = $("drop");
drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  drop.classList.remove("over");
  if (e.dataTransfer.files.length) setFiles(e.dataTransfer.files);
});
$("go").addEventListener("click", onGo);
