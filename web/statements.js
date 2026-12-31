// Statement transaction parser (ES module port of scripts/statements.py + the
// OCBC transaction line from audit.py). Input is sanitised statement text; dates
// are the shifted dates as printed. Output txns: {card, date, amount, desc, fx, fx_ccy}
// with date as ISO "YYYY-MM-DD".

export const MONTHS = {
  JAN: 1, FEB: 2, MAR: 3, APR: 4, MAY: 5, JUN: 6,
  JUL: 7, AUG: 8, SEP: 9, OCT: 10, NOV: 11, DEC: 12,
};

const pad2 = (n) => String(n).padStart(2, "0");

export function iso(y, m, d) {
  return `${String(y).padStart(4, "0")}-${pad2(m)}-${pad2(d)}`;
}

export function addDays(isoDate, n) {
  const [y, m, d] = isoDate.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return iso(t.getUTCFullYear(), t.getUTCMonth() + 1, t.getUTCDate());
}

export function isoFromDate(date) {
  return iso(date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate());
}

export function dateFromIso(s) {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d));
}

const CITI_STMT = /Statement Date ([A-Z][a-z]+) (\d{1,2}), (\d{4})/;
// Citi PDFs print anti-fraud digits vertically in the right margin; pdf.js
// sometimes glues a fragment onto the end of a transaction line ("... 77.74 5",
// "... (1,382.94)  - K"). Trailing non-amount tokens are ignored.
const CITI_TXN = /^\s*(\d{2}) ([A-Z]{3}) (.+?)\s+(\(?[\d,]+\.\d{2}\)?)(?:\s+\S+)*\s*$/;
const UOB_STMT = /Statement Date\s+(\d{2})\s+([A-Z]{3})\s+(\d{4})/;
const UOB_TXN = /^(\d{2}) ([A-Z]{3}) (\d{2}) ([A-Z]{3})\s+(.*)$/;
const UOB_AMT = /^\s*(-?[\d,]+\.\d{2})\s*(CR|DR)?\s*$/;
const UOB_CARDS = ["UOB ABSOLUTE CASHBACK AMEX", "UOB ONE CARD", "LADY'S CARD"];
const TRUST_CYCLE = /Statement cycle .*? - (\d{1,2}) ([A-Z][a-z]{2}) (\d{4})/;
// pdf.js splits the header ("Block 262B 22 Aug 2026 - 20 Sep" / "Statement cycle"
// / "08 - 109 2026"), so fall back to the date range anywhere in the text.
const TRUST_CYCLE_RANGE = /(\d{1,2}) ([A-Z][a-z]{2}) (\d{4}) - (\d{1,2}) ([A-Z][a-z]{2})(?!\d)/;
const TRUST_TXN = /^(\d{2}) ([A-Z][a-z]{2}) (\d{2}) ([A-Z][a-z]{2})(.*)$/;
const TRUST_RATE = /1 [A-Z]{3} = [\d.]+ SGD/;
const TRUST_RATE_FULL = /^1 [A-Z]{3} = [\d.]+ SGD$/;
const TRUST_FX_INLINE = /1 [A-Z]{3} = [\d.]+ SGD\s+[\d,]+\.\d{2} [A-Z]{3}\s+([+-]?[\d,]+\.\d{2})/;
const TRUST_CARD_LABELS = ["Cashback credit card", "Freedom credit card", "Link credit card"];
// Trust pdf.js layout: the description is printed on the line above the dates,
// and the date line carries "[desc tail] [CC] FCY CCY SGD" with the rate on the
// line below, e.g. "21 Nov 23 Nov  192.36 CNY 37.26" / "1 CNY = 0.1937 SGD".
const TRUST_NOISE = /^(?:Trust Bank Singapore Limited|GST Reg No:.*|TRANSACTION DETAILS|Transaction\b.*|Posting date\b.*|Description Amount in FCY|Amount in\b.*|date(?:\s+date)?\s*(?:SGD)?|Page \d+ of \d+)$/;
const TRUST_PDF_FX = /^(.*?)\s*([+-]?[\d,]+\.\d{2})\s+([A-Z]{3})\s+([+-]?[\d,]+\.\d{2})\s*$/;
const TRUST_PDF_SGD = /^(.*?)\s*([+-]?[\d,]+\.\d{2})\s*$/;
const NON_SPEND = /FAST (?:INCOMING|CREDIT) PAYMENT|CREDIT CARD PAYMENT|CCRD|PAYMENT AT AXS|PAYMENT THANK|CASHBACK|FEE|REVERSAL|INTEREST/i;
const FEE = /\bFEE\b|MEMBERSHIP|ANNUAL|OVER LIMIT/i;

// OCBC lines come in two column orders:
//   pypdf / sanitised .md :  "   14/06 2.58-0989 BUS/MRT REF_V SINGAPORE SG"   (amount first)
//   pdf.js (browser)      :  "14/06 -0989 BUS/MRT REF_V SINGAPORE SG 2.58"     (amount last)
// Credits "(15.42CASH REBATE )" / "CASH REBATE (15.42)" match neither and are skipped.
const TXN = /^\s+(\d{2})\/(\d{2})\s+(-?[\d,]+\.\d{2})(?:-\d{4})?\s*(.*)$/;
const TXN_NAT = /^\s*(\d{2})\/(\d{2})\s+(?:-\d{4}\s+)?(.+?)\s+([\d,]+\.\d{2})\s*$/;
const OCBC_STMT = /STATEMENT DATE\s*:\s*(\d{1,2})\s+([A-Z]{3})\s+(\d{2,4})\b/;

const num = (text) => Number(String(text).replace(/,/g, ""));

export function _date(stmtYear, stmtIso, day, mon) {
  const m = typeof mon === "number" ? mon : MONTHS[String(mon).toUpperCase()];
  if (!m) throw new Error(`bad month ${mon}`);
  let cand = iso(stmtYear, m, day);
  if (cand > addDays(stmtIso, 45)) cand = iso(stmtYear - 1, m, day);
  return cand;
}

function normCard(card) {
  return card.toUpperCase().startsWith("CITI PREMIERMILES") ? "Citi PremierMiles" : card;
}

export function parseCiti(lines, stmtIso) {
  const out = [];
  let inSec = false, card = "", last = null;
  const stmtYear = Number(stmtIso.slice(0, 4));
  for (const line of lines) {
    const s = line.trim();
    if (s.includes("TRANSACTIONS FOR")) {
      inSec = true;
      card = s.split("TRANSACTIONS FOR")[1].trim();
      last = null;
      continue;
    }
    if (s.startsWith("GRAND TOTAL")) {
      inSec = false;
      last = null;
      continue;
    }
    if (!inSec) continue;
    const m = CITI_TXN.exec(line);
    if (m) {
      const [, dd, mon, rawDesc, amt] = m;
      const desc = rawDesc.trim();
      const credit = amt.startsWith("(");
      last = null;
      if (credit && NON_SPEND.test(desc)) continue;
      if (!credit && FEE.test(desc)) continue;
      const value = num(amt.replace(/[()]/g, ""));
      last = {
        card: normCard(card),
        date: _date(stmtYear, stmtIso, Number(dd), mon),
        amount: credit ? -value : value,
        desc, fx: false, fx_ccy: null,
      };
      out.push(last);
      continue;
    }
    const fm = /^FOREIGN AMOUNT ([A-Z]{3})\b/.exec(s);
    if (fm && last !== null) {
      last.fx = true;
      last.fx_ccy = fm[1];
    }
  }
  return out;
}

export function parseUob(lines, stmtIso) {
  const out = [];
  let cur = null;
  const stmtYear = Number(stmtIso.slice(0, 4));
  let i = 0;
  const n = lines.length;
  while (i < n) {
    const s = lines[i].trim();
    if (UOB_CARDS.includes(s)) {
      cur = s;
      i++;
      continue;
    }
    const m = UOB_TXN.exec(s);
    if (cur && m) {
      const [, , , d, mon, restRaw] = m;
      let desc = restRaw.trim();
      let amtLine = null;
      if (i + 1 < n && lines[i + 1].includes("Ref No")) {
        if (i + 2 < n && UOB_AMT.test(lines[i + 2])) {
          amtLine = lines[i + 2];
          i += 3;
        } else {
          i += 1;
          continue;
        }
      } else {
        const am = UOB_AMT.exec(desc);
        if (!am) {
          i += 1;
          continue;
        }
        amtLine = desc;
        desc = desc.slice(0, am.index).trim();
        i += 1;
      }
      const am = UOB_AMT.exec(amtLine.trim());
      if (am) {
        const credit = am[2] === "CR";
        if ((credit && NON_SPEND.test(desc)) || (!credit && FEE.test(desc))) continue;
        const value = num(am[1]);
        out.push({
          card: cur,
          date: _date(stmtYear, stmtIso, Number(d), mon),
          amount: credit ? -value : value,
          desc, fx: false, fx_ccy: null,
        });
      }
      continue;
    }
    i++;
  }
  return out;
}

export function parseTrust(lines, stmtIso) {
  const out = [];
  let cur = "Cashback credit card";
  const stmtYear = Number(stmtIso.slice(0, 4));
  let i = 0;
  const n = lines.length;
  let pending = []; // description lines printed above the date line (pdf.js)
  while (i < n) {
    const s = lines[i].trim();
    if (TRUST_CARD_LABELS.includes(s)) {
      cur = s;
      pending = [];
      i++;
      continue;
    }
    const m = TRUST_TXN.exec(s);
    if (!m) {
      if (TRUST_NOISE.test(s) || TRUST_RATE.test(s)) pending = [];
      else if (s) pending.push(s);
      i++;
      continue;
    }
    const [, dd, mon, , , restRaw] = m;
    const rest = restRaw.trim();
    const above = pending.join(" ").trim();
    pending = [];
    const block = rest ? [rest] : [];
    let j = i + 1;
    let rateLine = null;
    if (!rest) {
      while (j < n && !TRUST_TXN.test(lines[j].trim())) {
        block.push(lines[j].trim());
        j++;
      }
    } else if (j < n && TRUST_RATE.test(lines[j].trim())) {
      rateLine = lines[j].trim();
      j++;
    }
    i = j;
    const text = block.join(" ");
    if (!text || text.startsWith("Previous balance")) continue;
    if (text.includes("Total outstanding balance")) continue;
    let amount = null;
    let credit = false;
    let desc = "";
    let hasRate = false;
    const fx = TRUST_FX_INLINE.exec(text);
    if (fx) {
      const raw = fx[1];
      credit = raw.startsWith("+") || raw.startsWith("-");
      amount = Math.abs(num(raw));
      desc = [above, text.slice(0, fx.index).trim()].filter(Boolean).join(" ");
      hasRate = true;
    } else if (TRUST_RATE.test(text)) {
      const last = block[block.length - 1].trim();
      const parts = last.match(/[+-]?[\d,]+\.\d{2}/g) || [];
      if (!parts.length) continue;
      amount = Math.abs(num(parts[parts.length - 1]));
      credit = parts[parts.length - 1].startsWith("-") || last.startsWith("+");
      desc = block
        .filter((b) => !TRUST_RATE_FULL.test(b.trim()))
        .filter((b) => !/^[A-Z]{2,3}$/.test(b.trim()))
        .join(" ");
      desc = desc.replace(/[+-]?[\d,]+\.\d{2} [A-Z]{3} [+-]?[\d,]+\.\d{2}$/, "").trim();
      hasRate = true;
    } else {
      const pf = TRUST_PDF_FX.exec(text);
      if (pf) {
        const [, mid, , , raw] = pf;
        credit = raw.startsWith("+") || raw.startsWith("-");
        amount = Math.abs(num(raw));
        desc = [above, mid.trim()].filter(Boolean).join(" ");
        hasRate = true;
      } else {
        const m2 = TRUST_PDF_SGD.exec(text);
        if (!m2) continue;
        const raw = m2[2];
        credit = raw.startsWith("+") || raw.startsWith("-");
        amount = Math.abs(num(raw));
        // A wrapped FCY row prints the FCY amount at the end of the description
        // line and only the SGD amount beside the dates ("GEJOA ... KR 250,000.00"
        // / "12 Dec 14 Dec  245.89"). Strip it from the description.
        const wrap = rateLine && !m2[1].trim() ? /^(.*?)\s+([\d,]+\.\d{2})$/.exec(above) : null;
        if (wrap) {
          desc = wrap[1];
          hasRate = true;
        } else {
          desc = [above, m2[1].trim()].filter(Boolean).join(" ");
        }
      }
    }
    if (amount === null) continue;
    if (credit && NON_SPEND.test(desc)) continue;
    if (!credit && FEE.test(desc)) continue;
    const rate = /1 ([A-Z]{3}) = [\d.]+ SGD/.exec(rateLine || text);
    let fxCcy = rate ? rate[1] : null;
    if (!fxCcy) {
      const tail = /([A-Z]{3})\s+[+-]?[\d,]+\.\d{2}$/.exec(text);
      if (tail) fxCcy = tail[1];
    }
    out.push({
      card: cur,
      date: _date(stmtYear, stmtIso, Number(dd), mon),
      amount: credit ? -amount : amount,
      desc, fx: Boolean(fx || hasRate), fx_ccy: fxCcy,
    });
  }
  return out;
}

export function statementDate(text) {
  let m = CITI_STMT.exec(text);
  if (m) return iso(Number(m[3]), MONTHS[m[1].toUpperCase().slice(0, 3)], Number(m[2]));
  m = UOB_STMT.exec(text);
  if (m) return iso(Number(m[3]), MONTHS[m[2]], Number(m[1]));
  m = TRUST_CYCLE.exec(text);
  if (m) return iso(Number(m[3]), MONTHS[m[2].toUpperCase()], Number(m[1]));
  m = TRUST_CYCLE_RANGE.exec(text);
  if (m) {
    const y = Number(m[3]);
    const sm = MONTHS[m[2].toUpperCase()], em = MONTHS[m[5].toUpperCase()];
    if (sm && em) return iso(em < sm ? y + 1 : y, em, Number(m[4]));
  }
  return null;
}

// OCBC statement date when the text still carries "STATEMENT DATE : 14 APR 25".
// Many sanitised files have that value blank, so the caller falls back to the
// year-token + latest-month heuristic.
export function ocbcStatementDate(text) {
  const m = OCBC_STMT.exec(text);
  if (!m) return null;
  let y = Number(m[3]);
  if (y < 100) y += 2000;
  return iso(y, MONTHS[m[2]], Number(m[1]));
}

export function parseOcbc(lines, text) {
  const yearMatch = /\b(20\d{2})\b/.exec(text);
  const year = yearMatch ? Number(yearMatch[1]) : new Date().getUTCFullYear();
  const seen = new Set();
  for (const line of lines) {
    const m = TXN.exec(line) || TXN_NAT.exec(line);
    if (m) seen.add(Number(m[2]));
  }
  const maxMonth = seen.size ? Math.max(...seen) : 1;
  const anchorMonth = seen.has(1) && seen.has(12) ? 1 : maxMonth;
  const anchor = ocbcStatementDate(text) || iso(year, anchorMonth, 15);
  // card sections: uppercase title line containing CREDIT CARD up to SUBTOTAL
  const sections = [];
  for (let i = 0; i < lines.length; i++) {
    const t = lines[i].trim();
    if (!t || t !== t.toUpperCase() || !t.includes("CREDIT CARD")) continue;
    for (let j = i + 1; j < lines.length; j++) {
      if (lines[j].includes("SUBTOTAL")) {
        sections.push({ title: t, start: i + 1, end: j });
        break;
      }
    }
  }
  const out = [];
  for (let i = 0; i < lines.length; i++) {
    let dd, mm, amtRaw, desc;
    const m = TXN.exec(lines[i]);
    if (m) {
      [, dd, mm, amtRaw, desc] = m;
    } else {
      const n = TXN_NAT.exec(lines[i]);
      if (!n) continue;
      [, dd, mm, desc, amtRaw] = n;
    }
    const sec = sections.find((s) => i >= s.start && i < s.end);
    out.push({
      card: sec ? sec.title : null,
      date: _date(Number(anchor.slice(0, 4)), anchor, Number(dd), Number(mm)),
      amount: num(amtRaw),
      desc: desc.trim(),
      fx: false, fx_ccy: null,
    });
  }
  return out;
}

export function detectBank(text) {
  if (text.includes("Citibank Singapore Ltd")) return "citi";
  if (text.includes("United Overseas Bank Limited")) return "uob";
  if (text.includes("Trust Bank Singapore Limited")) return "trust";
  if (/^\s*OCBC\b.*CREDIT CARD\s*$/m.test(text)) return "ocbc";
  return null;
}

export function parseStatement(text) {
  const lines = text.split(/\r?\n/);
  const joined = lines.join("\n");
  const bank = detectBank(joined);
  if (!bank) return { bank: null, stmtDate: null, txns: [] };
  if (bank === "ocbc") {
    return { bank, stmtDate: ocbcStatementDate(joined), txns: parseOcbc(lines, joined) };
  }
  const stmtDate = statementDate(joined);
  if (!stmtDate) return { bank, stmtDate: null, txns: [] };
  const txns = bank === "citi" ? parseCiti(lines, stmtDate)
    : bank === "uob" ? parseUob(lines, stmtDate)
    : parseTrust(lines, stmtDate);
  return { bank, stmtDate, txns };
}
