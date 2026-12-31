// Rewards actually credited on the sanitised statement text, per bank format.
// Returns [{unit:"S$"|"miles"|"points", label, amount, available|null}].

const NUM_ROW = /^\s*([\d,]+(?:\.\d{2})?)(?:\s+([\d,]+(?:\.\d{2})?)){4,7}\s*$/;
const toNum = (s) => Number(String(s).replace(/,/g, ""));

function summaryRow(text, header) {
  const i = text.indexOf(header);
  if (i < 0) return null;
  for (const line of text.slice(i, i + 900).split(/\r?\n/)) {
    if (!NUM_ROW.test(line)) continue;
    const toks = line.trim().split(/\s+/);
    return { earned: toNum(toks[1]) + toNum(toks[2]), available: toNum(toks[toks.length - 1]) };
  }
  return null;
}

export function statementCredits(text, bank) {
  const items = [];
  if (bank === "ocbc") {
    let n = 0, sum = 0;
    // pypdf: "(15.42CASH REBATE )"; pdf.js: "CASH REBATE (15.42)"
    for (const m of text.matchAll(/(\d[\d,]*\.\d{2})\s*CASH REBATE|CASH REBATE\s*\(([\d,]+\.\d{2})\)/g)) {
      sum += toNum(m[1] || m[2]);
      n++;
    }
    if (n) items.push({ unit: "S$", label: "OCBC CASH REBATE", amount: sum, available: null });
  } else if (bank === "citi") {
    const cb = summaryRow(text, "YOUR CASH BACK SUMMARY");
    if (cb) items.push({ unit: "S$", label: "Citi cash back earned this month", amount: cb.earned, available: cb.available });
    const mi = summaryRow(text, "YOUR CITI MILES SUMMARY");
    if (mi) items.push({ unit: "miles", label: "Citi Miles earned this month", amount: mi.earned, available: mi.available });
  } else if (bank === "trust") {
    let n = 0, sum = 0;
    for (const m of text.matchAll(/Cashback \+([\d,]+\.\d{2})/g)) {
      sum += toNum(m[1]);
      n++;
    }
    if (n) items.push({ unit: "S$", label: "Trust Cashback", amount: sum, available: null });
  } else if (bank === "uob") {
    let n = 0, sum = 0;
    for (const m of text.matchAll(/UOB ABSOLUTE CASHBACK\s+([\d,]+\.\d{2})\s+CR/gi)) {
      sum += toNum(m[1]);
      n++;
    }
    if (n) items.push({ unit: "S$", label: "UOB Absolute Cashback", amount: sum, available: null });
  }
  return items;
}
