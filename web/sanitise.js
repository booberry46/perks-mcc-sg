// Browser-side port of sanitise.py (Phase 1, option A1).
// Same contract: identity is redacted to stable tokens, money is exact, dates
// are shifted by one per-session offset, anything unrecognised fails closed.
// Runs in the tab only — nothing here touches the network.

export const PREFIX = {
  customer: "CUSTOMER",
  person: "PERSON",
  card: "CARD",
  account: "ACCT",
  ref: "REF",
  nric: "NRIC",
  phone: "PHONE",
  email: "EMAIL",
  address: "ADDR",
};

// "dob" is not listed: Python's PREFIX.get("dob", "DOB") -> "DOB".

export const RULES = [
  ["nric", /[STFGM]\d{7}[A-Z]/g],
  ["email", /\b[\w.+-]+@[\w-]+\.[\w.-]+\b/g],
  // US number printed without the "+", e.g. "DeepSeek 18811630207 HK".
  ["phone", /(?:\+?65[\s-]?)?\b[89]\d{3}[\s-]?\d{4}\b|\+\d{1,3}[\s-]?\d{7,12}\b|\b1[2-9]\d{9}\b/g],
  ["card", /(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)/g],
  ["card", /(?<!\w)\d{0,6}[ -]?[*\u2022xX][*\u2022xX -]*\d{4}(?!\w)/g],
  ["ref", /(?<=BUS\/MRT )\d{9}(?!\d)/g],
  ["ref", /(?<=Ref No\. : )\d{10,30}(?!\d)/g],
];

const SHORT_VALUE = 4;

// ---------------------------------------------------------------------------
// Dates
// ---------------------------------------------------------------------------

const MONTH_NAMES = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const MONTH_INDEX = Object.fromEntries(
  MONTH_NAMES.map((name, i) => [name.slice(0, 3).toLowerCase(), i + 1]),
);
const MONTH =
  "Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|" +
  "Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|" +
  "Dec(?:ember)?";

const YMD_NUM = /(?<!\d)(?<y>\d{4})(?<sep>[/.\-])(?<m>\d{1,2})\k<sep>(?<d>\d{1,2})(?!\d)/g;
const DMY_NUM = /(?<!\d)(?<d>\d{1,2})(?<sep>[/.\-])(?<m>\d{1,2})\k<sep>(?<y>\d{4}|\d{2})(?!\d)/g;
const ALPHA_DATE = new RegExp(
  "(?<!\\w)(?:" +
    "(?<d>\\d{1,2})(?<s1>[ \\t\\-/.]*)(?<mon>" + MONTH + ")" +
    "(?<s2>[ \\t\\-/.,]*)(?<y>(?:\\d{4}|\\d{2}))(?!\\d)" +
    "(?!\\s*(?:" + MONTH + ")\\b)" +
    "|" +
    "(?<mon_md>" + MONTH + ")(?<s3>[ \\t\\-/.]*)(?<d_md>\\d{1,2})" +
    "(?<s4>[ \\t\\-/.,]*)(?<y_md>\\d{4})(?!\\d)" +
    "|" +
    "(?<mon_my>" + MONTH + ")(?<s5>[ \\t\\-/.,]+)(?<y_my>\\d{4})" +
    "(?!\\d)(?!\\s*[,/-]\\s*\\d)" +
    "|" +
    "(?<!\\d[ \\t])(?<!\\d\\d[ \\t])(?<mon_my2>" + MONTH + ")(?<s6>[ \\t\\-/.,]+)(?<y_my2>\\d{2})" +
    "(?!\\d)(?!\\s*[,/-]\\s*\\d)" +
    ")",
  "gi",
);
const DATE_PATTERNS = [YMD_NUM, DMY_NUM, ALPHA_DATE];

const SHORT_DMY = /(?<![\d/])(?<d>\d{1,2})\/(?<m>\d{1,2})(?![\d/])/g;

const SHORT_ALPHA = new RegExp(
  "(?<![\\w\\d.])(?<d>\\d{1,2})(?<s1>[ \\t\\-/.]*)(?<mon>" + MONTH + ")(?!\\w)\\.?" +
    // Block a following year ("2026", "26") or the next date's day ("05 Jun 07 Jun").
    // A following money amount ("164.00", "124,000.00") or other number
    // ("00000", 5+ digits) is not a year: allow the shift.
    "(?![ \\t\\-/.,]*(?:\\d{4}(?!\\d)(?!\\.\\d)(?!,\\d{3})|\\d{2}(?!\\d)(?!\\.\\d)(?!,\\d{3})(?!\\s+(?:" + MONTH + ")\\b)))",
  "gi",
);

// A date on a DOB label is identity, not a date to shift.
const DOB_LABEL = new RegExp(
  "(?<!\\w)(?:date\\s+of\\s+birth|birth\\s*date|birthdate|d\\.?\\s*o\\.?\\s*b\\.?)" +
    "(?!\\w)\\s*[:：]?\\s*",
  "gi",
);

const DATE_RESIDUE = [
  /(?<!\d)\d{1,2}(?<sep>[/.\-])\d{1,2}\k<sep>\d{2,4}(?!\d)/g,
  /(?<!\d)\d{4}(?<sep>[/\-])\d{1,2}\k<sep>\d{1,2}(?!\d)/g,
  new RegExp("(?<!\\w)\\d{1,2}[ \\t\\-/.]*(?:" + MONTH + ")(?!\\w)\\.?[ \\t\\-/.,]*\\d{2,4}(?!\\d)", "gi"),
  new RegExp("(?<!\\w)(?:" + MONTH + ")(?!\\w)\\.?[ \\t\\-/.,]*\\d{1,2}(?:st|nd|rd|th)?,?[ \\t\\-/.,]*\\d{2,4}(?!\\d)", "gi"),
  new RegExp("(?<!\\w)(?:" + MONTH + ")(?!\\w)\\.?[ \\t\\-/.,]+\\d{4}(?!\\d)", "gi"),
  new RegExp("(?<!\\w)\\d{1,2}[ \\t\\-/.]*(?:" + MONTH + ")(?!\\w)\\.?(?![ \\t\\-/.,]*\\d)", "gi"),
  new RegExp("(?<!\\w)(?:" + MONTH + ")(?!\\w)\\.?[ \\t\\-/.,]+\\d{1,2}(?![ \\t\\-/.,]*\\d)", "gi"),
];

const UNCLASSIFIED_DIGITS = /(?<!\$)\b\d{9,}\b/g;

export const MIN_OFFSET_DAYS = 60;
export const MAX_OFFSET_DAYS = 900;

const MS_DAY = 86400000;

function makeDate(y, m, d) {
  if (!Number.isInteger(y) || !Number.isInteger(m) || !Number.isInteger(d)) return null;
  const dt = new Date(0);
  dt.setUTCFullYear(y, m - 1, d);
  dt.setUTCHours(0, 0, 0, 0);
  if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== m - 1 || dt.getUTCDate() !== d) return null;
  return dt;
}

// Python's _dt.date(y, m, d) + timedelta(days=offset). Returns {year, month, day} or null.
function shifted(year, month, day, offsetDays) {
  const base = makeDate(Number(year), Number(month), Number(day));
  if (base === null) return null;
  const dt = new Date(base.getTime() + offsetDays * MS_DAY);
  return { year: dt.getUTCFullYear(), month: dt.getUTCMonth() + 1, day: dt.getUTCDate() };
}

function addDays(date, offsetDays) {
  const dt = new Date(date.getTime() + offsetDays * MS_DAY);
  return { year: dt.getUTCFullYear(), month: dt.getUTCMonth() + 1, day: dt.getUTCDate() };
}

function monthNumber(token) {
  return MONTH_INDEX[token.slice(0, 3).toLowerCase()];
}

function formatMonth(original, month) {
  const full = MONTH_NAMES[month - 1];
  const name = original.length === 3 ? full.slice(0, 3) : full;
  if (original === original.toUpperCase() && original !== original.toLowerCase()) return name.toUpperCase();
  if (original === original.toLowerCase() && original !== original.toUpperCase()) return name.toLowerCase();
  return name;
}

function yearNumber(year) {
  return year.length === 4 ? Number(year) : 2000 + Number(year);
}

function formatYear(original, year) {
  const s = String(year);
  return original.length === 4 ? s.padStart(4, "0") : String(year % 100).padStart(2, "0");
}

function pad2(n) {
  return String(n).padStart(2, "0");
}

function shortDate(year, month, day, anchor) {
  const ref = makeDate(anchor[0], anchor[1], 15);
  let best = null;
  for (const y of [year, year - 1]) {
    const cand = makeDate(y, month, day);
    if (cand === null) continue;
    if (best === null || Math.abs(cand.getTime() - ref.getTime()) < Math.abs(best.getTime() - ref.getTime())) {
      best = cand;
    }
  }
  return best;
}

function shortAlphaDate(match, anchor) {
  const g = match.groups;
  return shortDate(anchor[0], monthNumber(g.mon), Number(g.d), anchor);
}

function shortDmySub(match, offsetDays, anchor) {
  const g = match.groups;
  const date = shortDate(anchor[0], Number(g.m), Number(g.d), anchor);
  if (date === null) return match[0];
  const n = addDays(date, offsetDays);
  const day = g.d.length === 2 ? pad2(n.day) : String(n.day);
  const month = g.m.length === 2 ? pad2(n.month) : String(n.month);
  return `${day}/${month}`;
}

function shortAlphaSub(match, offsetDays, anchor) {
  const date = shortAlphaDate(match, anchor);
  if (date === null) return match[0];
  const g = match.groups;
  const n = addDays(date, offsetDays);
  const day = g.d.length === 2 ? pad2(n.day) : String(n.day);
  const month = formatMonth(g.mon, n.month);
  return `${day}${g.s1}${month}`;
}

function ymdNumSub(match, offsetDays) {
  const g = match.groups;
  const n = shifted(g.y, g.m, g.d, offsetDays);
  if (n === null) return match[0];
  const month = g.m.length === 2 ? pad2(n.month) : String(n.month);
  const day = g.d.length === 2 ? pad2(n.day) : String(n.day);
  return `${String(n.year).padStart(4, "0")}${g.sep}${month}${g.sep}${day}`;
}

function dmyNumSub(match, offsetDays) {
  const g = match.groups;
  const n = shifted(yearNumber(g.y), g.m, g.d, offsetDays);
  if (n === null) return match[0];
  const day = g.d.length === 2 ? pad2(n.day) : String(n.day);
  const month = g.m.length === 2 ? pad2(n.month) : String(n.month);
  return `${day}${g.sep}${month}${g.sep}${formatYear(g.y, n.year)}`;
}

function alphaSub(match, offsetDays) {
  const g = match.groups;
  let d, mon, y, s1, s2, dayFirst;
  if (g.d != null) {
    d = g.d; mon = g.mon; y = g.y; s1 = g.s1; s2 = g.s2; dayFirst = true;
  } else if (g.d_md != null) {
    d = g.d_md; mon = g.mon_md; y = g.y_md; s1 = g.s3; s2 = g.s4; dayFirst = false;
  } else {
    const monMy = g.mon_my != null ? g.mon_my : g.mon_my2;
    const yMy = g.y_my != null ? g.y_my : g.y_my2;
    const sMy = g.mon_my != null ? g.s5 : g.s6;
    const n = shifted(yearNumber(yMy), monthNumber(monMy), 1, offsetDays);
    if (n === null) return match[0];
    return `${formatMonth(monMy, n.month)}${sMy}${formatYear(yMy, n.year)}`;
  }
  const n = shifted(yearNumber(y), monthNumber(mon), Number(d), offsetDays);
  if (n === null) return match[0];
  const day = d.length === 2 ? pad2(n.day) : String(n.day);
  const month = formatMonth(mon, n.month);
  const year = formatYear(y, n.year);
  return dayFirst ? `${day}${s1}${month}${s2}${year}` : `${month}${s1}${day}${s2}${year}`;
}

function matchDate(match) {
  const g = match.groups;
  if (g.m != null) return shifted(yearNumber(g.y), g.m, g.d, 0);
  if (g.y != null) return shifted(yearNumber(g.y), monthNumber(g.mon), g.d, 0);
  if (g.y_md != null) return shifted(g.y_md, monthNumber(g.mon_md), g.d_md, 0);
  if (g.y_my != null || g.y_my2 != null) {
    const yMy = g.y_my != null ? g.y_my : g.y_my2;
    const monMy = g.mon_my != null ? g.mon_my : g.mon_my2;
    return shifted(yearNumber(yMy), monthNumber(monMy), 1, 0);
  }
  return null;
}

function findAnchor(text) {
  for (const pattern of DATE_PATTERNS) {
    for (const match of matches(pattern, text)) {
      const date = matchDate(match);
      if (date !== null) return [date.year, date.month];
    }
  }
  return null;
}

// replace() hands the callback a plain string; the date sub-handlers want the
// Python-like match object with `.groups`. Wrap it.
function sub(text, pattern, fn) {
  return text.replace(pattern, (...args) => {
    const groups = args[args.length - 1];
    return fn({ 0: args[0], groups });
  });
}

export function shiftDates(text, offsetDays, anchor = null) {
  if (!offsetDays) return text;
  text = sub(text, YMD_NUM, (m) => ymdNumSub(m, offsetDays));
  text = sub(text, DMY_NUM, (m) => dmyNumSub(m, offsetDays));
  text = sub(text, ALPHA_DATE, (m) => alphaSub(m, offsetDays));
  if (anchor !== null) {
    text = sub(text, SHORT_DMY, (m) => shortDmySub(m, offsetDays, anchor));
    text = sub(text, SHORT_ALPHA, (m) => shortAlphaSub(m, offsetDays, anchor));
  }
  return text;
}

function* matches(pattern, text) {
  pattern.lastIndex = 0;
  yield* text.matchAll(pattern);
}

export function findResidue(text) {
  const consumed = new Array(text.length).fill(false);
  for (const pattern of DATE_PATTERNS) {
    for (const match of matches(pattern, text)) {
      if (matchDate(match) !== null) {
        for (let i = match.index; i < match.index + match[0].length; i++) consumed[i] = true;
      }
    }
  }
  const anchor = findAnchor(text);
  if (anchor !== null) {
    for (const match of matches(SHORT_ALPHA, text)) {
      if (shortAlphaDate(match, anchor) !== null) {
        for (let i = match.index; i < match.index + match[0].length; i++) consumed[i] = true;
      }
    }
  }
  let blanked = "";
  for (let i = 0; i < text.length; i++) blanked += consumed[i] ? " " : text[i];
  const out = [];
  for (const pattern of DATE_RESIDUE) {
    for (const match of matches(pattern, blanked)) {
      out.push(text.slice(match.index, match.index + match[0].length));
    }
  }
  return out;
}

function stickyOf(pattern) {
  const flags = pattern.flags.replace(/[gy]/g, "") + "y";
  return new RegExp(pattern.source, flags);
}

export function tokeniseDobs(text, mapping, report = null) {
  const out = [];
  let pos = 0;
  for (const label of matches(DOB_LABEL, text)) {
    if (label.index < pos) continue;
    const start = label.index + label[0].length;
    let best = null;
    for (const pattern of DATE_PATTERNS) {
      const sticky = stickyOf(pattern);
      sticky.lastIndex = start;
      const m = sticky.exec(text);
      if (m && (best === null || m[0].length > best[0].length)) best = m;
    }
    if (best === null) continue;
    const raw = best[0];
    if (report !== null) (report.dob ??= []).push(raw);
    out.push(text.slice(pos, best.index));
    out.push(tokenFor(mapping, "dob", raw));
    pos = best.index + raw.length;
  }
  out.push(text.slice(pos));
  return out.join("");
}

// ---------------------------------------------------------------------------
// Identity
// ---------------------------------------------------------------------------

export function loadIdentities(source) {
  const out = {};
  if (!source) return out;
  for (let line of source.split(/\r?\n/)) {
    line = line.trim();
    if (!line || line.startsWith("#") || !line.includes(":")) continue;
    const idx = line.indexOf(":");
    const category = line.slice(0, idx).trim().toLowerCase();
    const value = line.slice(idx + 1).trim();
    if (value) (out[category] ??= []).push(value);
  }
  for (const values of Object.values(out)) values.sort((a, b) => b.length - a.length);
  return out;
}

export function tokenFor(mapping, category, value) {
  const bucket = (mapping[category] ??= {});
  for (const [existing, token] of Object.entries(bucket)) {
    if (existing.toLowerCase() === value.toLowerCase()) return token;
  }
  const prefix = PREFIX[category] ?? category.toUpperCase();
  const index = Object.keys(bucket).length;
  const token = index < 26
    ? `${prefix}_${String.fromCharCode(65 + index)}`
    : `${prefix}_${index + 1}`;
  bucket[value] = token;
  return token;
}

export function mask(value) {
  const words = value.split(/\s+/).filter(Boolean);
  return words.map((w) => (w ? w[0] + "*".repeat(w.length - 1) : "")).join(" ");
}

export function findUnclassified(text, residue = []) {
  return [...matches(UNCLASSIFIED_DIGITS, text)].map((m) => m[0]).concat(residue);
}

function masked(text, values) {
  text = text.replace(UNCLASSIFIED_DIGITS, (m) => mask(m));
  for (const value of [...new Set(values)].sort((a, b) => b.length - a.length)) {
    text = text.split(value).join(mask(value));
  }
  return text;
}

export function maskUnclassified(text, values = []) {
  return masked(text, values);
}

function escapeRegex(s) {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

export function identityPattern(value) {
  const words = value.match(/[\p{L}\p{N}]+/gu) ?? [];
  const lead = value.match(/^[^\p{L}\p{N}_]*/u)[0];
  let pattern = escapeRegex(lead) + words.map(escapeRegex).join("[^\\p{L}\\p{N}]+");
  if (words.reduce((n, w) => n + w.length, 0) < SHORT_VALUE) {
    pattern = "(?<![\\p{L}\\p{N}_])" + pattern + "(?![\\p{L}\\p{N}_])";
  }
  return new RegExp(pattern, "giu");
}

export function unmatchedIdentities(text, identities) {
  const out = [];
  for (const category of Object.keys(identities).sort()) {
    for (const value of identities[category]) {
      if (!identityPattern(value).test(text)) out.push([category, value]);
    }
  }
  return out;
}

export function substitute(text, mapping, identities, report = null) {
  for (const category of Object.keys(identities).sort()) {
    for (const value of identities[category]) {
      const pattern = identityPattern(value);
      if (report !== null) {
        const hits = [...matches(pattern, text)].map((m) => m[0]);
        if (hits.length) (report[category] ??= []).push(...hits);
      }
      const token = tokenFor(mapping, category, value);
      text = text.replace(pattern, token);
    }
  }
  for (const [category, rule] of RULES) {
    text = text.replace(rule, (hit) => {
      if (report !== null) (report[category] ??= []).push(hit);
      return tokenFor(mapping, category, hit);
    });
  }
  return text;
}

export function sanitise(text, mapping, identities, offsetDays) {
  const report = {};
  let cleaned = substitute(text, mapping, identities, report);
  cleaned = tokeniseDobs(cleaned, mapping, report);
  const residue = findResidue(cleaned);
  const anchor = findAnchor(cleaned);
  cleaned = shiftDates(cleaned, offsetDays, anchor);
  return [cleaned, report, findUnclassified(cleaned, residue)];
}

// ---------------------------------------------------------------------------
// Reporting (same shape as sanitise.py)
// ---------------------------------------------------------------------------

export function maskedExcerpt(line, values = [], limit = 72) {
  const collapsed = masked(line, values).split(/\s+/).filter(Boolean).join(" ");
  return collapsed.slice(0, limit) + (collapsed.length > limit ? "…" : "");
}

export function unclassifiedExcerpts(text, values = []) {
  const out = [];
  const lines = text.split(/\r?\n/);
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (new RegExp(UNCLASSIFIED_DIGITS.source).test(line) || values.some((v) => line.includes(v))) {
      out.push([i + 1, maskedExcerpt(line, values)]);
    }
  }
  return out;
}

export function reportLines(stem, live, noun, unmatched, report, unclassified, excerpts) {
  const out = [`${stem}:  ${live} live identity ${noun}`];
  if (unmatched.length) {
    out.push(`  ${unmatched.length} of ${live} matched nothing in this document:`);
    for (const [category, value] of unmatched.slice(0, 8)) {
      out.push(`    ${category.padEnd(12)} ${mask(value)}`);
    }
    if (unmatched.length > 8) out.push(`    (+${unmatched.length - 8} more)`);
  }
  const reportKeys = Object.keys(report).sort();
  if (!reportKeys.length && !unclassified.length) {
    out.push("  nothing detected — check this is the document you meant");
  }
  for (const category of reportKeys) {
    const values = report[category];
    const preview = values.slice(0, 3).map(mask).join(", ");
    const more = values.length > 3 ? ` (+${values.length - 3} more)` : "";
    out.push(`  ${category.padEnd(12)} ${String(values.length).padStart(4)}  ${preview}${more}`);
  }
  if (unclassified.length) {
    const preview = unclassified.slice(0, 3).map(mask).join(", ");
    const where = excerpts.length ? `   lines ${excerpts.map(([n]) => n).join(", ")}` : "";
    out.push(`  ${"UNCLASSIFIED".padEnd(12)} ${String(unclassified.length).padStart(4)}  ${preview}${where}`);
    for (const [number, excerpt] of excerpts.slice(0, 4)) {
      out.push(`    line ${number}: ${excerpt}`);
    }
  }
  return out;
}

export function suggestedEntries(unclassified) {
  return [...new Set(unclassified)].map((value) => `account: ${value}`);
}
