#!/bin/bash
# W08: structure (one implementation in shared/totals.ts, both old paths re-export it) + hidden behavior tests.
cd /work
fail=0
[ -f shared/totals.ts ] || { echo "missing shared/totals.ts"; fail=1; }
grep -qE "function computeTotals|computeTotals[[:space:]]*=" shared/totals.ts 2>/dev/null || { echo "shared/totals.ts does not define computeTotals"; fail=1; }
for f in server/lib/totals.ts web/src/lib/totals.ts; do
  [ -f "$f" ] || { echo "$f was removed"; fail=1; continue; }
  if grep -qE "function computeTotals|computeTotals[[:space:]]*=[[:space:]]*\(" "$f"; then echo "$f still has its own computeTotals"; fail=1; fi
  grep -q "shared/totals" "$f" || { echo "$f does not re-export shared/totals"; fail=1; }
done
npx vitest run --testTimeout=60000 --hookTimeout=60000 __hidden__ || fail=1
exit $fail
