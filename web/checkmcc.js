// check-mcc.sg suggestions for unconfirmed statement descriptors.
// Merchant-level evidence only (batch in bundle.check_mcc, fetched 2026-12-31).
import { normDesc } from "./audit.js";

const NOISE = new Set(["THE", "AND", "OF", "PTE", "LTD", "SINGAPORE", "SG", "CO", "COMPANY", "GROUP", "NA", "S"]);

function tokens(s) {
  return (normDesc(s).match(/[A-Z0-9]+/g) || []).filter((t) => !NOISE.has(t));
}

// bundle.check_mcc.merchants: "store\tmcc\ttype" lines -> [[store, mcc, type], ...]
export function parseCheckMcc(checkMcc) {
  const text = checkMcc && checkMcc.merchants;
  if (!text) return [];
  return text.split("\n").map((l) => l.split("\t")).filter((p) => p.length >= 3 && p[0]);
}

// Shopping lookup: merchant name typed by the user -> check-mcc stores whose
// tokens contain every query token (exact, or prefix when the query token is
// >=4 letters). Shortest store name first.
export function searchCheckMcc(query, merchants, limit = 8) {
  const qt = tokens(query).filter((t) => t.length >= 2);
  if (!qt.length) return [];
  const hits = [];
  for (const [store, mcc, type] of merchants) {
    const st = tokens(store);
    if (!qt.every((q) => st.some((t) => t === q || (q.length >= 4 && t.startsWith(q))))) continue;
    hits.push({ store, mcc, type });
  }
  hits.sort((a, b) => a.store.length - b.store.length || a.store.localeCompare(b.store));
  const seen = new Set();
  return hits.filter((h) => {
    const k = `${h.mcc}\t${h.store.toLowerCase()}`;
    if (seen.has(k)) return false;
    seen.add(k);
    return true;
  }).slice(0, limit);
}

// Shopping lookup: our confirmed ledger entries whose match or merchant names the query.
export function searchLedger(query, ledger) {
  const q = normDesc(query);
  if (!q || !ledger || !ledger.entries) return [];
  const qt = tokens(query).filter((t) => t.length >= 3);
  return ledger.entries.filter((e) => {
    const hay = `${normDesc(e.match)} ${normDesc(e.merchant || "")}`;
    return hay.includes(q) || (qt.length > 0 && qt.every((t) => tokens(hay).includes(t)));
  }).slice(0, 8);
}

// Best merchant hit. A single-token store ("Healthhub") needs a >=6-letter token;
// any longer store name ("Q&M Dental", "The Coffee Bean & Tea Leaf") needs at
// least 2 of its tokens in the descriptor and half its tokens or more.
export function findCheckMcc(desc, merchants) {
  const dt = new Set(tokens(desc));
  if (!dt.size) return null;
  let best = null;
  for (const [store, mcc, type] of merchants) {
    const all = tokens(store);
    const st = all.filter((t) => t.length >= 3);
    if (!st.length) continue;
    const hit = st.filter((t) => dt.has(t));
    const ok = all.length === 1 ? hit.length === 1 && st[0].length >= 6 : hit.length >= 2 && hit.length / st.length >= 0.5;
    if (!ok) continue;
    const score = hit.length * 100 + hit.join("").length;
    if (!best || score > best.score) best = { store, mcc, type, score };
  }
  return best ? { store: best.store, mcc: best.mcc, type: best.type } : null;
}

// MCC description: our mcc.csv first, else check-mcc.sg's code list.
export function mccName(code, bundle) {
  const c = String(code || "").padStart(4, "0");
  if (bundle && bundle.mcc_names && bundle.mcc_names[c]) return { name: bundle.mcc_names[c], source: "mcc.csv" };
  if (bundle && bundle.check_mcc && bundle.check_mcc.codes && bundle.check_mcc.codes[c]) {
    return { name: bundle.check_mcc.codes[c], source: "check-mcc.sg" };
  }
  return null;
}
