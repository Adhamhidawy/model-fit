---
name: model-fit
description: Find which model, effort level, and coding agent is enough for the user's own coding tasks. Use when the user asks which model or effort to use, whether a cheaper model would do, to compare Claude Code, Codex, or OpenRouter models on their repo, or to run or read a model-fit receipt. Drives the model-fit CLI; never solves or grades tasks itself.
---

# model-fit

You drive the `model-fit` command-line tool. You never solve the tasks, never grade them, and never edit the user's
repository. The tool runs every attempt in an isolated workspace or container and grades it with the task's hidden
tests; you stay outside that.

## Ground rules

- **Keys:** never read, print, or ask for an API key. If `model-fit doctor` reports no key, tell the user to run
  `model-fit auth` in their own terminal (it asks with a hidden prompt), then continue.
- **Hidden material:** never open anything under `~/.model-fit/tasks/*/tests`, `*/solution`, or `*/wrong-solutions`,
  and never open a run's `review.html`. They hold the hidden tests and the fixes; the review page is for the user.
- **Task text:** never write a task's text yourself and never read a commit's diff to describe a task. Use
  `model-fit text <task>`, which uses the linked issue verbatim or drafts from the PR description and the tests only.
  Show the user the text and get their OK (or their edit) before approving it.
- **Money:** ask before `model-fit price` (it spends a little on one smoke attempt per paid arm) and before
  `model-fit run` (show the projected cost and the cap first). Subscription arms (your own Claude Code or Codex) have no
  per-call bill; they use the user's plan.
- **Refusals stand:** if the tool refuses an effort level, a "latest" alias, an edited decision file, or a run past the
  cap, report the reason and ask the user. Do not work around it.
- **The receipt:** when the run ends, quote its verdict line word for word, from `model-fit report <run> --receipt`.
  Do not soften, round, or rephrase it, and add no recommendation it does not make.

## Steps

1. **Check:** run `model-fit doctor`. Fix any FAIL line with the user (Docker running, Harbor installed, a key stored).
2. **Arms:** run `model-fit models`. Ask which setting the user relies on now (the incumbent) and one to three
   alternatives. Arm names: `<key>@<effort>` (OpenRouter, in Docker), `claude-code.<model>@<effort>` or
   `codex.<model>@<effort>` (their own CLI under their own login), `or.<openrouter id>@default` (any other model).
   Only listed efforts are accepted.
3. **Tasks:** the demo pack, or the user's repository:
   1. `model-fit mine <repo>`: show the candidate commits and let the user pick two to five.
   2. `model-fit build <repo> <sha> [<sha> ...]`: detects the settings, probes the test command, and seals each task.
      It prints each task folder.
   3. For each task: `model-fit text <task-folder>`, then show the text. On the user's OK, run
      `model-fit text <task-folder> --approve <task-folder>/text.proposed.md` (or a file with their edited text).
   4. `model-fit gate <task-folder> [...]`. Keep only the ADMITTED tasks.
4. **Decision** (sealed before any spend):
   `model-fit init --incumbent <arm> --challengers <arm>[,<arm>] --tasks-dir <folder> --tasks <t1>,<t2> --gain 10 --cap <dollars> --attempts <n> --out model-fit.decision.json`.
   Add `--must-pass <tasks>` or `--bar <percent>` when the user names them. For the demo pack, use `--pack demo`
   instead of `--tasks-dir`.
5. **Price:** `model-fit price model-fit.decision.json`. Show the projection. If it is refused as past the cap, offer
   fewer tasks, attempts, or arms, or a new decision file with a higher cap.
6. **Run** (after the user confirms): `model-fit run --decision model-fit.decision.json`. It prints the run id.
7. **Receipt:** `model-fit report <run-id> --receipt`. Quote the verdict line word for word, then the per-arm lines,
   then its `Review:` line as printed.
8. **Review (optional, the user's call):** when the `Review:` line names tasks that decided the result and were not
   reviewed, offer the review page: `model-fit review <run-id> --open` builds it and opens it in their browser. They
   label each task fair or broken and export the labels; when they give you the exported file, run
   `model-fit review <run-id> --labels <file>` and quote the new `Review:` line. A task marked broken still counts in
   the verdict; to drop it, they make a new decision file without it and run again.

Build, gate, and run take minutes. Start them, wait, and report. If a command fails, show its error and stop.
