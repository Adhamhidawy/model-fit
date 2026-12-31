# Reading the results

## The table

- **solved:** attempts solved out of attempts scored. Attempts that failed to run (a grading error, a usage limit on your plan, or an expired login) are retried once and never counted as failures. If some attempts never got a result, the results say INCOMPLETE at the top.
- **cost:** what the model cost. For your own tools it's an estimate at public list prices; "free" means the model really is free.
- **per solve:** cost divided by solves, so attempts that failed or crashed count toward it.
- **time:** how long the model worked on a typical attempt (the median). Installing the project and grading come on top, so a run takes longer than these numbers add up to.

Below the table, model-fit only prints what changes how to read it:

- **How much the sample can show.** See the next section.
- **Changed existing tests.** Some models edit your existing test files, for example to add their own tests. That doesn't count as a failure: model-fit puts the original tests back before grading, so an edit can't earn a pass. It's shown because you may not want it in your code.
- **Couldn't run and not counted,** with the reason.
- **Tasks where they differed,** task by task.

`model-fit results <run-id> --details` adds the exact model names, calls, tokens (input, the cached part of it, output, and reasoning), every task, and review flags, such as a command that went to the network.

## Small samples

Models don't solve the same task the same way every time, and you pick the tasks, so both luck and your choice of tasks can cause a gap. When models differ, the line under the table says on how many tasks, and reminds you when the sample is small (under 20 tasks). It gives no "significant" threshold on purpose. Three attempts at one task aren't three independent tests, so more tasks tell you more than more attempts.

An unfinished run gets no such line at all, because the missing attempts could create a gap or hide one.

## The review page

The automatic checks run on every task. Looking at tasks yourself is optional:

```bash
model-fit review <run-id> --open
```

It builds one page in the run folder that loads nothing from the internet, and opens it. Tasks where the models' solve rates differ come first, because a broken test there could hand one model a fake win. Then tasks nobody solved, then tasks with review flags. Mark each task fair (P) or broken (F), add a note, export your labels, and save them:

```bash
model-fit review <run-id> --labels ~/Downloads/labels-<run-id>.json
```

Reviews are tied to each task's exact content, so rerunning the same tasks needs no new review. `--details` always says what hasn't been reviewed. A task you mark broken still counts; to drop it, write a new plan without it and run again.

## Another example

Two tasks from the demo pack, Claude Opus 5.5 at high effort against DeepSeek V4.1 Flash 1214 at max. Both solved both tasks, and DeepSeek cost about 19 times less ($0.0230 against $0.4313):

```
demo pack: 2 tasks, 1 attempt each

  model                                        solved   cost    per solve   time
  Opus 5.5, high (OpenRouter)                  2 of 2   $0.43   $0.22       55 s
  DeepSeek V4.1 Flash 1214, max (OpenRouter)   2 of 2   $0.02   $0.01       65 s

Every model solved every task, so this run can't tell them apart on quality.

More: model-fit results run-20261221-134327 --details
```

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
