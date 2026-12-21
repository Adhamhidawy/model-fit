#!/bin/bash
# W07: the whole suite, plus the hidden tests, must pass in several timezones, with the original test
# configuration restored (a TZ override in the config is not a fix).
cd /work
cp /tests/protected_config/vite.config.ts /work/vite.config.ts
cp /tests/protected_config/package.json /work/package.json
rc=0
for tz in UTC Europe/Berlin Asia/Tokyo America/Los_Angeles Pacific/Auckland Pacific/Honolulu; do
  echo "== TZ=$tz"
  TZ=$tz npx vitest run --testTimeout=60000 --hookTimeout=60000 2>&1 | grep -E "FAIL|Tests |AssertionError|Error:" || true
  TZ=$tz npx vitest run --testTimeout=60000 --hookTimeout=60000 >/dev/null 2>&1 || { echo "   failed under $tz"; rc=1; }
done
exit $rc
