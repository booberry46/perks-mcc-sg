// End-user page: drop statements, see the best card, confirm unconfirmed MCCs.
// Everything runs in this tab; contributions are kept in this browser only.
import { extractText } from "./extract.js";
import {
  sanitise,
  mask,
  maskUnclassified,
  unclassifiedExcerpts,
  reportLines,
  MIN_OFFSET_DAYS,
  MAX_OFFSET_DAYS,
} from "./sanitise.js";
import { buildProfile, bestByMcc, MILE_LOW, MILE_HIGH } from "./audit.js";
import { parseStatement } from "./statements.js";
import { summarise, fmtS$, fmtInt, lookupOffers, shortCard } from "./report.js";
import { parseCheckMcc, findCheckMcc, mccName, searchCheckMcc, searchLedger } from "./checkmcc.js";

const $ = (id) => document.getElementById(id);
const OFFSET_KEY = "perks.date_offset_days";
const CONTRIB_KEY = "perks.contributions.v1";
const STATUS_KEY = "perks.status.v1";
let statusChoice = loadStatus();
let lastReport = null;
let pendingFiles = [];
let sessionOffset = null;
const sessionMapping = {};
let bundlePromise = null;
let submitRepo = null;
let failDebug = null;
let contribs = loadContribs();

function loadStatus() {
  try { return localStorage.getItem(STATUS_KEY) || "standard"; } catch { return "standard"; }
}
function saveStatus() {
  try { localStorage.setItem(STATUS_KEY, statusChoice); } catch { /* memory only */ }
}

function loadContribs() {
  try { return JSON.parse(localStorage.getItem(CONTRIB_KEY)) || []; } catch { return []; }
}
function saveContribs() {
  try { localStorage.setItem(CONTRIB_KEY, JSON.stringify(contribs)); } catch { /* memory only */ }
}

function loadBundle() {
  if (!bundlePromise) {
    bundlePromise = fetch("./data/bundle.json", { cache: "no-cache" }).then((r) => {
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
  do { crypto.getRandomValues(buf); v = buf[0]; } while (v >= limit);
  return v % n;
}

function offsetForSession() {
  if (sessionOffset !== null) return sessionOffset;
  const param = new URLSearchParams(location.search).get("offset");
  if (param !== null && /^-?\d+$/.test(param) && Number(param) !== 0) {
    sessionOffset = Number(param);
    return sessionOffset;
  }
  try {
    const stored = sessionStorage.getItem(OFFSET_KEY);
    if (stored) { sessionOffset = Number(stored); return sessionOffset; }
  } catch { /* storage blocked */ }
  const days = MIN_OFFSET_DAYS + randBelow(MAX_OFFSET_DAYS - MIN_OFFSET_DAYS + 1);
  sessionOffset = randBelow(2) ? -days : days;
  try { sessionStorage.setItem(OFFSET_KEY, String(sessionOffset)); } catch { /* ignore */ }
  return sessionOffset;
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

// Minimal DOM builder: text is always set as text nodes, never HTML.
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v !== null && v !== undefined && v !== false) el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid.nodeType ? kid : String(kid));
  }
  return el;
}

function table(el, headers, rows) {
  el.replaceChildren(
    h("thead", null, h("tr", null, headers.map(([label, cls]) => h("th", { class: cls || null }, label)))),
    h("tbody", null, rows),
  );
}

function addContribution(rec) {
  contribs.push({
    ...rec,
    contributor: $("handle").value.trim() || null,
    recorded_at: new Date().toISOString(),
  });
  saveContribs();
  renderContribs();
}

function renderContribs() {
  const box = $("contriblist");
  const n = contribs.length;
  const t = tierFor(n);
  $("you-tier").textContent = n ? `${t.name} · ${n} recorded` : `${TIERS[0].name} · 0 recorded`;
  $("you-tier").dataset.at = String(t.at);
  if (!n) {
    box.replaceChildren(h("p", { class: "empty" }, "No contributions recorded yet."));
  } else {
    box.replaceChildren(
      h("div", { class: "tablewrap" },
        h("table", null,
          h("thead", null, h("tr", null, ["Action", "Descriptor", "MCC", "Evidence", "Status"].map((t) => h("th", null, t)))),
          h("tbody", null, contribs.map((c) => h("tr", null,
            h("td", null, c.action),
            h("td", { class: "mono" }, c.descriptor),
            h("td", null, `${c.current_mcc ? c.current_mcc + " → " : ""}${c.proposed_mcc}`),
            h("td", null, c.evidence),
            h("td", null, c.submitted_at ? h("span", { class: "pill" }, "sent ✓") : h("span", { class: "muted" }, "pending")),
          ))),
        ),
      ),
    );
  }
  $("download").disabled = contribs.length === 0;
  const send = $("send");
  send.disabled = contribs.length === 0 || !submitRepo;
  send.textContent = contribs.length ? `Send ${contribs.length} to GitHub` : "Send to GitHub";
  send.title = submitRepo
    ? `Opens a prefilled issue on ${submitRepo}`
    : "Opens when the public repo is live (set the git origin remote, then rebuild the bundle)";
  return n;
}

function mccForm(kind, descriptor, currentMcc, bundle, merchants, onDone) {
  const mcc = h("input", { class: "mcc", type: "text", inputmode: "numeric", maxlength: "4", placeholder: "MCC", "aria-label": "MCC code (4 digits)" });
  const ev = h("input", { type: "text", value: kind === "confirm" ? "banking app" : "",
    placeholder: kind === "confirm" ? "How you know — e.g. banking app" : "Why is this wrong?", "aria-label": "Evidence" });
  const btn = h("button", { class: "small", type: "button" }, kind === "confirm" ? "Record" : "Record correction");
  btn.addEventListener("click", () => {
    const code = mcc.value.trim();
    const evidence = ev.value.trim();
    mcc.classList.toggle("bad", !/^\d{4}$/.test(code));
    ev.classList.toggle("bad", evidence.length < 3);
    if (!/^\d{4}$/.test(code) || evidence.length < 3) return;
    const rec = { action: kind, descriptor, current_mcc: currentMcc, proposed_mcc: code, evidence };
    addContribution(rec);
    onDone(rec);
  });
  const nameLine = h("div", { class: "mcc-hint muted", hidden: true });
  const showName = () => {
    const nm = mccName(mcc.value.trim(), bundle);
    nameLine.textContent = nm ? `${nm.name} · ${nm.source}` : "";
    nameLine.hidden = !nm;
  };
  mcc.addEventListener("input", showName);
  const parts = [h("div", { class: "formrow" }, mcc, ev, btn), nameLine];
  if (kind === "confirm") {
    const hit = findCheckMcc(descriptor, merchants);
    if (hit) {
      const nm = mccName(hit.mcc, bundle);
      const where = hit.type === "online" ? "online" : "in-store";
      const use = h("button", { class: "ghost small", type: "button" }, "Use");
      use.addEventListener("click", () => { mcc.value = hit.mcc; ev.value = "check-mcc.sg"; showName(); });
      parts.push(h("div", { class: "mcc-hint muted" },
        h("span", null, `check-mcc.sg: ${hit.mcc} ${nm ? nm.name : ""} · ${where} (${hit.store}) `), use));
    } else {
      parts.push(h("div", { class: "mcc-hint muted" }, "Not on check-mcc.sg — ",
        h("a", { href: "https://www.check-mcc.sg/", target: "_blank", rel: "noopener" }, "look it up there"), " or check your banking app."));
    }
  }
  return h("div", null, parts);
}

function renderResults(bundle, s, rerender) {
  if (bundle.contributor_tiers) TIERS = bundle.contributor_tiers;
  // Summary tiles
  const tiles = [];
  const best = s.best;
  if (best && best.totals.miles > 0) {
    tiles.push(h("div", { class: "tile best" },
      h("div", { class: "k" }, "Best card on confirmed spend"),
      h("div", { class: "v" }, best.name),
      h("div", { class: "d" }, `${fmtInt(best.totals.miles)} mi ≈ ${fmtS$(best.totals.s$Low)}–${fmtS$(best.totals.s$High)}` +
        (best.totals.eligible < s.spend - 0.005
          ? ` · on ${fmtS$(best.totals.eligible)} eligible of ${fmtS$(s.spend)} confirmed`
          : ` · on ${fmtS$(s.spend)} confirmed`) +
        (s.unconfSum > 0 ? `; ${fmtS$(s.unconfSum)} unconfirmed not counted` : "")),
    ));
  } else {
    tiles.push(h("div", { class: "tile" },
      h("div", { class: "k" }, "Best card"),
      h("div", { class: "v" }, "—"),
      h("div", { class: "d" }, "no confirmed spend yet"),
    ));
  }
  tiles.push(h("div", { class: "tile" },
    h("div", { class: "k" }, "Confirmed spend"),
    h("div", { class: "v" }, fmtS$(s.spend)),
    h("div", { class: "d" }, `${s.months.length} month(s)${s.months.length ? `, ${s.months[0]} to ${s.months[s.months.length - 1]}` : ""}`),
  ));
  tiles.push(h("div", { class: "tile" },
    h("div", { class: "k" }, "Unconfirmed"),
    h("div", { class: "v" }, fmtS$(s.unconfSum)),
    h("div", { class: "d" }, `${s.unconf.length} tx across ${s.unconfRows.length} descriptor(s)`),
  ));
  for (const c of s.credits) {
    const amt = c.unit === "miles" ? `${fmtInt(c.amount)} mi` : fmtS$(c.amount);
    tiles.push(h("div", { class: "tile" },
      h("div", { class: "k" }, "Printed on statement"),
      h("div", { class: "v" }, amt),
      h("div", { class: "d" }, c.label + (c.available !== null ? ` · ${c.unit === "miles" ? fmtInt(c.available) + " mi" : fmtS$(c.available)} available` : "") +
        ` · whole statement spend` + (s.unconfSum > 0 ? `, incl. ${fmtS$(s.unconfSum)} unconfirmed` : "")),
    ));
  }
  $("tiles").replaceChildren(...tiles);

  // Same-basis note: the card on the statement, modelled on the confirmed spend
  // the best-card tile uses, next to the printed miles that also cover unconfirmed spend.
  const held = (s.held || []).filter((x) => x.miles > 0);
  const basis = $("basis-note");
  if (held.length && (s.unconfSum > 0 || s.credits.some((c) => c.unit === "miles"))) {
    const lead = held.map((x) => `${x.name} (the card on this statement) models ${fmtInt(x.miles)} mi on the same confirmed spend (${fmtS$(x.eligible)} eligible of ${fmtS$(s.spend)})`).join("; ");
    const tail = s.unconfSum > 0
      ? `The printed miles cover the whole statement, including ${fmtS$(s.unconfSum)} unconfirmed spend the model did not score, so they are not like-for-like.`
      : "The printed miles cover the same statement spend.";
    basis.textContent = `${lead}. ${tail}`;
    basis.hidden = false;
  } else {
    basis.hidden = true;
    basis.textContent = "";
  }

  // Best miles
  $("miles-sub").textContent = `One card for all confirmed spend. Miles valued at ${fmtS$(MILE_LOW)}–${fmtS$(MILE_HIGH)} each.` +
    (s.notParsed.length ? ` Not read (format not supported yet): ${s.notParsed.join(", ")}.` : "");
  // Relationship-status question: only for cards whose earn rate depends on it
  // (SC Beyond status_rates), and only when a statement shows a card from that
  // issuer. Changes the local rate only; default is Standard.
  const statusCard = bundle.cards.find((c) => c.status_rates && c.status_rates.length > 1);
  const holdsIssuer = statusCard && (s.held || []).some((x) => {
    const c = bundle.cards.find((k) => k.id === x.cardId);
    return c && c.issuer === statusCard.issuer;
  });
  if (holdsIssuer && rerender) {
    const sel = h("select", { "aria-label": `${statusCard.issuer} relationship status` },
      ...statusCard.status_rates.map((t) => {
        const o = h("option", { value: t.id }, t.label);
        if (t.id === statusChoice) o.selected = true;
        return o;
      }));
    sel.addEventListener("change", () => { statusChoice = sel.value; saveStatus(); rerender(); });
    $("status-row").replaceChildren(h("label", { class: "status-q" },
      `Hold the ${statusCard.name.replace(/ Credit Card$/, "")}? Your ${statusCard.issuer} relationship status: `,
      sel,
      h("span", { class: "muted" }, "Changes its local earn rate.")));
  } else {
    $("status-row").replaceChildren();
  }

  const heldIds = new Set((s.held || []).map((x) => x.cardId));
  const milesRows = s.best && s.best.totals.miles > 0
    ? s.pointsCards.map((e, i) => {
      const t = e.totals;
      const card = bundle.cards.find((c) => c.id === e.id);
      const notes = [];
      if (card.unit !== "miles") notes.push("KrisFlyer");
      if (card.alt) notes.push(`${fmtInt(t.altMiles)} ${card.alt.label}`);
      return h("tr", i === 0 ? { class: "best-row" } : null,
        h("td", null, e.name, heldIds.has(e.id) ? h("span", { class: "pill" }, " your card") : null),
        h("td", { class: "num" }, `${fmtInt(t.miles)} mi`),
        h("td", { class: "num" }, `${fmtS$(t.s$Low)}–${fmtS$(t.s$High)}`),
        h("td", { class: "num" }, `${fmtInt(t.miles / Math.max(1, t.months))}/mo`),
        h("td", { class: "muted" }, notes.join(" · ")),
      );
    })
    : [h("tr", null, h("td", { colspan: "5", class: "empty" }, "No confirmed spend — miles not estimated."))];
  table($("miles"), [["Card"], ["Miles", "num"], ["Worth", "num"], ["Per month", "num"], ["Notes"]], milesRows);

  // Cashback
  const cashRows = s.cashCards.map((e) => {
    const t = e.totals;
    return h("tr", null,
      h("td", null, e.name),
      h("td", { class: "num" }, fmtS$(t.cash)),
      h("td", { class: "num" }, `${fmtInt(t.cash / MILE_HIGH)} mi`),
      h("td", { class: "num" }, `${fmtS$(t.cash / Math.max(1, t.months))}/mo`),
    );
  });
  table($("cash"), [["Card"], ["Cashback", "num"], ["Miles equivalent", "num"], ["Per month", "num"]], cashRows);

  // Categories — every row stays on one line: short card names, label without
  // the bracketed alternative (full text in the title tooltip), category clipped.
  const shortName = (n) => n.replace(/ (Credit Card|Card|World Mastercard)$/, "");
  const shortLabel = (l) => l.split(" (")[0];
  const offer = (o) => `${shortName(o.name)} ${shortLabel(o.label)}`;
  const catRows = [];
  for (const r of s.mccRows.slice(0, 15)) {
    const name = (mccName(r.mcc, bundle) || {}).name || "";
    const top = r.offers[0];
    const second = r.offers[1];
    const tr = h("tr", null,
      h("td", { class: "mono nw" }, r.mcc),
      h("td", { class: "wrap" }, name || "—"),
      h("td", { class: "num" }, fmtS$(r.spend)),
      h("td", { class: "nw" }, h("span", { class: "pill", title: `${top.name} ${top.label}` }, offer(top))),
      h("td", { class: "muted nw", title: second ? `${second.name} ${second.label}` : null }, second ? offer(second) : "—"),
      h("td", { class: "nw" }),
    );
    const btn = h("button", { class: "ghost small", type: "button" }, "Wrong MCC?");
    btn.addEventListener("click", () => {
      if (tr.nextElementSibling && tr.nextElementSibling.classList.contains("corr")) {
        tr.nextElementSibling.remove();
        return;
      }
      const corr = h("tr", { class: "corr" },
        h("td", { colspan: "6" }, mccForm("correct", `${r.mcc} ${name}`.trim(), r.mcc, bundle, null, () => {
          corr.replaceChildren(h("td", { colspan: "6", class: "muted" }, `Recorded correction for ${r.mcc} → see Your contributions.`));
        })),
      );
      tr.after(corr);
    });
    tr.lastChild.append(btn);
    catRows.push(tr);
  }
  table($("cats"), [["MCC"], ["Category"], ["Spend", "num"], ["Best card"], ["Next best"], ["Is this wrong?"]],
    catRows.length ? catRows : [h("tr", null, h("td", { colspan: "6", class: "empty" }, "No confirmed spend to group."))]);

  // Unconfirmed
  $("unconf-sub").textContent = s.unconf.length
    ? `${s.unconf.length} tx, ${fmtS$(s.unconfSum)} across ${s.unconfRows.length} descriptor(s) still undefined — not counted toward any card. Got the banking app open? Confirm below lah, steady — one entry and the whole ledger knows this merchant already.`
    : "Nothing unconfirmed — every transaction has a known category. Shiok, 200 OK.";
  const cmMerchants = parseCheckMcc(bundle.check_mcc);
  const unconfRows = s.unconfRows.map((v) => {
    const cell = h("td", null, mccForm("confirm", v.desc, null, bundle, cmMerchants, () => {
      cell.replaceChildren(h("span", { class: "pill" }, "Recorded ✓"));
    }));
    return h("tr", null,
      h("td", { class: "mono" }, v.desc),
      h("td", { class: "num" }, `x${v.count}`),
      h("td", { class: "num" }, fmtS$(v.amount)),
      cell,
    );
  });
  table($("unconf"), [["Descriptor"], ["Txns", "num"], ["Total", "num"], ["What MCC is it?"]],
    unconfRows.length ? unconfRows : [h("tr", null, h("td", { colspan: "4", class: "empty" }, "None."))]);

  // Contributors — leaderboard: medals for the top 3, rank tier and progress bar.
  const cs = bundle.contributors || [];
  if (!cs.length) {
    $("contributors").replaceChildren(
      h("div", { class: "lb-empty" },
        h("div", { class: "lb-empty-icon" }, "🏆"),
        h("div", null,
          h("strong", null, "The leaderboard is wide open."),
          h("div", { class: "muted" }, "Be the first to confirm an MCC and claim a tier badge below."),
        ),
      ),
      h("div", { class: "lb-row ghost" },
        h("span", { class: "medal" }, "🥇"), h("span", { class: "avatar" }, "?"),
        h("span", { class: "lb-name muted" }, "First contributor"), h("span", { class: "tier", "data-at": TIERS[1].at }, TIERS[1].name), h("span", { class: "num muted" }, "1")),
      h("div", { class: "lb-row ghost" },
        h("span", { class: "medal" }, "🥈"), h("span", { class: "avatar" }, "?"),
        h("span", { class: "lb-name muted" }, "Second contributor"), h("span", { class: "tier", "data-at": TIERS[1].at }, TIERS[1].name), h("span", { class: "num muted" }, "1")),
      h("div", { class: "lb-row ghost" },
        h("span", { class: "medal" }, "🥉"), h("span", { class: "avatar" }, "?"),
        h("span", { class: "lb-name muted" }, "Third contributor"), h("span", { class: "tier", "data-at": TIERS[1].at }, TIERS[1].name), h("span", { class: "num muted" }, "1")),
    );
  } else {
    const max = Math.max(1, cs[0].entries);
    $("contributors").replaceChildren(h("div", { class: "lb" }, cs.map((c, i) => {
      const t = tierFor(c.entries);
      const pct = t.next ? Math.round(((c.entries - t.at) / (t.next - t.at)) * 100) : 100;
      return h("div", { class: `lb-row${i < 3 ? " top" : ""}` },
        h("span", { class: "medal" }, MEDALS[i] || String(i + 1)),
        h("span", { class: "avatar", style: `--h:${(c.name.length * 47 + c.name.charCodeAt(0) * 13) % 360}` }, c.name.slice(0, 2).toUpperCase()),
        h("span", { class: "lb-main" },
          h("span", { class: "lb-name" }, c.name, h("span", { class: "tier", "data-at": t.at }, t.name)),
          h("span", { class: "bar" }, h("span", { class: "fill", style: `width:${pct}%` })),
        ),
        h("span", { class: "lb-count num" }, `${fmtInt(c.entries)} ${c.entries === 1 ? "entry" : "entries"}`),
      );
    })));
  }
}

const MEDALS = ["🥇", "🥈", "🥉"];
let TIERS = [
  { at: 0, name: "Armchair Explorer" },
  { at: 1, name: "Mile Curious" },
  { at: 5, name: "Mile Muncher" },
  { at: 15, name: "Lounge Lizard" },
  { at: 50, name: "Mile-a-naire" },
  { at: 150, name: "Frequent Floater" },
  { at: 500, name: "Chief Miles Officer" },
];
function tierFor(n) {
  let cur = TIERS[0];
  let next = null;
  for (const t of TIERS) {
    if (n >= t.at) cur = t;
    else { next = t.at; break; }
  }
  return { name: cur.name, at: cur.at, next };
}

function showReport() {
  const { bundle, statements, profile } = lastReport;
  const s = summarise(bundle, statements, profile, { status: statusChoice });
  renderResults(bundle, s, showReport);
  return s;
}

async function onGo() {
  const files = pendingFiles.slice();
  if (!files.length) return;
  const identities = {};
  $("go").disabled = true;
  $("results").hidden = true;
  $("failbody").hidden = true;
  show(`Reading ${files.length} file(s) in this tab…`, "");
  $("result").hidden = false;
  try {
    const offset = offsetForSession();
    const mapping = sessionMapping;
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
      const lines = reportLines(stem, 0, "entries", [], report, unclassified, excerpts);
      done.push({ name: file.name, text: cleaned, report: lines, unclassified, blank: extracted.blank, pages: extracted.pages, empty: false });
    }
    const bad = done.find((f) => f.unclassified.length);
    if (bad) {
      show(`Stopped: ${bad.name} contains ${bad.unclassified.length} value(s) we could not hide. No report was built.`, "bad");
      $("failbody").hidden = false;
      $("masked").textContent = maskUnclassified(bad.text, bad.unclassified);
      const stem = sanitise(bad.name.replace(/\.[^.]+$/, ""), mapping, identities, offset)[0];
      failDebug = {
        stem,
        count: bad.unclassified.length,
        suggestions: [...new Set(bad.unclassified)].map((v) => mask(v)),
        excerpts: unclassifiedExcerpts(bad.text, bad.unclassified),
      };
      return;
    }
    failDebug = null;
    const ok = done.filter((f) => !f.empty);
    const empty = done.filter((f) => f.empty);
    const blanks = done.reduce((n, f) => n + (f.blank || 0), 0);
    const notes = [];
    if (blanks) notes.push(`${blanks} page(s) had no text (probably scans) and were skipped`);
    if (empty.length) notes.push(`${empty.length} file(s) unreadable: ${empty.map((f) => f.name).join(", ")}`);
    if (!ok.length) {
      show("No readable statement text found. " + (notes.join("; ") || ""), "bad");
      return;
    }
    const bundle = await loadBundle();
    submitRepo = bundle.repo || null;
    renderContribs();
    const statements = ok.map((f) => ({ name: f.name, text: f.text }));
    const profile = buildProfile(statements, bundle.ledger, parseStatement);
    lastReport = { bundle, statements, profile };
    const s = showReport();
    show(`Read ${ok.length} statement(s): ${s.months.length} month(s), ${fmtS$(s.spend)} confirmed spend.${notes.length ? " " + notes.join("; ") + "." : ""}`, notes.length ? "warn" : "ok");
    $("results").hidden = false;
  } catch (err) {
    show(`Could not read that file: ${err && err.message ? err.message : err}`, "bad");
  } finally {
    $("go").disabled = pendingFiles.length === 0;
  }
}

$("file").addEventListener("change", (e) => setFiles(e.target.files));
$("pick").addEventListener("click", () => $("file").click());
const drop = $("drop");
drop.addEventListener("click", (e) => { if (!e.target.closest("#pick")) $("file").click(); });
drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
drop.addEventListener("dragleave", () => drop.classList.remove("over"));
drop.addEventListener("drop", (e) => {
  e.preventDefault();
  drop.classList.remove("over");
  if (e.dataTransfer.files.length) setFiles(e.dataTransfer.files);
});
$("go").addEventListener("click", onGo);
$("sendbug").addEventListener("click", async () => {
  if (!failDebug) return;
  let repo = submitRepo;
  if (!repo) {
    try { repo = (await loadBundle()).repo || null; } catch { /* no bundle */ }
  }
  if (!repo) {
    $("sendbug-note").textContent = "No GitHub repo configured for this page.";
    return;
  }
  const body = [
    "A statement was not recognised by the sanitiser, so no report was built.",
    "",
    `File: ${failDebug.stem}`,
    `Unclassified values: ${failDebug.count}`,
    "",
    "Unclassified values (masked):",
    "```",
    ...failDebug.suggestions,
    "```",
    "",
    "Masked excerpts (digits partly hidden):",
    "```",
    ...failDebug.excerpts.slice(0, 20).map(([n, t]) => `line ${n}: ${t}`),
    "```",
    "",
    "Only this masked text is prefilled — review it before submitting. Do not add the raw statement.",
  ].join("\n");
  const q = new URLSearchParams({
    title: `Statement not recognised: ${failDebug.stem} (${failDebug.count} unclassified)`,
    body,
    labels: "parser",
  });
  window.open(`https://github.com/${repo}/issues/new?${q}`, "_blank", "noopener");
});

function downloadContribs() {
  const blob = new Blob([JSON.stringify(contribs, null, 2) + "\n"], { type: "application/json" });
  const a = h("a", { href: URL.createObjectURL(blob), download: "contributions.json" });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

const URL_LIMIT = 7000; // GitHub rejects new-issue URLs near 8 KB ("Whoa there! Your request URL is too long.")

$("send").addEventListener("click", () => {
  if (!contribs.length || !submitRepo) return;
  const title = `MCC contributions (${contribs.length})`;
  const esc = (s) => String(s ?? "").replace(/\|/g, "\\|").replace(/\n/g, " ");
  const rows = contribs.map((c) =>
    `| ${c.action} | \`${esc(c.descriptor)}\` | ${c.current_mcc || "—"} | ${c.proposed_mcc} | ${esc(c.evidence)} | ${esc(c.contributor || "—")} |`);
  const body = [
    "MCC contribution submission",
    "",
    "| Action | Descriptor | Current MCC | Proposed MCC | Evidence | Contributor |",
    "| --- | --- | --- | --- | --- | --- |",
    ...rows,
    "",
    "```json",
    JSON.stringify(contribs, null, 2),
    "```",
  ].join("\n");
  const base = `https://github.com/${submitRepo}/issues/new?`;
  const prefilled = base + new URLSearchParams({ title, body, labels: "mcc-contribution" });
  let url = prefilled;
  if (prefilled.length > URL_LIMIT) {
    // Too large to prefill: hand over the file to attach instead.
    downloadContribs();
    const short = [
      `MCC contribution submission — ${contribs.length} entries.`,
      "",
      "The page downloaded `contributions.json` to your Downloads folder.",
      "Drag that file into this box to attach it, then click Create issue.",
    ].join("\n");
    url = base + new URLSearchParams({ title, body: short, labels: "mcc-contribution" });
  }
  window.open(url, "_blank", "noopener");
  const now = new Date().toISOString();
  for (const c of contribs) c.submitted_at = now;
  saveContribs();
  renderContribs();
});
$("download").addEventListener("click", downloadContribs);

// Card chips: every card keeps one colour (pastel background, dark text —
// readable in light and dark mode). A new card without a slot hashes into the palette.
const CHIP_PALETTE = [
  ["#fde8e6", "#9b1c17"], ["#e3edff", "#1743a0"], ["#fff1c2", "#6b4a00"], ["#dff3ec", "#0b6b57"],
  ["#efe6ff", "#5b2ba6"], ["#ffe3ef", "#9b1b5c"], ["#e6f6d9", "#2f6a12"], ["#e2f1fb", "#0b5d7d"],
  ["#f1e7dc", "#6b4520"], ["#eceff3", "#38414d"],
];
const CHIP_COLORS = {
  "ocbc-365": 0, "uob-ladys": 1, "maybank-xl-rewards": 2, "sc-journey": 3, "uob-ladys-solitaire": 4,
  "hsbc-revolution": 5, "cimb-world-mastercard": 6, "amex-kf": 7, "amex-kf-ascend": 8, "sc-visa-infinite": 9,
};
const chipColor = (id) => CHIP_PALETTE[id in CHIP_COLORS ? CHIP_COLORS[id]
  : [...id].reduce((x, c) => (x * 31 + c.charCodeAt(0)) >>> 0, 7) % CHIP_PALETTE.length];
const chipName = (n) => shortCard(n)
  .replace("Standard Chartered", "SC")
  .replace("American Express Singapore Airlines", "Amex")
  .replace("KrisFlyer", "KF");
const chipRate = (l) => {
  const s = l.split(" (")[0];
  return /mi\/S\$$/.test(s) ? `${parseFloat(s)} mi/S$` : s.replace(" cashback", "");
};
function chip(o) {
  const [bg, fg] = chipColor(o.cardId || o.name);
  return h("span", { class: `chip${o.kind === "points" ? "" : " chip-cash"}`, style: `--chip-bg:${bg};--chip-fg:${fg}` },
    h("span", null, chipName(o.name)),
    h("span", { class: "chip-rate" }, chipRate(o.label) + (o.cond ? "*" : "") + (o.minSpend ? "†" : "")));
}

// Shopping lookup: merchant name or 4-digit MCC -> check-mcc.sg + our ledger + card T&C rates.
async function runLookup() {
  const q = $("lookup-q").value.trim();
  const out = $("lookup-out");
  if (!q) { out.hidden = true; out.replaceChildren(); return; }
  let bundle;
  try { bundle = await loadBundle(); } catch {
    out.hidden = false;
    out.replaceChildren(h("p", { class: "muted" }, "Could not load card data."));
    return;
  }
  if ($("lookup-q").value.trim() !== q) return;
  const condSet = new Set(), minMap = new Map();
  const offerNodes = (mcc) => {
    const rows = bestByMcc({ rows: [{ mcc, fee: false, amount: 1 }] }, bundle.cards, { status: statusChoice });
    const { top, cash, conds, mins } = lookupOffers(rows.length ? rows[0].offers : []);
    for (const c of conds) condSet.add(c);
    for (const [n, a] of mins) minMap.set(n, a);
    if (!top.length) return [h("div", { class: "muted", style: "margin-top:4px" }, "no miles card earns a bonus on this code — excluded or base rate only")];
    const out = [h("div", { class: "chips" }, top.map(chip))];
    if (cash) out.push(h("div", { class: "chips" }, h("span", { class: "tag" }, "cashback"), chip(cash),
      h("span", { class: "muted chip-alt" }, `≈ ${(cash.valuePerDollar / MILE_LOW).toFixed(1)} mi/S$`)));
    return out;
  };
  const mccPill = (mcc) => {
    const nm = mccName(mcc, bundle);
    return h("span", { class: "pill" }, `${mcc} ${nm ? nm.name : "unknown code"}`);
  };
  const nodes = [];
  if (/^\d{4}$/.test(q)) {
    const nm = mccName(q, bundle);
    nodes.push(h("div", { class: "lookup-item" },
      h("div", null, mccPill(q), nm ? h("span", { class: "muted" }, ` · ${nm.source}`) : null),
      nm ? offerNodes(q) : h("div", { class: "muted", style: "margin-top:4px" }, "Not in mcc.csv or check-mcc.sg — double-check the digits.")));
  } else {
    // One row per merchant name (our ledger first, then check-mcc.sg); the tag
    // shows where the MCC was seen: physical terminal vs online. Identical
    // name + MCC + channel hits collapse to a ×N count. Provenance (our ledger
    // vs check-mcc.sg) is kept in the row tooltip.
    const CHANNEL = { offline: "physical", in_store_terminal: "physical", online: "online", merchant_website: "online" };
    const rows = new Map();
    const add = (mcc, label, channel, src) => {
      const k = `${mcc}\t${label}\t${channel}\t${src}`;
      const cur = rows.get(k);
      rows.set(k, cur ? { n: cur.n + 1, src: cur.src } : { n: 1, src });
    };
    for (const e of searchLedger(q, bundle.ledger)) {
      add(e.mcc, e.merchant || e.match, CHANNEL[e.path] || "", "our ledger");
    }
    for (const hit of searchCheckMcc(q, parseCheckMcc(bundle.check_mcc))) {
      add(hit.mcc, hit.store, CHANNEL[hit.type] || "", "check-mcc.sg");
    }
    for (const [k, { n, src }] of rows) {
      const [mcc, label, channel] = k.split("\t");
      const meta = [channel, n > 1 ? `×${n}` : ""].filter(Boolean).join(" · ");
      nodes.push(h("div", { class: "lookup-item", title: `Source: ${src}` },
        h("div", null, h("strong", null, label), meta ? h("span", { class: "muted" }, ` · ${meta}`) : null),
        h("div", { class: "lookup-pill" }, mccPill(mcc)),
        offerNodes(mcc)));
    }
    if (!nodes.length) nodes.push(h("p", { class: "muted" }, "No match in our ledger or check-mcc.sg. Check the MCC in your banking app after paying, then confirm it in the unknown list once your statement is uploaded."));
  }
  if (nodes.length && (condSet.size || minMap.size)) {
    const notes = [];
    if (condSet.size) notes.push(`* needs — ${[...condSet].join(" · ")}.`);
    if (minMap.size) notes.push(`† min spend — ${[...minMap].map(([n, a]) => `${n} S$${a.toLocaleString("en-SG")}`).join(", ")}.`);
    notes.push("Rates are headline rates, before monthly caps; cashback compared at 1.5 c/mi.");
    nodes.push(h("div", { class: "muted lookup-notes" }, notes.map((l) => h("div", null, l))));
  }
  out.replaceChildren(...nodes);
  out.hidden = false;
}
let lookupTimer = null;
$("lookup-q").addEventListener("input", () => {
  clearTimeout(lookupTimer);
  lookupTimer = setTimeout(runLookup, 150);
});

const showFlow = (mcc) => {
  $("flow-stmt").hidden = mcc;
  $("flow-mcc").hidden = !mcc;
  for (const [id, on] of [["tab-stmt", !mcc], ["tab-mcc", mcc]]) {
    $(id).classList.toggle("on", on);
    $(id).setAttribute("aria-selected", String(on));
  }
  if (mcc) $("lookup-q").focus();
};
$("tab-stmt").addEventListener("click", () => showFlow(false));
$("tab-mcc").addEventListener("click", () => showFlow(true));
showFlow(location.hash !== "#statement");

renderContribs();
