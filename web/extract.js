// pdf.js text extraction shared by the developer page (app.js) and the
// end-user page (start.js). No network: worker and wasm are local.
import * as pdfjs from "./vendor/pdf.min.mjs";

pdfjs.GlobalWorkerOptions.workerSrc = "./vendor/pdf.worker.min.mjs";

// Rebuild text lines from pdf.js items: group by baseline y, order by x, pad
// gaps wider than a hair with a space. Rotated items are skipped — banks print
// anti-fraud digits vertically in the margin, and those would otherwise glue
// onto transaction lines ("... 77.74 5").
export function assemble(items) {
  const rows = [];
  for (const item of items) {
    if (typeof item.str !== "string" || item.str === "") continue;
    const [, b, c] = item.transform;
    if (Math.abs(b) > 0.01 || Math.abs(c) > 0.01) continue;
    const x = item.transform[4];
    const y = item.transform[5];
    let row = rows.find((r) => Math.abs(r.y - y) <= 2);
    if (!row) {
      row = { y, parts: [] };
      rows.push(row);
    }
    row.parts.push({ x, str: item.str, width: item.width || 0 });
  }
  rows.sort((a, b) => b.y - a.y);
  return rows
    .map((row) => {
      row.parts.sort((a, b) => a.x - b.x);
      let line = "";
      let end = null;
      for (const p of row.parts) {
        if (end !== null && p.x - end > 1.5) line += " ";
        line += p.str;
        end = p.x + p.width;
      }
      return line.trimEnd();
    })
    .join("\n");
}

export async function extractText(file) {
  if (/\.pdf$/i.test(file.name) || file.type === "application/pdf") {
    const doc = await pdfjs.getDocument({ data: await file.arrayBuffer() }).promise;
    const pages = [];
    let blank = 0;
    for (let i = 1; i <= doc.numPages; i++) {
      const page = await doc.getPage(i);
      const content = await page.getTextContent();
      const text = assemble(content.items);
      if (!text.trim()) blank++;
      pages.push(text);
    }
    return { text: pages.join("\n"), pages: doc.numPages, blank };
  }
  return { text: await file.text(), pages: 0, blank: 0 };
}
