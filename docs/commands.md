# Every command, step by step

Your AI tool (or the chat) runs these for you. They're here if you want to run them yourself or see what's happening.

## Quick start on the demo pack

This compares two cheap OpenRouter models on 2 demo tasks, 1 attempt each, under a 50-cent cap. It needs an OpenRouter key (`model-fit auth`).

Write the plan. It's sealed before anything is spent, so it can't be changed after you see results:

```bash
model-fit init --models deepseek-1214@high,minimax-m3.1-flash@medium --pack demo --tasks web-02-yearly-numbering,web-04-overdue-fields --cap 0.50 --attempts 1
```

Price it. model-fit runs one short attempt per paid model and shows the projected total next to your cap:

```bash
model-fit price model-fit.plan.json
```

Run it:

```bash
model-fit run --plan model-fit.plan.json
```

The first time, pricing and running are slow because model-fit builds a Docker image for each task. On a second Mac account, pricing took about 8 minutes and the run about 4. A "still working" line prints every minute. Later runs reuse the images.

When I ran these commands, both models solved both tasks. Pricing and the run cost $0.056 together one time and $0.086 another.

## Your own repository

Find candidate commits (no model calls):

```bash
model-fit mine ~/code/your-repo
```

Build tasks from the ones you pick. model-fit figures out the package manager, test runner, and Node version, finds a test command where the fix's tests fail before the fix and pass after it, and seals each task: the copy a model gets has no git history, no copy of the tests, and no line from the fix.

```bash
model-fit build ~/code/your-repo 4f2a91c 8be03d7
```

Get each task's description. If the fix links a GitHub issue opened before the fix, model-fit uses it word for word. Otherwise a cheap model drafts one from the pull request's description and the tests, never from the code change or the commit message. With no OpenRouter key, model-fit prints that same material for you or your AI tool to draft from.

```bash
model-fit text ~/.model-fit/tasks/your-repo/your-repo-4f2a91c
```

Approve it, as it is or edited:

```bash
model-fit text ~/.model-fit/tasks/your-repo/your-repo-4f2a91c --approve ~/.model-fit/tasks/your-repo/your-repo-4f2a91c/text.proposed.md
```

Test the tests. The old code has to fail and the real fix has to pass 3 times out of 3 (no model calls):

```bash
model-fit gate ~/.model-fit/tasks/your-repo/your-repo-4f2a91c ~/.model-fit/tasks/your-repo/your-repo-8be03d7
```

Write the plan, price it, and run it:

```bash
model-fit init --models claude-code.claude-haiku-5-5@low,codex.gpt-6-luna@low --tasks-dir ~/.model-fit/tasks/your-repo --tasks your-repo-4f2a91c,your-repo-8be03d7 --attempts 3 --cap 1.00
```

```bash
model-fit price model-fit.plan.json
```

```bash
model-fit run --plan model-fit.plan.json
```

If a run is interrupted, continue it. Attempts that finished aren't run or paid for again:

```bash
model-fit run --plan model-fit.plan.json --run-id <run-id> --resume
```

Show the results again any time:

```bash
model-fit results <run-id>
```

## Other commands

| Command | What it does |
|---|---|
| `model-fit` | Opens the chat (`--model` changes the driver, `--cost-limit` its spending cap, 50 cents by default) |
| `model-fit install` / `uninstall` | Adds or removes the skill and commands in every installed AI tool (`--tool` for one) |
| `model-fit doctor` | Checks Docker, Harbor, your tools, and the key; exits with an error until every FAIL is fixed |
| `model-fit models` | Lists the curated OpenRouter models and every installed tool's own models (`--refresh` asks the tools again) |
| `model-fit auth` | Stores your OpenRouter key in the Mac keychain from a hidden prompt (`--delete` removes it) |
| `model-fit review <run-id> --open` | Builds and opens the local review page (see [results](results.md)) |
