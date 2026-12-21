# model-fit

Is a cheaper model, or a lower effort level, good enough for your code? model-fit answers that by testing models on your own code.

It takes real bug fixes from your repository's history, rewinds the code to just before each fix, and asks each model to make the fix again. Then it checks every answer with the tests that came with the real fix, and prints a short receipt that tells you whether to keep the setup you use today or switch.

You can compare:

- models on [OpenRouter](https://openrouter.ai), which model-fit runs with mini-swe-agent inside Docker, and
- your own Claude Code or Codex, running under your own login.

If you just want to see how it works first, there's a 10-task demo pack built in.

## What you get

Here are two real receipts. Both compare Claude Opus 5.5 at high effort, the kind of setup you might be using today, against the much cheaper DeepSeek V4.1 Flash 1214 at max effort, both through OpenRouter, with 2 tasks and 1 attempt per task.

### On someone else's repository

These tasks came from [pathe](https://github.com/unjs/pathe), an open-source path library. model-fit turned two real bug fixes from its history into tasks, with no hand-written setup:

```
Receipt for run run-20261221-135825 (2026-12-21)

  opus-5.5@high                      solved 1/2 (50.0%)  $0.5014 per success
  deepseek-1214@max                  solved 2/2 (100.0%)  $0.0363 per success

deepseek-1214@max vs opus-5.5@high: cannot rank at this size, so keep the incumbent
  - the largest gap this run could show is 50.0 points, below the 99.0-point threshold

Review: 0 of 2 tasks reviewed; the 1 task that decided the result was not: pathe-b52fcacc.
  Review them with: model-fit review run-20261221-135825
```

How to read it:

- The first two lines show how many attempts each setup solved, and what each success cost. That cost counts every attempt, so Opus's $0.5014 includes the attempt it failed.
- Opus failed one task, `pathe-b52fcacc`: 2 of its 379 tests failed, both about keeping a Windows network path (`\\unc-server-name\unc-path`) in its `//unc-server-name/unc-path` form. DeepSeek passed it.
- Even so, the receipt's answer is "cannot rank at this size". With 1 attempt per task, a one-task difference could be luck, and the line under it says why: the biggest gap this run could show is 50 points, and it would take 99.
- The last part says the task that decided the result hasn't been checked by a person yet. A broken test there could hand one side a fake win, so it's worth a look before you trust it (see [Reviewing tasks](#reviewing-tasks-optional)).
- When a challenger fails a task your current setup solved, the receipt adds a "regressions" line that lists it.

### On the built-in demo pack

The same two models on 2 of the 10 demo tasks:

```
Receipt for run run-20261221-134327 (2026-12-21)

  opus-5.5@high                      solved 2/2 (100.0%)  $0.2156 per success
  deepseek-1214@max                  solved 2/2 (100.0%)  $0.0115 per success

deepseek-1214@max vs opus-5.5@high: every arm passed, so the comparison is cost and time
  - both arms solved every attempt of every task

Review: the 2 tasks come from a model-fit pack, approved with the pack.
```

Both models solved both tasks, so the receipt compares cost, and DeepSeek cost about 19 times less per success ($0.0115 against $0.2156). The demo tasks were checked by hand when the pack was made, so there's nothing left to review.

Both runs used only 1 attempt per task. That's enough to show how model-fit works, but ranking models takes more tasks and attempts. Together they cost $1.62, pricing included, and each one's spending matched the change in my OpenRouter key's usage to the cent.

The answer is always one of these five sentences, word for word. model-fit never prints anything softer or stronger:

| What the receipt says | What it means |
|---|---|
| keep the incumbent | Your current setup solves measurably more, or the other one breaks a rule you set (a minimum solve rate, or a task it must pass). |
| switch, for this task set, on this date, at this sample size | The other setup solves measurably more, by at least the gain you asked for, and doesn't fail any task you marked as must-pass. |
| not enough to tell, so keep the incumbent | The difference is small enough to be luck. |
| cannot rank at this size, so keep the incumbent | Even the biggest possible difference in this run would be too small to trust, so a tie here tells you nothing. Add tasks or attempts. |
| every arm passed, so the comparison is cost and time | Every setup solved every attempt, so the choice comes down to cost and time. |

What counts as "measurably"? Models don't solve the same task the same way every time, so some difference between two setups is just luck. model-fit only calls a gap real when it's bigger than 1.4 times the larger side's noise (about 1/√n for n attempts), and it raises that bar when you compare more than one alternative at once. With 2 attempts per side, the bar is 99 points, which is why the pathe run above can't rank anything. With 20 tasks at 3 attempts each, it drops to about 18 points for a single alternative.

## A few words you'll see

- **Setup, or arm:** one model, at one effort level, run by one tool. `deepseek-1214@high` means DeepSeek V4.1 Flash 1214 at high effort through OpenRouter. `claude-code.claude-haiku-5-5@low` means your own Claude Code with Haiku 5.5 at low effort.
- **Incumbent:** the setup you use today. **Challengers:** the ones you want to compare against it.
- **Task:** one real bug fix from your repository, rebuilt so a model can try it again. **Attempt:** one try at one task.
- **Decision file:** your rules for the comparison, written down before any money is spent: who the incumbent is, how big a win would make you switch, and your spending cap.

## Before you start

You need:

- a Mac with Apple silicon (it's the only setup tested so far),
- [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/), running,
- [uv](https://docs.astral.sh/uv/getting-started/installation/) and git,
- an [OpenRouter](https://openrouter.ai) API key with a little credit on it.

For your own repository, it needs to be JavaScript or TypeScript, with tests run by vitest or jest, and npm, pnpm, or yarn as the package manager. Other languages aren't supported yet.

To compare your Claude Code or Codex subscription, you also need that tool installed and signed in, plus Node.js and your repo's package manager on your Mac.

<details>
<summary>Exact versions I tested with</summary>

| Tool | Version tested | Needed for |
|---|---|---|
| macOS on Apple silicon | 27.2.1 | everything |
| uv | 0.13.5 | installing model-fit and Harbor |
| Docker Desktop | engine 29.8.0, 16 GB of memory | building and grading every task |
| [Harbor](https://pypi.org/project/harbor/) | 0.28.0 (pinned; the wizard installs it) | running tasks in containers |
| git | any recent | reading your repository's history |
| An OpenRouter key | | OpenRouter models, and drafting task descriptions |
| Node.js and your repo's package manager | Node 25.8.1 here | only for Claude Code or Codex setups, which work on your Mac |
| Claude Code | 2.1.330 | optional: `claude-code.*` setups, and the plugin |
| Codex CLI | 0.171.0 | optional: `codex.*` setups, and the skill |

Inside each task's container, model-fit pins Node 24.23.0 (`node:24.23.0-bookworm-slim`), uv 0.13.13, mini-swe-agent 2.4.6, litellm 1.114.0, orjson 3.13.0, and fastapi 0.168.1. It also uses uv's `--exclude-newer 2026-12-18T00:00:00Z`, so the packages those pull in can't drift either. Each run's manifest records the digests of the Docker base images it used.

</details>

## Quick start: try it on the demo pack

This compares two cheap OpenRouter models on 2 demo tasks, with 1 attempt each and a 50-cent spending cap.

**1. Install uv**, if you don't have it. The official installer puts it in `~/.local/bin`:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

**2. Get model-fit and install it:**

```bash
git clone https://github.com/Adhamhidawy/model-fit.git
```

```bash
cd model-fit
```

```bash
uv tool install .
```

If your shell then says `command not found: model-fit`, run `uv tool update-shell` and open a new terminal window.

**3. Save your OpenRouter key.** It asks for the key with a hidden prompt and keeps it in your Mac's keychain. model-fit never prints it or writes it to a file:

```bash
model-fit auth
```

**4. Check your setup:**

```bash
model-fit doctor
```

You want every line to say OK, like this:

```
OK    Python 3.13.12
OK    Darwin arm64
OK    Docker 29.8.0 running, 15.6 GiB memory
OK    Harbor 0.28.0
OK    uv found
OK    mini-swe-agent 2.4.6 (installed by Harbor inside each task container)
OK    OpenRouter key from the keychain accepted; no credit limit set
```

If a line says FAIL, it tells you the fix, such as starting Docker Desktop or running `model-fit auth`, and `doctor` keeps exiting with an error code until every line passes. If Harbor is missing, install it:

```bash
uv tool install harbor==0.28.0
```

**5. Write down the comparison.** This saves the decision file in the folder you're in:

```bash
model-fit init --incumbent deepseek-1214@high --challengers minimax-m3.1-flash@medium --pack demo --tasks web-02-yearly-numbering,web-04-overdue-fields --cap 0.50 --attempts 1
```

**6. Price it.** model-fit runs one short attempt per model, then shows the projected total next to your cap:

```bash
model-fit price model-fit.decision.json
```

**7. Run it:**

```bash
model-fit run --decision model-fit.decision.json
```

The first time, steps 6 and 7 are slow, because model-fit builds a Docker image for each task. On a second Mac account, pricing took about 8 minutes and the run about 4. model-fit prints a "still working" line every minute so you know it hasn't stalled. Later runs reuse the images and go much faster.

You'll get a receipt like the one above. When I ran exactly these commands on 2026-12-17 (run `run-20261217-143818`), both models solved both tasks, so the receipt said "every arm passed, so the comparison is cost and time": DeepSeek cost $0.0088 per solved task and MiniMax $0.0107. Pricing and the run together cost $0.056 that time, and $0.086 on the second account.

If a model call fails while pricing, the error shows the provider's own message, for example `deepseek-1214@high: the provider answered HTTP 502: Insufficient Balance`. That one came from DeepSeek's side and cleared up within minutes.

## Test it on your own repository

### Pick the models

```bash
model-fit models
```

This lists 10 OpenRouter models I've checked, each tied to its maker's own endpoint, with the effort levels I tested and the date I tested them. It also lists the Claude Code and Codex models you can use. model-fit refuses an effort level that isn't listed for a model, and it refuses a floating "latest" alias, so you always know exactly what ran. Any other OpenRouter model works as `or.<id>@default`: paste its id or its openrouter.ai page URL.

### The easy way: the wizard

```bash
model-fit start
```

It walks you through 8 steps:

1. Checks what you have installed, and installs Harbor if it's missing.
2. Checks your key.
3. Lets you pick models and effort levels, showing only the levels I checked for each model.
4. Asks which setup you use today (the incumbent). The others become the challengers.
5. Builds tasks, from the demo pack or from your repository's commits.
6. Saves and seals the decision file.
7. Prices the run against your cap.
8. Runs it after you say yes, and prints the receipt.

Your answers are written down before anything is spent, and the receipt judges the results against them. The decision file is hashed and dated, and model-fit refuses to run from an edited copy, so nobody can move the goalposts after seeing the results.

### Step by step, if you'd rather see each part

**Find candidate commits.** This makes no model calls:

```bash
model-fit mine ~/code/your-repo
```

**Build tasks from the commits you pick.** model-fit figures out the package manager, the test runner, and the Node version. Then it tries test commands until the fix's own tests fail on the old code and pass with the fix. It also seals each task: it checks that the workspace a model gets has no git history, no copy of the tests, and no line from the fix.

```bash
model-fit build ~/code/your-repo 4f2a91c 8be03d7
```

**Approve each task's description.** Every task needs a short text that says what to fix. If the fix links a GitHub issue that was opened before the fix, model-fit uses that issue word for word. Otherwise it drafts one from the pull request's description and the tests, and never from the code change or the commit message. You read it, then approve it as it is or approve your own edit:

```bash
model-fit text ~/.model-fit/tasks/your-repo/your-repo-4f2a91c
```

```bash
model-fit text ~/.model-fit/tasks/your-repo/your-repo-4f2a91c --approve ~/.model-fit/tasks/your-repo/your-repo-4f2a91c/text.proposed.md
```

**Test the tests.** The old code has to fail, and the real fix has to pass 3 times out of 3. Demo tasks also come with hand-written near-miss answers, which have to fail. No model calls here either:

```bash
model-fit gate ~/.model-fit/tasks/your-repo/your-repo-4f2a91c ~/.model-fit/tasks/your-repo/your-repo-8be03d7
```

**Write down the comparison, before spending anything.** In this example, the incumbent is DeepSeek at high effort, the challenger is your own Claude Code with Haiku at low effort, a switch needs a 10-point gain, and the cap is $1:

```bash
model-fit init --incumbent deepseek-1214@high --challengers claude-code.claude-haiku-5-5@low --tasks-dir ~/.model-fit/tasks/your-repo --tasks your-repo-4f2a91c,your-repo-8be03d7 --gain 10 --cap 1.00 --attempts 3
```

For the demo pack, use `--pack demo` and leave out `--tasks-dir` and `--tasks`. If you have a minimum solve rate or tasks a challenger must pass, add `--bar <percent>` or `--must-pass <tasks>`.

**Price it, then run it:**

```bash
model-fit price model-fit.decision.json
```

```bash
model-fit run --decision model-fit.decision.json
```

The run prints its id and the receipt. You can print the receipt again any time:

```bash
model-fit report <run-id> --receipt
```

## Use it from Claude Code or Codex

You can also drive model-fit by chatting with Claude Code or Codex. From inside the model-fit folder, add the Claude Code plugin:

```bash
claude plugin marketplace add ./
```

```bash
claude plugin install model-fit@model-fit
```

Then `/model-fit:setup` checks your machine, `/model-fit:compare` walks you through a comparison in the chat, and `/model-fit:receipt` shows a receipt. These commands pre-approve `model-fit` commands only (`Bash(model-fit:*)`), and anything else still asks you first.

For Codex, copy the same skill to where Codex looks for skills, then ask Codex to use the model-fit skill:

```bash
mkdir -p ~/.codex/skills/model-fit && cp plugin/skills/model-fit/SKILL.md ~/.codex/skills/model-fit/
```

The skill tells the agent to run only `model-fit` commands, to ask you before pricing and before running, to stay out of the hidden tests and the review page, and to quote the receipt's answer word for word. In my test sessions:

- Claude Code ran only `model-fit` commands. It tried one shell loop with `cat`, and its permissions refused it.
- Codex ran only `model-fit` commands, apart from reading the skill file with `cat`.
- Both quoted the receipt's answer word for word.

One catch with Codex: inside its default sandbox, model-fit can't reach Docker, the network, or your keychain. It also can't start a sandboxed Claude Code or Codex setup, because macOS doesn't allow one sandbox inside another. In my test I started Codex with `--dangerously-bypass-approvals-and-sandbox` and told it to run only model-fit commands. Think that through before you do the same.

## Comparing your Claude Code or Codex subscription

A `claude-code.*` or `codex.*` setup runs the official tool you already have installed, as you, under the login it already has. model-fit never reads, copies, or stores your Claude or ChatGPT login. Each attempt goes like this:

1. model-fit copies the task's old code into a fresh folder under `~/.model-fit/workspaces/` and installs its dependencies there.
2. It runs `claude -p` or `codex exec` in that folder, using the tool's own sandbox and permission settings. The tool can only write inside that folder, and can only read that folder plus the system and Node folders its commands need. Claude Code gets only its Bash, Read, Edit, Write, Glob, and Grep tools, with no web tools, no memory, no MCP servers, and none of your settings. Codex runs in a throwaway session that ignores your config, with web search off, and can only reach localhost.
3. model-fit saves the change the tool made as a patch, and deletes the folder.
4. It applies that patch inside the same container every other setup is graded in, and grades it with the same tests.

When I probed this, attempts to read the home folder, the hidden tests, or `~/.ssh` were refused, and so was the internet. If a transcript shows a read outside the folder anyway, model-fit flags that attempt for review.

The receipt shows the tokens and time each tool reports, and the cost as "cost unknown (subscription)". Claude Code reports its own `total_cost_usd` estimate; model-fit stores it next to the result but never uses it as the cost. The effort level on record is the one model-fit asked the tool to use.

**Is this allowed by the vendors' terms?** I read them on 2026-12-17, and neither vendor talks about this exact case: a script on your own machine that runs the unmodified official tool under your own login. Here's what they do say:

- Anthropic's [Claude Code legal page](https://code.claude.com/docs/en/legal-and-compliance) says it does not "prevent an end user from signing in to the unmodified Claude Code binary with their own Claude subscription", and that Pro, Max, and Ultra usage limits "assume ordinary, individual usage of Claude Code and the Agent SDK." Anthropic's [consumer terms](https://www.anthropic.com/legal/consumer-terms) (effective Oct 8, 2025) bar access "through automated or non-human means, whether through a bot, script, or otherwise", unless it's through an API key or Anthropic explicitly allows it.
- OpenAI's [Codex non-interactive page](https://developers.openai.com/codex/noninteractive) documents `codex exec` for scripts and CI. It says `codex exec` reuses your saved sign-in by default, and it recommends API keys as the default for automation. OpenAI's [Terms of Use](https://openai.com/policies/row-terms-of-use/) (effective Jan 1, 2026) bar sharing your account credentials and getting around rate limits.

Decide for yourself whether your use fits. OpenRouter setups are billed to your OpenRouter API key and never touch a Claude or ChatGPT subscription, so the question doesn't come up for them, and Claude and GPT models are on OpenRouter too.

## What it costs

OpenRouter setups are billed to your OpenRouter key. Before a run, `model-fit price` spends one short attempt per paid setup on one task, then estimates the full run as that cost × tasks × attempts × 2. If the estimate is over your cap, the run won't start, and during the run model-fit won't start an attempt that could push spending past the cap.

In my runs, one DeepSeek V4.1 Flash 1214 attempt cost anywhere from $0.0066 (a demo task, solved quickly) to $0.148 (a valtio task where it hit the 100-call limit). Drafting a task description with the same model costs under a cent. Claude Code and Codex setups have no per-attempt bill; they use up your plan's allowance instead.

## Your API key

The key lives in your login keychain (service `model-fit`, account `openrouter`). If you set an `OPENROUTER_API_KEY` environment variable, model-fit uses that instead. It never writes the key to a file, and after each run it checks that no file it wrote contains the key. You'll see `key leak check: 0 file(s) contain the key` in the run's final manifest.

## Checking the results yourself

Everything a run produces stays in `~/.model-fit/runs/<run-id>/`. A run counts as reconciled when the spending model-fit added up matches the change in your OpenRouter key's usage. On the pathe run above, it matched to the cent ($0.573962 both ways). For the full summary of a run:

```bash
model-fit report <run-id>
```

<details>
<summary>What each file in a run folder holds</summary>

| File | What it holds |
|---|---|
| `manifest.json` | the command, setup configs, task hashes, pinned versions, Docker image digests, the Claude Code and Codex versions, and your key's usage before the run |
| `results.jsonl` | one row per attempt: the result, whether the tests passed, tokens, the billed and computed cost, which provider and model served each call, and any review flags |
| `errors.jsonl` | attempts that failed to run (an infrastructure or grading error). These are retried, and their count is shown separately from the solve rate |
| `manifest_final.json` | the spending from the rows next to the change in your key's usage, plus the key leak check |
| `receipt.json` | the receipt's answers, each task's outcome (fixed, unchanged, regression, still failing), and the settings that make the receipt go stale when they change |
| `jobs/`, `host/` | Harbor's trial folders, and the Claude Code or Codex transcripts and patches |

</details>

### Reviewing tasks (optional)

Every task always goes through the automatic checks (the "test the tests" step above). Looking at tasks yourself is optional, and model-fit makes it quick:

```bash
model-fit review <run-id> --open
```

This builds a single page in the run folder, which loads nothing from the internet, and opens it. The tasks that decided the result come first, because a broken test there could hand a fake win to one side. Then come tasks nobody solved, then tasks with review flags. Mark each task fair (P) or broken (F), add a note if you want, and export your labels. Then save them:

```bash
model-fit review <run-id> --labels ~/Downloads/labels-<run-id>.json
```

Reviews are tied to each task's exact content, so rerunning the same tasks doesn't need a new review, and a task that changes counts as unreviewed again. The receipt's `Review:` line always tells you what hasn't been reviewed. A task you mark broken still counts toward the receipt's answer; to drop it, write a new decision file without it and run again.

### Running the tests

The test suite runs from the repository folder with your system's Python and no extra packages:

```bash
for t in tests/test_*.py; do python3 -I "$t"; done
```

Each test file prints what it checked and that it passed. The expected values were worked out by hand, and every test was seen failing on a deliberately planted bug before I trusted it.

## Removing everything

Remove your key from the keychain:

```bash
model-fit auth --delete
```

Remove model-fit, and Harbor too if you only installed it for this:

```bash
uv tool uninstall model-fit
```

```bash
uv tool uninstall harbor
```

Remove tasks, runs, reviews, and downloaded price lists:

```bash
rm -rf ~/.model-fit
```

Remove the Docker images model-fit leaves behind when it builds tasks:

```bash
docker images --format '{{.Repository}}:{{.Tag}}' | grep '^model-fit-probe-' | xargs docker rmi
```

Remove the Claude Code plugin and the Codex skill:

```bash
claude plugin uninstall model-fit@model-fit
```

```bash
claude plugin marketplace remove model-fit
```

```bash
rm -rf ~/.codex/skills/model-fit
```

## Known limits

- **Your Mac and the grading container use different Node versions.** Claude Code and Codex setups work on your Mac with your Node (25.8.1 in my tests), but grading happens in the container with Node 24.23.0. A fix that depends on the Node version could pass where it ran and fail where it's graded.
- **Claude Code's built-in plugins can't be turned off** when it runs headless. model-fit records which ones were loaded in each attempt's transcript.
- **The demo pack is easy.** In my own run, 433 of 450 attempts on its 10 tasks were solved (96.2%). Use it to see how model-fit works, and use your own repository's tasks to compare models. Every demo task carries a marker string (`7c1e2a90-5b3d-4f8e-9a61-model-fit-web`) so it can be spotted if it ever leaks into a model's training data.
- **Small runs can't rank.** At 2 tasks and 1 attempt per side, the bar is 99 points, so only one side solving both tasks while the other solves neither can produce "keep" or "switch".
- **Tested so far:** macOS on Apple silicon, JavaScript and TypeScript, and OpenRouter, Claude Code, and Codex.

## License

MIT, copyright 2026 Adham Khaled. See [LICENSE](LICENSE).
