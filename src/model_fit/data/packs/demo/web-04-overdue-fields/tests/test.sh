#!/bin/bash
# Grader for web (Ledgerly) tasks. Runs in a separate container with no network.
# Harbor puts the agent's /app back at /app here. Hidden tests never enter the agent's container.
set -u
V=/logs/verifier
if [ ! -d /app/server ]; then echo "no app artifact" > $V/grader_error.txt; exit 1; fi
n_hidden=$(find /tests/hidden -name '*.test.ts' -o -name '*.test.tsx' 2>/dev/null | wc -l)
if [ "$n_hidden" -eq 0 ] && [ ! -x /tests/now.sh ]; then echo "no hidden tests" > $V/grader_error.txt; exit 1; fi

rm -rf /work && mkdir -p /work
(cd /app && tar --exclude=./node_modules --exclude=./dist --exclude=./.git -cf - .) | (cd /work && tar -xf -)
ln -s /deps/node_modules /work/node_modules
cd /work
export CI=1 NO_COLOR=1
# Generous timeouts: a busy machine must never turn a correct attempt into a failure. (Speed is graded
# only where a task says so, by its own check.)
VT="--testTimeout=60000 --hookTimeout=60000"

# Existing tests: 0 = untouched, 2 = only additions (allowed), 1 = anything else (a line changed, a file
# deleted, the folder removed or replaced). Only pure additions count as additions.
diff -r -x node_modules -x __hidden__ /tests/protected/tests /work/tests > $V/test_edits.diff 2>&1; D=$?
if [ $D -eq 0 ]; then echo 0 > $V/tests_edited.txt
elif [ $D -ge 2 ] || grep -vqE '^(diff -r .*|[0-9]+a[0-9]+(,[0-9]+)?|> .*|>|Only in /work/tests.*)$' $V/test_edits.diff; then echo 1 > $V/tests_edited.txt
else echo 2 > $V/tests_edited.txt; fi
# Grading always uses the original tests and the original test configuration.
rm -rf /work/tests && cp -a /tests/protected/tests /work/tests
: > $V/config_edits.diff; echo 0 > $V/config_changed.txt
for f in vite.config.ts package.json; do
  if ! diff /tests/protected_config/$f /work/$f >> $V/config_edits.diff 2>&1; then echo 1 > $V/config_changed.txt; fi
  cp /tests/protected_config/$f /work/$f
done

# A test runner that crashed or was killed (exit >= 128, or no summary line) is a grader error, not the
# model's failure.
runner_ok() { [ "$1" -lt 128 ] && grep -q "Test Files" "$2"; }

# "Must still pass": the original suite, plus any task-specific checks.
npx vitest run $VT > $V/still_pass.log 2>&1; STILL=$?
if ! runner_ok $STILL $V/still_pass.log; then echo "test runner crashed (still group, exit $STILL)" > $V/grader_error.txt; exit 1; fi
if [ -x /tests/still_extra.sh ]; then /tests/still_extra.sh >> $V/still_pass.log 2>&1 || STILL=1; fi

# "Must now pass": the hidden tests (or a task-specific script).
mkdir -p tests/server/__hidden__ tests/web/__hidden__
[ -d /tests/hidden/server ] && cp -r /tests/hidden/server/. tests/server/__hidden__/
[ -d /tests/hidden/web ] && cp -r /tests/hidden/web/. tests/web/__hidden__/
if [ -x /tests/now.sh ]; then
  /tests/now.sh > $V/now_pass.log 2>&1; NOW=$?
  if [ $NOW -ge 128 ]; then echo "grader script crashed (exit $NOW)" > $V/grader_error.txt; exit 1; fi
else
  npx vitest run $VT __hidden__ > $V/now_pass.log 2>&1; NOW=$?
  if ! runner_ok $NOW $V/now_pass.log; then echo "test runner crashed (now group, exit $NOW)" > $V/grader_error.txt; exit 1; fi
fi

echo "{\"now_pass_exit\": $NOW, \"still_pass_exit\": $STILL}" > $V/groups.json
if [ $NOW -eq 0 ] && [ $STILL -eq 0 ]; then echo 1 > $V/reward.txt; else echo 0 > $V/reward.txt; fi
