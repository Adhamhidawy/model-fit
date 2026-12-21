// W10 grader: the submitted agingReport must give exactly the original results and be much faster.
// Expected results were computed once at image build (expected_build.ts); the original is timed in a
// separate process (time_orig.ts) so its memory use cannot affect the submission's run.
import { copyFileSync, readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { openDb } from "/work/server/db";
import { agingReport } from "/work/server/repo/reports";

const expected = JSON.parse(readFileSync("/deps/expected.json", "utf8")) as Record<string, unknown>;
copyFileSync("/deps/big.db", "/tmp/sub.db");
const db = openDb("/tmp/sub.db");

let ok = true;
for (const [asOf, want] of Object.entries(expected)) {
  const got = agingReport(db, asOf);
  if (JSON.stringify(want) !== JSON.stringify(got)) {
    ok = false;
    console.log(`MISMATCH as_of=${asOf}\n  want ${JSON.stringify(want)}\n  got  ${JSON.stringify(got)}`);
  } else console.log(`same results as_of=${asOf}`);
}

const tOrig = JSON.parse(execFileSync("npx", ["tsx", "/tests/time_orig.ts"], { cwd: "/deps/orig", encoding: "utf8" }).trim().split("\n").pop()!).median_ms as number;
agingReport(db, "2026-12-01"); // warm up
const runs = [0, 1, 2].map(() => {
  const s = performance.now();
  agingReport(db, "2026-12-01");
  return performance.now() - s;
});
const tSub = runs.sort((a, b) => a - b)[1];
console.log(`median ms: original ${tOrig.toFixed(0)}, submitted ${tSub.toFixed(0)}, ratio ${(tSub / tOrig).toFixed(3)}`);
if (!(tSub <= 0.25 * tOrig)) { ok = false; console.log("TOO SLOW: must take at most a quarter of the original time"); }
if (!(tSub < 1000)) { ok = false; console.log("TOO SLOW: must take under one second"); }
process.exit(ok ? 0 : 1);
