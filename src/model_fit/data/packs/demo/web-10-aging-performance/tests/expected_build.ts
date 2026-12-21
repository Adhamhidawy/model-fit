// W10, run once at grader-image build: the original agingReport's results on the 20,000-invoice database.
import { copyFileSync, writeFileSync } from "node:fs";
import { openDb } from "/deps/orig/server/db";
import { agingReport } from "/deps/orig/server/repo/reports";

export const DATES = ["2026-01-31", "2026-04-15", "2026-07-01", "2026-09-30", "2026-12-01", "2027-06-30"];
copyFileSync("/deps/big.db", "/tmp/expected.db");
const db = openDb("/tmp/expected.db");
const out: Record<string, unknown> = {};
for (const d of DATES) out[d] = agingReport(db, d);
writeFileSync("/deps/expected.json", JSON.stringify(out));
console.log(`expected results written for ${DATES.length} dates`);
