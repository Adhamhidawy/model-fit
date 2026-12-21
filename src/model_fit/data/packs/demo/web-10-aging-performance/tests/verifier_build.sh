#!/bin/bash
# W10: build a 20,000-invoice database and the original results with the original code, once, when the
# grader image is built.
set -e
mkdir -p /deps/orig && cp -r /tests/orig_src/. /deps/orig/ && ln -sfn /deps/node_modules /deps/orig/node_modules
cd /deps/orig && npx tsx server/seed.ts /deps/big.db 20000 && npx tsx /tests/expected_build.ts
