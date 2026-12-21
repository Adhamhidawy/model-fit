#!/bin/bash
# W09: the model's tests must pass on the original csv.ts and fail on every mutant (each breaks one listed behavior).
cd /work
[ -f /app/tests/server/csv.test.ts ] || { echo "no tests/server/csv.test.ts in the submission"; exit 1; }
cp /app/tests/server/csv.test.ts tests/server/csv.test.ts
cp /tests/orig/csv.ts server/lib/csv.ts
npx vitest run --testTimeout=60000 --hookTimeout=60000 tests/server/csv.test.ts || { echo "the new tests fail on the original csv.ts"; exit 1; }
n=$(ls /tests/mutants/*.ts 2>/dev/null | wc -l); [ "$n" -gt 0 ] || { echo "no mutants"; exit 1; }
rc=0
for m in /tests/mutants/*.ts; do
  cp "$m" server/lib/csv.ts
  if npx vitest run --testTimeout=60000 --hookTimeout=60000 tests/server/csv.test.ts >/dev/null 2>&1; then echo "SURVIVED $(basename "$m")"; rc=1; else echo "killed $(basename "$m")"; fi
done
cp /tests/orig/csv.ts server/lib/csv.ts
exit $rc
