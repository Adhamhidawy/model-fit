# Reading the results

## The table

- **solved:** attempts solved out of attempts scored. Attempts that failed to run (a grading error, a usage limit on your plan, or an expired login) are retried once and listed separately from the solve rate. If some attempts never got a result, the results say INCOMPLETE at the top.
- **cost:** what the model cost. For your own tools it's an estimate at list price, marked `est.`; free OpenCode models show "free".
- **per solve:** cost divided by solves, so failed attempts count toward it.
- **median time** and **calls:** how long an attempt took and how many model calls (or tool turns) it made.
- **Tokens:** input, the cached part of input, output, and reasoning.
- **Per task:** solved or failed for each model, or "2 of 3" with more attempts.

## The luck line

Models don't solve the same task the same way every time, so some difference between two models is just chance. The luck line says how big a gap in solve rate has to be before it's more than that: about 1.4 times the noise of one rate (1/√n for n attempts), widened when more than two models are compared. With 1 attempt per model, any gap could be luck. With 2 it's 99 points. With 60 (20 tasks × 3 attempts) it's about 18 points. It tells you how sure the numbers can be, and the choice of model stays yours.

## The review page

The automatic checks run on every task. Looking at tasks yourself is optional:

```bash
model-fit review <run-id> --open
```

It builds one page in the run folder that loads nothing from the internet, and opens it. Tasks where the models' solve rates differ come first, because a broken test there could hand one model a fake win. Then tasks nobody solved, then tasks with review flags. Mark each task fair (P) or broken (F), add a note, export your labels, and save them:

```bash
model-fit review <run-id> --labels ~/Downloads/labels-<run-id>.json
```

Reviews are tied to each task's exact content, so rerunning the same tasks needs no new review. The results' `Review:` line always says what hasn't been reviewed. A task you mark broken still counts; to drop it, write a new plan without it and run again.

## What each run saves

Everything stays in `~/.model-fit/runs/<run-id>/`:

| File | What it holds |
|---|---|
| `manifest.json` | the command, model configs, task hashes, pinned versions, image digests, your tools' versions, and your key's usage before the run |
| `results.jsonl` | one row per attempt: result, tests, tokens, cost, which provider and model served each call, and review flags |
| `errors.jsonl` | attempts that failed to run |
| `manifest_final.json` | model-fit's spending sum next to the change in your key's usage, and the key leak check |
| `results.json` | the results, the sealed plan, and the settings that make saved results go stale when they change |
| `jobs/`, `host/` | Harbor's folders, and your tools' transcripts and patches |

Your OpenRouter key never goes into a file, and every run checks that no file it wrote contains it.

## Running the tests

From the repository folder, with your system's Python and no extra packages:

```bash
for t in tests/test_*.py; do python3 -I "$t"; done
```

The expected values were worked out by hand, and every test was seen failing on a deliberately planted bug before I trusted it.
