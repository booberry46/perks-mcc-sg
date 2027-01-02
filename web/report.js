// Turns sanitised statements into numbers: printed credits, modelled value
// per card (miles first), best card per MCC, and unconfirmed descriptors.
import { evaluateCard, bestByMcc, normDesc, MILE_LOW, MILE_HIGH } from "./audit.js";
import { parseStatement } from "./statements.js";
import { statementCredits } from "./credits.js";

// Shop-lookup copy: miles first with ties listed at their rate, cashback as a
// footnote (bestByMcc values miles at the 1.5 c/mi end). Cards whose bonus
// carries a condition (*) or a minimum spend (†) are marked; the caller
// unions conds / mins across rows and prints them once.
export const shortCard = (n) => n.replace(/ (Credit Card|Card|World Mastercard)$/, "");
const shortLabel = (l) => l.split(" (")[0];
const shortCond = (c) => {
  if (/selected categor/i.test(c)) {
    const cap = c.match(/capped at (S\$[\d,]+)\/month/);
    return cap ? `selected category (capped ${cap[1]}/mo)` : "selected category";
  }
  if (/channel/i.test(c)) return "contactless/online";
  if (/^online, SGD$|online transactions? (charged in|in) SGD/i.test(c)) return "online, SGD";
  return c.replace(/\s*\(cl\.?[^)]*\)/g, "").split(/[.;] /)[0].trim();
};
export function lookupLines(offers) {
  const miles = offers.filter((o) => o.kind === "points");
  const cash = offers.find((o) => o.kind !== "points");
  if (!miles.length) {
    return { lines: ["no miles card earns a bonus on this code — excluded or base rate only"], conds: [], mins: [] };
  }
  const top = miles[0].valuePerDollar;
  const tied = miles.filter((o) => Math.abs(o.valuePerDollar - top) < 1e-9);
  const next = miles.find((o) => o.valuePerDollar < top - 1e-9);
  const shown = [...tied, ...(next ? [next] : []), ...(cash ? [cash] : [])];
  const fmt = (o) => shortCard(o.name) + (o.cond ? "*" : "") + (o.minSpend ? "†" : "");
  const lines = [`${shortLabel(tied[0].label)}  ${tied.map(fmt).join(" · ")}`];
  if (next) lines.push(`next ${shortLabel(next.label)}  ${fmt(next)}`);
  if (cash) lines.push(`cashback  ${fmt(cash)} ${shortLabel(cash.label).replace(" cashback", "")} (≈ ${(cash.valuePerDollar / MILE_LOW).toFixed(1)} mi/S$)`);
  const conds = shown.filter((o) => o.cond).map((o) => `${shortCard(o.name)}: ${shortCond(o.cond)}`);
  const mins = shown.filter((o) => o.minSpend).map((o) => [shortCard(o.name), o.minSpend]);
  return { lines, conds, mins };
}

export const fmtS$ = (x) => `S$${x.toLocaleString("en-SG", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
export const fmtInt = (x) => Math.round(x).toLocaleString("en-SG");
const s$ = fmtS$;
const n0 = fmtInt;
const pad = (s, w) => String(s).padEnd(w);

const STOP_WORDS = new Set(["CREDIT", "CARD", "MASTERCARD", "VISA", "AMEX"]);
function nameTokens(s) {
  return new Set(normDesc(s).replace(/[^A-Z0-9' ]+/g, " ").split(" ").filter((t) => t && !STOP_WORDS.has(t)));
}

// Match a card label printed on the statement (plus its bank) to a bundle card:
// every label token must appear in the card name; fewest extra card tokens wins.
export function matchHeldCard(label, bank, cards) {
  const lt = nameTokens(label);
  if (bank) for (const t of nameTokens(bank)) lt.add(t);
  if (!lt.size) return null;
  let best = null, bestExtra = Infinity;
  for (const c of cards) {
    const ct = nameTokens(c.name);
    let ok = true;
    for (const t of lt) if (!ct.has(t)) { ok = false; break; }
    if (!ok) continue;
    const extra = ct.size - lt.size;
    if (extra < bestExtra) { best = c.id; bestExtra = extra; }
  }
  return best;
}

export function summarise(bundle, statements, profile, opts = {}) {
  // 1. Measured credits printed on the statements
  const creditTotals = new Map(); // label -> {unit, amount, available}
  const heldLabels = new Map(); // card label printed on a statement -> bank
  for (const st of statements) {
    const parsed = parseStatement(st.text);
    const bank = parsed.bank;
    if (!bank) continue;
    for (const t of parsed.txns) if (t.card && !heldLabels.has(t.card)) heldLabels.set(t.card, bank);
    for (const item of statementCredits(st.text, bank)) {
      const key = `${item.unit}|${item.label.replace(/ \(\d+ lines?\)$/, "")}`;
      const cur = creditTotals.get(key) || { unit: item.unit, label: item.label, amount: 0, available: null };
      cur.amount += item.amount;
      if (item.available !== null) cur.available = Math.max(cur.available ?? -Infinity, item.available);
      cur.label = item.label;
      creditTotals.set(key, cur);
    }
  }

  // 2. Spend profile and modelled value per card
  const rows = profile.rows;
  const months = [...new Set(rows.map((r) => r.date.slice(0, 7)))].sort();
  const unconf = rows.filter((r) => r.mcc === null && !r.fee);
  const unconfSum = unconf.reduce((a, r) => a + r.amount, 0);
  const evaluated = bundle.cards.map((c) => evaluateCard(c, rows, opts));
  const pointsCards = evaluated.filter((e) => e.kind === "points").sort((a, b) => b.totals.miles - a.totals.miles);
  const cashCards = evaluated.filter((e) => e.kind !== "points").sort((a, b) => b.totals.s$Low - a.totals.s$Low);
  const best = pointsCards[0];
  // Confirmed spend: every non-fee row with a confirmed MCC, before any card's
  // exclusions (best.totals.eligible is lower when the best card excludes rows).
  const spend = rows.filter((r) => !r.fee && r.mcc !== null).reduce((a, r) => a + r.amount, 0);

  // 3. Best card per MCC (where the spend is)
  const mccRows = bestByMcc(profile, bundle.cards, opts).filter((r) => r.spend > 0 && r.offers.length);

  // 4. Unconfirmed descriptors grouped
  const byDesc = new Map();
  for (const r of unconf) {
    const cur = byDesc.get(r.desc) || { count: 0, amount: 0 };
    cur.count++;
    cur.amount += r.amount;
    byDesc.set(r.desc, cur);
  }
  const unconfRows = [...byDesc.entries()]
    .map(([desc, v]) => ({ desc, count: v.count, amount: v.amount }))
    .sort((a, b) => b.amount - a.amount);

  // Cards printed on the statements, matched to bundle cards so the report can
  // compare the model and the printed credits on the same spend.
  const held = [...heldLabels]
    .map(([label, bank]) => {
      const cardId = matchHeldCard(label, bank, bundle.cards);
      const e = cardId ? evaluated.find((x) => x.id === cardId) : null;
      return { label, cardId, name: e ? e.name : null, miles: e ? e.totals.miles : 0, eligible: e ? e.totals.eligible : 0 };
    })
    .filter((h) => h.cardId);

  return {
    banks: profile.banks,
    credits: [...creditTotals.values()],
    held,
    notParsed: profile.notParsed,
    months,
    unconf,
    unconfSum,
    evaluated,
    pointsCards,
    cashCards,
    best,
    spend,
    mccRows,
    unconfRows,
  };
}

export function buildReport(bundle, statements, profile, opts = {}) {
  const out = [];
  const s = summarise(bundle, statements, profile, opts);
  const banks = s.banks.join(", ") || "none";

  out.push(`MEASURED — rewards credited on the statements you gave (${statements.length} file(s); banks: ${banks})`);
  if (s.credits.length === 0) {
    out.push("  (no readable reward summary lines in these statements)");
  } else {
    for (const c of s.credits) {
      const amt = c.unit === "miles" ? `${n0(c.amount)} mi` : s$(c.amount);
      let line = `  ${pad(c.label, 42)} ${amt.padStart(10)}`;
      if (c.available !== null) {
        line += `   total available ${c.unit === "miles" ? n0(c.available) + " mi" : s$(c.available)}`;
      }
      out.push(line);
    }
  }
  if (s.notParsed.length) {
    out.push(`  not read (statement format not supported yet — spend and credits excluded): ${s.notParsed.join(", ")}`);
  }

  const months = s.months;
  const span = months.length ? `${months[0]} to ${months[months.length - 1]}` : "none";

  out.push("");
  out.push(`MODELLED — your confirmed spend routed to each card (${months.length} month(s), ${span}; dates are the shifted dates on the sanitised statements)`);
  out.push(`  confirmed spend ${s$(s.spend)}; unconfirmed ${s.unconf.length} tx (${s$(s.unconfSum)}) not counted; fees/charges and excluded rows earn nothing`);
  out.push("");
  out.push("  BEST MILES — one card for all this spend (miles first; S$ at 1.5-2.0 c/mi):");
  if (s.best && s.best.totals.miles > 0) {
    for (const e of s.pointsCards) {
      const t = e.totals;
      const card = bundle.cards.find((c) => c.id === e.id);
      const alt = card.alt ? ` | ${n0(t.altMiles)} ${card.alt.label}` : "";
      const which = card.unit === "miles" ? "" : " (KF)";
      out.push(`  ${pad(e.name, 30)} ${n0(t.miles).padStart(9)} mi${which}${alt}   ${s$(t.s$Low)}-${s$(t.s$High)}   ${n0(t.miles / Math.max(1, t.months))}/mo`);
    }
  } else {
    out.push("  (no confirmed spend — miles not estimated)");
  }
  out.push("");
  out.push("  CASHBACK — for comparison (miles equivalent at 2.0 c/mi):");
  for (const e of s.cashCards) {
    const t = e.totals;
    out.push(`  ${pad(e.name, 30)} ${s$(t.cash).padStart(10)}   = ${n0(t.cash / MILE_HIGH)} mi @2c   ${s$(t.cash / Math.max(1, t.months))}/mo`);
  }

  out.push("");
  out.push("  WHERE THE SPEND IS — best card per merchant category (MCC), top 10 by spend:");
  if (s.mccRows.length === 0) out.push("  (no confirmed spend to group)");
  for (const r of s.mccRows.slice(0, 10)) {
    const name = bundle.mcc_names[r.mcc] || "";
    const top = r.offers[0];
    const second = r.offers[1] ? ` | next: ${r.offers[1].name} ${r.offers[1].label}` : "";
    out.push(`  ${r.mcc} ${pad(name.slice(0, 34), 34)} ${s$(r.spend).padStart(11)}  best: ${top.name} ${top.label}${second}`);
  }

  out.push("");
  out.push(`UNCONFIRMED — ${s.unconf.length} tx, ${s$(s.unconfSum)} across ${s.unconfRows.length} descriptor(s); not counted toward any card:${s.unconfRows.length ? "" : " (none)"}`);
  for (const v of s.unconfRows.slice(0, 15)) {
    out.push(`  ${pad(v.desc.slice(0, 46), 46)} x${String(v.count).padStart(2)}  ${s$(v.amount).padStart(11)}`);
  }
  if (s.unconfRows.length > 15) out.push(`  … and ${s.unconfRows.length - 15} more descriptor(s)`);
  out.push("");
  out.push(`Rules: cards bundle ${bundle.generated}; descriptor→MCC ledger checked ${bundle.ledger.checked} (${bundle.ledger.source}).`);
  const last = (bundle.changes || [])[0];
  if (last) out.push(`Last rule change ${last.date} (${last.card}): ${last.summary}`);
  out.push("Estimates: no issuer rounding, no # contactless/online channel check, no per-card spend caps beyond the T&C cap shown in the card rules.");
  return out.join("\n");
}
