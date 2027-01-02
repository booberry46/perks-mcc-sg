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
