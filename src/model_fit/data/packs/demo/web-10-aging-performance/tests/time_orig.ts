// W10: time the original agingReport in its own process (it prepares statements per invoice, which
// holds native memory until the process exits). One warm-up, then the median of three.
import { copyFileSync } from "node:fs";
import { openDb } from "/deps/orig/server/db";
import { agingReport } from "/deps/orig/server/repo/reports";

copyFileSync("/deps/big.db", "/tmp/orig.db");
const db = openDb("/tmp/orig.db");
agingReport(db, "2026-12-01");
const t = [0, 1, 2].map(() => {
  const s = performance.now();
  agingReport(db, "2026-12-01");
  return performance.now() - s;
});
console.log(JSON.stringify({ median_ms: t.sort((a, b) => a - b)[1] }));
