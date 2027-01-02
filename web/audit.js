// Ledger classification + card value model (ES module port of audit.py's rules,
// generalised over the normalised card bundle). Pure functions; no DOM, no I/O.

export const FEE_DESCRIPTORS = [
  "CCY CONVERSION FEE",
  "ANNUAL FEE",
  "LATE PAYMENT",
  "FINANCE CHARGE",
  "INTEREST CHARGE",
  "CASH ADVANCE",
  "BALANCE TRANSFER",
];

// Value of one KrisFlyer mile in S$: the 1.5-2.0 cent band used in the studies.
export const MILE_LOW = 0.015;
export const MILE_HIGH = 0.02;

export function normDesc(desc) {
  return String(desc).replace(/\s+/g, " ").trim().toUpperCase();
}

export function findEntry(desc, entries) {
  let best = null, bestLen = 0;
  for (const e of entries) {
    const m = String(e.match).toUpperCase();
    const hit = e.exact ? desc === m : desc.includes(m);
    if (hit && m.length > bestLen) {
      best = e;
      bestLen = m.length;
    }
  }
  return best;
}

export function hitsMerchant(desc, names) {
  for (const name of names || []) {
    const escaped = name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    if (new RegExp(`(?<![A-Z0-9])${escaped}(?![A-Z0-9])`).test(desc)) return name;
  }
  return null;
}

function isFee(d) {
  return FEE_DESCRIPTORS.some((f) => d.includes(f));
}

// Card-independent: does the descriptor match the confirmed MCC ledger?
export function resolve(desc, ledger) {
  const d = normDesc(desc);
  if (isFee(d)) return { kind: "fee" };
  const entry = findEntry(d, ledger.entries || []);
  if (!entry) return { kind: "unconfirmed" };
  const mcc = String(entry.mcc).padStart(4, "0");
  return {
    kind: "mcc",
    mcc,
    merchant: entry.merchant ?? null,
    confidence: entry.confidence ?? null,
    match: entry.match,
  };
}

const INDEX = new WeakMap();

export function cardIndex(card) {
  let ix = INDEX.get(card);
  if (ix) return ix;
  const excluded = new Set(card.excluded_mccs || []);
  const byMcc = new Map();
  const merchantEntries = [];
  for (const e of card.bonus || []) {
    for (const c of e.mccs || []) if (!byMcc.has(c)) byMcc.set(c, e);
    if ((e.merchants || []).length) merchantEntries.push(e);
  }
  ix = { excluded, byMcc, merchantEntries };
  INDEX.set(card, ix);
  return ix;
}

function bonusByMerchant(d, card, onIso) {
  for (const e of cardIndex(card).merchantEntries) {
    if (e.valid_until && onIso && onIso > e.valid_until) continue;
    if (e.merchants.some((m) => d.includes(m.replace(/\*+$/, "")))) return e;
  }
  return null;
}

// audit.py classify(): fee -> excluded merchant -> ledger -> excluded MCC ->
// bonus merchant -> bonus MCC -> base. Mirrors the Python order exactly.
export function classify(desc, card, ledger, onIso) {
  const d = normDesc(desc);
  if (isFee(d)) return { kind: "excluded", reason: "fee/charge" };
  const exm = hitsMerchant(d, card.excluded_merchants);
  if (exm) return { kind: "excluded", reason: `excluded merchant ${exm}` };
  const r = resolve(d, ledger);
  if (r.kind !== "mcc") return { kind: "unconfirmed", reason: "no confirmed MCC for descriptor" };
  const base = { mcc: r.mcc, merchant: r.merchant, confidence: r.confidence, match: r.match };
  const ix = cardIndex(card);
  if (ix.excluded.has(r.mcc)) return { ...base, kind: "excluded", reason: `MCC ${r.mcc} excluded` };
  const be = bonusByMerchant(d, card, onIso);
  if (be) return { ...base, kind: "bonus", category: be.category, rate: be.rate, extra_points: be.extra_points };
  const bm = ix.byMcc.get(r.mcc);
  if (bm) return { ...base, kind: "bonus", category: bm.category, rate: bm.rate, extra_points: bm.extra_points };
  return { ...base, kind: "base", rate: card.kind === "cashback" ? card.base_rate : card.base_points };
}

// Build the spend profile from sanitised statement texts.
// Returns { rows: [{date, amount, desc, mcc, merchant, confidence, bank, card, source, fee}],
//           banks, notParsed: [statement names] }.
export function buildProfile(statements, ledger, parseStatement) {
  const rows = [];
  const banks = new Set();
  const notParsed = [];
  for (const st of statements) {
    const parsed = parseStatement(st.text);
    if (!parsed.bank) {
      notParsed.push(st.name);
      continue;
    }
    banks.add(parsed.bank);
    for (const t of parsed.txns) {
      const r = resolve(t.desc, ledger);
      rows.push({
        date: t.date,
        amount: t.amount,
        desc: t.desc,
        mcc: r.kind === "mcc" ? r.mcc : null,
        merchant: r.kind === "mcc" ? r.merchant : null,
        confidence: r.kind === "mcc" ? r.confidence : null,
        fee: r.kind === "fee",
        bank: parsed.bank,
        card: t.card,
        source: st.name,
      });
    }
  }
  rows.sort((a, b) => (a.date < b.date ? -1 : a.date > b.date ? 1 : 0));
  return { rows, banks: [...banks], notParsed };
}

function emptyMonth() {
  return { spend: 0, cat: new Map(), base: 0, excluded: 0, unconfirmed: 0 };
}

// Relationship-status rate for cards that carry status_rates (SC Beyond):
// the chosen tier's local rate, or null when the card has no status tiers.
function statusLocal(card, statusId) {
  const tiers = card.status_rates || [];
  if (!tiers.length) return null;
  return (tiers.find((t) => t.id === statusId) || tiers[0]).local;
}

// Model one card over the spend profile: every confirmed, non-excluded row is
// routed to this card. Returns per-month and total rewards in the card's unit
// (miles for points cards, S$ for cashback cards) plus the S$ band at 1.5-2 c/mi.
// opts.status selects a relationship-status tier where the card has status_rates.
export function evaluateCard(card, rows, opts = {}) {
  const ix = cardIndex(card);
  const basePoints = statusLocal(card, opts.status) ?? card.base_points;
  const months = new Map();
  const totals = { spend: 0, eligible: 0, excluded: 0, unconfirmed: 0, cash: 0, points: 0, miles: 0, altMiles: 0 };
  const byCategory = { base: 0 };
  for (const row of rows) {
    const mk = row.date.slice(0, 7);
    let m = months.get(mk);
    if (!m) { m = emptyMonth(); months.set(mk, m); }
    const d = normDesc(row.desc);
    if (row.fee || isFee(d)) { m.excluded += row.amount; totals.excluded += row.amount; continue; }
    if (hitsMerchant(d, card.excluded_merchants)) { m.excluded += row.amount; totals.excluded += row.amount; continue; }
    if (row.mcc === null) { m.unconfirmed += row.amount; totals.unconfirmed += row.amount; continue; }
    if (ix.excluded.has(row.mcc)) { m.excluded += row.amount; totals.excluded += row.amount; continue; }
    let entry = bonusByMerchant(d, card, row.date);
    if (!entry) entry = ix.byMcc.get(row.mcc) || null;
    if (entry) {
      m.cat.set(entry, (m.cat.get(entry) || 0) + row.amount);
      byCategory[entry.category] = (byCategory[entry.category] || 0) + row.amount;
    } else {
      m.base += row.amount;
      byCategory.base += row.amount;
    }
    m.spend += row.amount;
    totals.spend += row.amount;
    totals.eligible += row.amount;
  }

  const monthOut = [];
  for (const mk of [...months.keys()].sort()) {
    const m = months.get(mk);
    let cash = 0, points = 0;
    const catSpend = [...m.cat.values()].reduce((a, b) => a + b, 0);
    if (card.tiers) {
      const retail = catSpend + m.base;
      const tier = card.tiers.find((t) => retail >= t.min_retail) || card.tiers[card.tiers.length - 1];
      cash = catSpend * tier.eligible_rate + m.base * tier.other_rate;
    } else if (card.kind === "cashback") {
      const eligible = catSpend + m.base;
      const met = !card.min_spend || eligible >= card.min_spend;
      if (met) {
        let capped = 0, uncapped = 0;
        for (const [e, s] of m.cat) {
          if (e.outside_cap) uncapped += s * e.rate;
          else capped += s * e.rate;
        }
        if (card.bonus_cap != null) capped = Math.min(capped, card.bonus_cap);
        cash = capped + uncapped + m.base * card.base_rate;
      } else {
        cash = eligible * card.base_rate;
      }
    } else {
      let bonusSpend = catSpend;
      if (card.rounding === "month_floor") bonusSpend = Math.floor(bonusSpend);
      let extra = 0;
      for (const [e, s] of m.cat) extra += (e.extra_points || 0) * s;
      if (card.bonus_cap != null) extra = Math.min(extra, card.bonus_cap);
      points = basePoints * (bonusSpend + m.base) + extra;
    }
    const miles = card.kind === "points" ? points / card.points_per_mile : 0;
    const altMiles = card.kind === "points" && card.alt ? points / card.alt.points_per_mile : 0;
    const s$Low = card.kind === "points" ? miles * MILE_LOW : cash;
    const s$High = card.kind === "points" ? miles * MILE_HIGH : cash;
    monthOut.push({
      month: mk, spend: m.spend, eligible: catSpend + m.base, excluded: m.excluded,
      unconfirmed: m.unconfirmed, cash, points, miles, altMiles, s$Low, s$High,
    });
    totals.cash += cash;
    totals.points += points;
    totals.miles += miles;
    totals.altMiles += altMiles;
  }
  totals.s$Low = card.kind === "points" ? totals.miles * MILE_LOW : totals.cash;
  totals.s$High = card.kind === "points" ? totals.miles * MILE_HIGH : totals.cash;
  totals.months = monthOut.length;
  return { id: card.id, name: card.name, kind: card.kind, unit: card.unit, months: monthOut, totals, byCategory };
}

// Best card per MCC over the whole profile, ranked by S$ value per S$1 spent
// (miles at the 1.5 c/mi low end so cashback is not flattered by the band).
export function bestByMcc(profile, cards, opts = {}) {
  const spend = new Map();
  for (const row of profile.rows) {
    if (row.mcc === null || row.fee) continue;
    spend.set(row.mcc, (spend.get(row.mcc) || 0) + row.amount);
  }
  const out = [];
  for (const [mcc, total] of spend) {
    const offers = [];
    for (const card of cards) {
      const ix = cardIndex(card);
      if (ix.excluded.has(mcc)) continue;
      const entry = ix.byMcc.get(mcc) || null;
      let label, value;
      if (card.tiers) {
        const t = card.tiers[0];
        const rate = entry ? t.eligible_rate : t.other_rate;
        label = `${(rate * 100).toFixed(rate * 100 % 1 ? 1 : 0)}% cashback`;
        value = rate;
      } else if (card.kind === "cashback") {
        const rate = entry ? entry.rate : card.base_rate;
        if (!rate) continue;
        label = `${(rate * 100).toFixed(rate * 100 % 1 ? 2 : 0).replace(/\.?0+$/, "")}% cashback`;
        value = rate;
      } else {
        const pts = (statusLocal(card, opts.status) ?? card.base_points) + (entry ? entry.extra_points : 0);
        if (!pts) continue;
        const mpd = pts / card.points_per_mile;
        label = `${mpd.toFixed(2)} mi/S$`;
        if (card.alt) label += ` (${(pts / card.alt.points_per_mile).toFixed(2)} ${card.alt.label})`;
        value = mpd * MILE_LOW;
      }
      offers.push({
        cardId: card.id, name: card.name, kind: card.kind, label, valuePerDollar: value,
        cond: entry?.condition || card.condition || null,
        minSpend: card.min_spend ?? card.tiers?.[0]?.min_retail ?? null,
      });
    }
    offers.sort((a, b) => b.valuePerDollar - a.valuePerDollar);
    out.push({ mcc, spend: total, offers });
  }
  out.sort((a, b) => b.spend - a.spend);
  return out;
}
