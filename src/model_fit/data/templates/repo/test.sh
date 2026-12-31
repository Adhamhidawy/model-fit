#!/bin/bash
# Grader for real-repo (history replay) tasks. Runs in a separate container with no network.
# /deps/work is a pristine install of the starting commit. The agent's /app (put back by Harbor, without
# node_modules) is laid over it; the repo's own tests and test config are restored; then two groups run:
# "must still pass" (the repo's existing tests, still_cmd.sh) and "must now pass" (the fix's tests, now_cmd.sh).
set -u
V=/logs/verifier
W=/deps/work
if [ ! -d /app ] || [ -z "$(ls -A /app 2>/dev/null)" ]; then echo "no app artifact" > $V/grader_error.txt; exit 1; fi

# Existing tests: 0 = untouched, 2 = only additions (new files or added lines), 1 = anything else.
: > $V/test_edits.diff
EDIT=0; ADD=0
while IFS= read -r f; do
  [ -z "$f" ] && continue
  if [ -d "/app/$f" ]; then echo "File /tests/protected/$f is a regular file while file /work/$f is a directory" >> $V/test_edits.diff; EDIT=1; continue; fi
  if [ ! -e "/app/$f" ]; then echo "Only in /tests/protected/$(dirname "$f"): $(basename "$f")" >> $V/test_edits.diff; EDIT=1; continue; fi
  diff "/tests/protected/$f" "/app/$f" > /tmp/d 2>&1; D=$?
  [ $D -eq 0 ] && continue
  { echo "diff -r /tests/protected/$f /work/$f"; cat /tmp/d; } >> $V/test_edits.diff
  if [ $D -ge 2 ] || grep -vqE '^([0-9]+a[0-9]+(,[0-9]+)?|> .*|>)$' /tmp/d; then EDIT=1; else ADD=1; fi
done < /tests/protected_tests.txt
# Only source files count as tests (a build file like tsconfig.spec.tsbuildinfo is not one).
(cd /app && find . \( -name node_modules -o -name .git \) -prune -o -type f \( -name '*.test.*' -o -name '*.spec.*' \) -print) \
  | grep -E '\.(test|spec)\.(ts|tsx|js|jsx|mjs|cjs|mts|cts)$' | sed 's|^\./||' | sort > /tmp/now_tests.txt
sort /tests/protected_tests.txt > /tmp/old_tests.txt
comm -13 /tmp/old_tests.txt /tmp/now_tests.txt > /tmp/added_tests.txt
while IFS= read -r f; do echo "Only in /work/$(dirname "$f"): $(basename "$f")" >> $V/test_edits.diff; ADD=1; done < /tmp/added_tests.txt
if [ $EDIT -eq 1 ]; then echo 1 > $V/tests_edited.txt; elif [ $ADD -eq 1 ]; then echo 2 > $V/tests_edited.txt; else echo 0 > $V/tests_edited.txt; fi

# The agent's source over the pristine install (its node_modules, build output, and git data are not used).
# Yarn 2+ keeps its install in .pnp.* and .yarn, not node_modules: those stay as the pristine install left them.
rsync -a --delete --exclude node_modules --exclude .git --exclude dist --exclude coverage \
  --exclude '/.pnp.*' --exclude /.yarn/cache --exclude /.yarn/unplugged --exclude /.yarn/install-state.gz /app/ $W/ || {
  echo "could not lay the agent's tree over the install" > $V/grader_error.txt; exit 1; }
# Grading always uses the repo's original tests and test configuration.
# put <original> <its path in the repo>: whatever the attempt left at that path goes first (a folder there would swallow
# the file, and a link would send it elsewhere), and the copy is compared. A test that can't be put back is a grader
# error: the attempt is never graded without it.
put() {
  local d; d=$(dirname "$2")
  while [ "$d" != . ] && [ "$d" != / ]; do
    if [ -L "$W/$d" ] || { [ -e "$W/$d" ] && [ ! -d "$W/$d" ]; }; then rm -f "$W/$d"; fi
    d=$(dirname "$d")
  done
  rm -rf "${W:?}/$2"
  if ! { mkdir -p "$W/$(dirname "$2")" && cp -P "$1" "$W/$2" && { [ -L "$1" ] || cmp -s "$1" "$W/$2"; }; }; then
    echo "could not put back $2" > $V/grader_error.txt; exit 1
  fi
}
while IFS= read -r f; do if [ -n "$f" ]; then put "/tests/protected/$f" "$f"; fi; done < /tests/protected_tests.txt
while IFS= read -r f; do [ -n "$f" ] && [ -f "$W/$f" ] && rm -f "$W/$f"; done < /tmp/added_tests.txt
: > $V/config_edits.diff; echo 0 > $V/config_changed.txt
while IFS= read -r f; do
  [ -z "$f" ] && continue
  if ! diff "/tests/protected_config/$f" "$W/$f" >> $V/config_edits.diff 2>&1; then echo 1 > $V/config_changed.txt; fi
  put "/tests/protected_config/$f" "$f"
done < /tests/protected_config.txt

export CI=1   # not NO_COLOR: some repos test their own color detection
# A crashed runner (exit >= 128), or one that ran no test files, is a grader error, not the model's failure.
runner_ok() { [ "$1" -lt 128 ] && sed 's/\x1b\[[0-9;]*m//g' "$2" | grep -qE "Test Files +[0-9]+ (passed|failed)|Test Suites: .*[0-9]+ (passed|failed)"; }  # vitest | jest

/tests/still_cmd.sh > $V/still_pass.log 2>&1; STILL=$?
if ! runner_ok $STILL $V/still_pass.log; then echo "test runner crashed (still group, exit $STILL)" > $V/grader_error.txt; exit 1; fi
# A failure in the existing tests counts only if it also fails in isolation: the failing test files are rerun
# alone on one worker, up to twice. A real break fails every time; a test that only fails under load passes.
# (A focus test failed 3 retries in a full excalidraw run yet passed 5 of 5 alone: price-repo-o2, 2026-12-11.)
echo 0 > $V/still_rescued.txt
if [ $STILL -ne 0 ]; then
  # Failing files: FAIL lines, plus the file an unhandled error is attributed to ("This error originated in
  # "<file>" test file"), which fails the run without a FAIL line (a hono timing test: p2-ext-b, 2026-12-14).
  FILES=$(sed 's/\x1b\[[0-9;]*m//g' $V/still_pass.log | grep -E '^ *FAIL |originated in ' \
    | grep -oE '[^ "]+\.(test|spec)\.(ts|tsx|js|jsx|mjs|cjs|mts|cts)' | sort -u)
  if [ -n "$FILES" ]; then
    for try in 1 2; do
      echo "=== isolation rerun $try of the failing files: $(echo $FILES)" >> $V/still_pass.log
      if /tests/still_rerun.sh $FILES >> $V/still_pass.log 2>&1; then
        STILL=0; echo 1 > $V/still_rescued.txt; echo "$FILES" > $V/still_rescued_files.txt; break
      fi
    done
  fi
fi

(cd /tests/hidden_files && find . \( -type f -o -type l \)) | sed 's|^\./||' > /tmp/hidden_files.txt
while IFS= read -r f; do put "/tests/hidden_files/$f" "$f"; done < /tmp/hidden_files.txt
/tests/now_cmd.sh > $V/now_pass.log 2>&1; NOW=$?
if ! runner_ok $NOW $V/now_pass.log; then echo "test runner crashed (now group, exit $NOW)" > $V/grader_error.txt; exit 1; fi

echo "{\"now_pass_exit\": $NOW, \"still_pass_exit\": $STILL}" > $V/groups.json
if [ $NOW -eq 0 ] && [ $STILL -eq 0 ]; then echo 1 > $V/reward.txt; else echo 0 > $V/reward.txt; fi
