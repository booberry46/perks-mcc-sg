// Trust statements as pdf.js assembles them: the description is on the line
// above the dates, the rate is on the line below, and the header cycle wraps.
import test from "node:test";
import assert from "node:assert/strict";
import { parseStatement } from "../statements.js";

const TEXT = `Trust Bank Singapore Limited
GST Reg No: 202039712G
Block 1A 22 Aug 2026 - 20 Sep
Statement cycle
08 - 109 2026
Transaction
Posting date Description Amount in FCY Amount in SGD
date
14 Aug 14 Aug Previous balance 100.00
WEIXIN*Panduo platform Beijing CN
21 Aug 23 Aug  192.36 CNY 37.26
1 CNY = 0.1937 SGD
25 Aug 25 Aug FAST Credit Payment +100.00
LAVENDER CNFCT SKC JOHOR
03 Sep 05 Sep BAHRU MY 30.60 MYR 9.60
1 MYR = 0.3137 SGD
03 Sep 05 Sep Grab 2.61
WEIXIN*Panduo platform Shenzhen 51801
01 Sep 01 Sep CN 29.90 CNY +5.78
1 CNY = 0.1933 SGD
GEJOA SEOUL KR 250,000.00
12 Sep 14 Sep  245.89
1 KRW = 0.001 SGD KRW
20 Sep 20 Sep Total outstanding balance 1,000.00
Page 2 of 2
`;

test("Trust pdf.js layout: descriptors, amounts, FX and wrapped header cycle", () => {
  const parsed = parseStatement(TEXT);
  assert.equal(parsed.bank, "trust");
  assert.equal(parsed.stmtDate, "2026-09-20");
  const got = parsed.txns.map((t) => ({ date: t.date, desc: t.desc, amount: t.amount, fx: t.fx, fxCcy: t.fx_ccy }));
  assert.deepEqual(got, [
    { date: "2026-08-21", desc: "WEIXIN*Panduo platform Beijing CN", amount: 37.26, fx: true, fxCcy: "CNY" },
    { date: "2026-09-03", desc: "LAVENDER CNFCT SKC JOHOR BAHRU MY", amount: 9.6, fx: true, fxCcy: "MYR" },
    { date: "2026-09-03", desc: "Grab", amount: 2.61, fx: false, fxCcy: null },
    { date: "2026-09-01", desc: "WEIXIN*Panduo platform Shenzhen 51801 CN", amount: -5.78, fx: true, fxCcy: "CNY" },
    { date: "2026-09-12", desc: "GEJOA SEOUL KR", amount: 245.89, fx: true, fxCcy: "KRW" },
  ]);
});
