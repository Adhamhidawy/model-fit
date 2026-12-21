# model-fit

model-fit runs your own coding tasks on the model and effort level you use today, and on the alternatives you name, then prints a receipt that says whether to keep your setting or switch. A setting can be an OpenRouter model run by mini-swe-agent in Docker, or your own Claude Code or Codex under your own login.

The tasks come from your repository's history. model-fit finds recent commits that changed both code and tests, rebuilds the code as it was before each fix, and grades every attempt with the tests the fix added. You can also start with the 10-task demo pack that ships with it.

A receipt from a real run on [pathe](https://github.com/unjs/pathe), with 2 tasks and 1 attempt each:

```
Receipt for run run-20261217-123844 (2026-12-17)

  deepseek-1214@high                 solved 2/2 (100.0%)  $0.0313 per success
  codex.gpt-6-luna@low               solved 1/2 (50.0%)  cost unknown (subscription)

codex.gpt-6-luna@low vs deepseek-1214@high: cannot rank at this size, so keep the incumbent
  - the largest gap this run could show is 50.0 points, below the 99.0-point threshold
  regressions: pathe-b52fcacc

Review: 0 of 2 tasks reviewed; the 1 task that decided the result was not: pathe-b52fcacc.
  Review them with: model-fit review run-20261217-123844
```

The verdict is one of five sentences, and model-fit prints nothing softer or stronger than these:

- **keep the incumbent:** your current setting solves measurably more, or the alternative breaks a rule you set (a minimum solve rate, or a task it must pass).
- **switch, for this task set, on this date, at this sample size:** the alternative solves measurably more, by at least the gain you asked for, and regresses on no task you marked as must-pass.
- **not enough to tell, so keep the incumbent:** the gap is inside the noise.
- **cannot rank at this size, so keep the incumbent:** no gap this run could produce would clear the noise threshold, so a tie here says nothing. Add tasks or attempts.
- **every arm passed, so the comparison is cost and time.**

"Measurably" means the gap is bigger than 1.4 times the larger arm's noise (about 1/√n for n attempts), widened when you compare more than one alternative. With 2 attempts per arm that threshold is 99 points, which is why the pathe run above can't rank anything. Twenty tasks at 3 attempts each bring it down to about 18 points for one alternative.

## Requirements

Built and tested on macOS on Apple silicon only.

| Tool | Version tested | Needed for |
|---|---|---|
| macOS on Apple silicon | 27.2.1 | everything |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | 0.13.5 | installing model-fit and Harbor |
| Docker Desktop | engine 29.8.0, 16 GB of memory | building and grading every task |
| [Harbor](https://pypi.org/project/harbor/) | 0.28.0 (pinned; the wizard installs it) | running tasks in containers |
| git | any recent | mining your repository |
| An [OpenRouter](https://openrouter.ai) key | | OpenRouter arms, and drafting task text |
| Node.js and your repo's package manager | Node 25.8.1 here | only for Claude Code or Codex arms, which work on your Mac |
| Claude Code | 2.1.330 | optional: `claude-code.*` arms, and the plugin |
| Codex CLI | 0.171.0 | optional: `codex.*` arms, and the skill |

If you don't have uv yet, its official installer puts it in `~/.local/bin`:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Your repository needs JavaScript or TypeScript tests run by vitest or jest, with npm, pnpm, or yarn. Other languages aren't supported yet.

Inside each task container, model-fit pins Node 24.23.0 (`node:24.23.0-bookworm-slim`), uv 0.13.13, mini-swe-agent 2.4.6, litellm 1.114.0, orjson 3.13.0, and fastapi 0.168.1, with uv's `--exclude-newer 2026-12-18T00:00:00Z` so the packages those pull in can't drift either. Each run's manifest records the image digests it used.

**Cost.** OpenRouter arms bill your OpenRouter key. Before a run, `model-fit price` spends one smoke attempt per paid arm on one task and projects the full run as smoke cost × tasks × attempts × 2. The run refuses to start when that projection is over your cap, and it won't start an attempt that could take spend past the cap. In our runs, one DeepSeek V4.1 Flash 1214 attempt cost from $0.0066 (a demo task, solved quickly) to $0.148 (a valtio task where it hit the 100-call limit). Drafting a task's text with the same model costs under a cent. Claude Code and Codex arms have no per-call bill; they use your plan's allowance.

## Launch

Clone the repository and install the command from inside it:

```bash
git clone https://github.com/Adhamhidawy/model-fit.git
```

```bash
cd model-fit
```

```bash
uv tool install .
```

That puts the `model-fit` command in `~/.local/bin`. If your shell then says `command not found: model-fit`, run `uv tool update-shell` and open a new terminal window.

Store your OpenRouter key in the macOS keychain. It asks with a hidden prompt and never prints the key:

```bash
model-fit auth
```

The key lives in your login keychain (service `model-fit`, account `openrouter`). An `OPENROUTER_API_KEY` environment variable takes priority over it. model-fit never writes the key to a file, and each run checks that no file it wrote contains the key (`key leak check: 0 file(s) contain the key` in the run's manifest).

To drive model-fit from Claude Code, add the plugin:

```bash
claude plugin marketplace add .
```

```bash
claude plugin install model-fit@model-fit
```

To drive it from Codex, copy the same skill to where Codex reads skills:

```bash
mkdir -p ~/.codex/skills/model-fit && cp plugin/skills/model-fit/SKILL.md ~/.codex/skills/model-fit/
```

## Check

```bash
model-fit doctor
```

Expected output, with every line OK:

```
OK    Python 3.13.12
OK    Darwin arm64
OK    Docker 29.8.0 running, 15.6 GiB memory
OK    Harbor 0.28.0
OK    uv found
OK    mini-swe-agent 2.4.6 (installed by Harbor inside each task container)
OK    OpenRouter key from the keychain accepted; no credit limit set
```

A FAIL line names the fix (start Docker Desktop, `uv tool install harbor==0.28.0`, `model-fit auth`), and `doctor` exits non-zero until every line passes.

`model-fit models` lists the 10 curated OpenRouter models, each pinned to its maker's endpoint with the effort levels we checked and the date we checked them, plus the Claude Code and Codex models. model-fit refuses an effort level that isn't listed for a model, and a floating "latest" alias. Any other OpenRouter model runs as `or.<id>@default`: paste its id or its openrouter.ai page URL.

## Drive

### A first run on the demo pack

Do Launch and Check first: this needs the `model-fit` command and your stored key. This compares two cheap OpenRouter models on 2 demo tasks with 1 attempt each, under a 50-cent cap. Install Harbor first if `doctor` said it's missing:

```bash
uv tool install harbor==0.28.0
```

Write the decision file (in the current folder):

```bash
model-fit init --incumbent deepseek-1214@high --challengers minimax-m3.1-flash@medium --pack demo --tasks web-02-yearly-numbering,web-04-overdue-fields --cap 0.50 --attempts 1
```

Price it. This runs one short attempt per model and prints the projected total against the cap:

```bash
model-fit price model-fit.decision.json
```

Run it. The first run builds each task's image, which takes a few minutes; later runs reuse it:

```bash
model-fit run --decision model-fit.decision.json
```

It ends with a receipt like the one at the top of this page. When we ran exactly these commands on 2026-12-17 (run `run-20261217-143818`), both models solved both tasks, so the verdict was "every arm passed, so the comparison is cost and time": DeepSeek at $0.0088 per solved task and MiniMax at $0.0107. The price step and the run together cost $0.056.

If a model call fails, the error names the provider's own message, for example `deepseek-1214@high: the provider answered HTTP 502: Insufficient Balance`. That one came from DeepSeek's side and cleared within minutes.

### The wizard

```bash
model-fit start
```

It walks through 8 steps in order:

1. Checks the requirements and installs Harbor if it's missing.
2. Checks the key.
3. Lets you pick models and effort levels, showing only the levels we checked for each model.
4. Asks which setting you use now (the incumbent); the others become the alternatives.
5. Builds tasks: the demo pack, or commits from your repository.
6. Seals the decision file.
7. Prices the run against your cap.
8. Runs it after you confirm, and prints the receipt.

Your answers to the decision step, written down before anything is spent, are what the receipt judges against. That file is hashed and dated, and model-fit refuses to run from an edited copy.

### The same steps, one command at a time

Mine your repository for candidate commits (no model calls):

```bash
model-fit mine ~/code/your-repo
```

Build tasks from the commits you pick. This detects the package manager, test runner, and Node version, then probes the test command until the fix's own tests fail before the fix and pass after it. It also seals each task, which means checking that the workspace has no git history, no copy of the tests, and no line from the fix:

```bash
model-fit build ~/code/your-repo 4f2a91c 8be03d7
```

Each task needs a text that says what to fix. model-fit uses the linked GitHub issue word for word when it was opened before the fix. Otherwise it drafts one from the pull request's description and the tests, and never from the diff or the commit message. You read it and approve it, or approve your own edit:

```bash
model-fit text ~/.model-fit/tasks/your-repo/your-repo-4f2a91c
```

```bash
model-fit text ~/.model-fit/tasks/your-repo/your-repo-4f2a91c --approve ~/.model-fit/tasks/your-repo/your-repo-4f2a91c/text.proposed.md
```

Gate the tasks. The starting code has to fail and the reference fix has to pass 3 times out of 3; for the demo pack, hand-written near-miss answers also have to fail (no model calls):

```bash
model-fit gate ~/.model-fit/tasks/your-repo/your-repo-4f2a91c ~/.model-fit/tasks/your-repo/your-repo-8be03d7
```

Write the decision before any spend. Here the incumbent is DeepSeek at high effort, the alternative is your own Claude Code with Haiku at low effort, a switch needs 10 points of gain, and the cap is $1:

```bash
model-fit init --incumbent deepseek-1214@high --challengers claude-code.claude-haiku-5-5@low --tasks-dir ~/.model-fit/tasks/your-repo --tasks your-repo-4f2a91c,your-repo-8be03d7 --gain 10 --cap 1.00 --attempts 3
```

For the demo pack, use `--pack demo` and leave out `--tasks-dir` and `--tasks`. Add `--must-pass <tasks>` or `--bar <percent>` if you have them.

Price it, then run it:

```bash
model-fit price model-fit.decision.json
```

```bash
model-fit run --decision model-fit.decision.json
```

The run prints its id and the receipt. Print the receipt again at any time:

```bash
model-fit report <run-id> --receipt
```

### From Claude Code or Codex

In Claude Code, `/model-fit:setup` checks the machine, `/model-fit:compare` walks through the steps above in conversation, and `/model-fit:receipt` prints a receipt. In Codex, ask it to use the model-fit skill. The skill tells the agent to run only `model-fit` commands, ask you before pricing and before running, stay out of the hidden tests and the review page, and quote the receipt's verdict word for word. In our test sessions, Claude Code ran only `model-fit` commands (its one shell loop with `cat` was refused by its permissions), Codex ran only `model-fit` commands apart from reading the skill file with `cat`, and both quoted the verdict word for word.

Inside Codex's default sandbox, model-fit can't reach Docker, the network, or your keychain, and it can't start a sandboxed Claude Code or Codex arm, because macOS doesn't allow one sandbox inside another. In our test we started Codex with `--dangerously-bypass-approvals-and-sandbox` and told it to run only model-fit commands. Weigh that before you do the same. In Claude Code, the plugin's slash commands pre-approve `model-fit` commands only (`Bash(model-fit:*)`), and anything else still asks you.

### Claude Code and Codex arms

A `claude-code.*` or `codex.*` arm launches the official CLI you already have installed, as you, under the login it already has. model-fit never reads, copies, or stores your Claude or ChatGPT login. Each attempt runs like this:

1. model-fit copies the task's starting code into a fresh folder under `~/.model-fit/workspaces/` and installs its dependencies there.
2. It launches `claude -p` or `codex exec` in that folder, under the CLI's own sandbox and permission flags: it can write only inside the folder, and read only the folder plus the system and Node toolchain folders its commands need. Claude Code gets only Bash, Read, Edit, Write, Glob, and Grep, with no web tools, no memory, no MCP servers, and none of your settings. Codex runs ephemeral, ignores your config, has web search off, and can reach only localhost.
3. model-fit takes the change the CLI left as a patch and deletes the folder.
4. It applies the patch to the same container every other arm is graded in, and grades it with the same tests.

In our probes, reads of the home folder, the hidden tests, and `~/.ssh` were refused, and so was the external network. Any read outside the folder that shows up in a transcript flags the attempt for review.

The receipt shows the tokens and time each CLI reports, and its cost column reads "cost unknown (subscription)". Claude Code's own `total_cost_usd` figure is stored beside the row as the CLI's estimate and is never used as the cost. The effort level is recorded as the level sent, not as one the CLI confirmed it ran at.

**The vendors' terms.** We read them on 2026-12-17, and neither vendor names this exact case: a script on your own machine that launches the unmodified official CLI under your own login. What they do say:

- Anthropic's [Claude Code legal page](https://code.claude.com/docs/en/legal-and-compliance) says it does not "prevent an end user from signing in to the unmodified Claude Code binary with their own Claude subscription", and that Pro, Max, and Ultra usage limits "assume ordinary, individual usage of Claude Code and the Agent SDK." Anthropic's [consumer terms](https://www.anthropic.com/legal/consumer-terms) (effective Oct 8, 2025) bar access "through automated or non-human means, whether through a bot, script, or otherwise" except through an API key or where Anthropic explicitly permits it.
- OpenAI's [Codex non-interactive page](https://developers.openai.com/codex/noninteractive) documents `codex exec` for scripts and CI. It says `codex exec` reuses your saved sign-in by default, and it recommends API keys as the default for automation. OpenAI's [Terms of Use](https://openai.com/policies/row-terms-of-use/) (effective Jan 1, 2026) bar sharing your credentials and getting around rate limits.

Decide for yourself whether your use fits. OpenRouter arms are billed to your OpenRouter API key and never touch a Claude or ChatGPT subscription, so the question doesn't come up for them, and Claude and GPT models are on OpenRouter too.

## Evidence

Everything a run produces stays in `~/.model-fit/runs/<run-id>/`:

| File | What it holds |
|---|---|
| `manifest.json` | the command, arm configs, task hashes, pinned versions, image digests, host CLI versions, and the key usage before the run |
| `results.jsonl` | one row per attempt: class, tests passed, tokens, cost billed and computed, the served provider and model, and review flags |
| `errors.jsonl` | attempts that failed to run (infrastructure or grader errors). They are rerun, and their count is shown separately from the solve rate |
| `manifest_final.json` | the spend from the rows against the change in your OpenRouter key's usage, and the key leak check |
| `receipt.json` | the verdicts, per-task cells (fixed, unchanged, regression, still failing), and the pins that make the receipt stale when they change |
| `jobs/`, `host/` | Harbor's trial folders and the Claude Code or Codex transcripts and patches |

A run is reconciled when the spend from its rows matches the change in your key's usage. On the pathe run above it did, to the cent ($0.062558 both ways). `model-fit report <run-id>` prints the full summary.

The review is optional. The automatic checks (the gate) run on every task either way:

```bash
model-fit review <run-id> --open
```

That builds one self-contained page in the run folder that loads nothing from the network, and opens it. Tasks that decided the result come first, because a broken test there can manufacture a winner. Then come tasks nobody solved, then tasks with review flags. Label each task fair (P) or broken (F), add a note, and export the labels. Then store them:

```bash
model-fit review <run-id> --labels ~/Downloads/labels-<run-id>.json
```

Reviews are kept by the task's content, so a rerun on the same tasks needs no new review, and an edited task counts as unreviewed again. The receipt's `Review:` line always says what wasn't reviewed. A task you mark broken still counts in the verdict: to drop it, write a new decision file without it and run again.

The test suite runs from the repository with the system Python and no extra packages:

```bash
for t in tests/test_*.py; do python3 -I "$t"; done
```

Each test file prints what it checked and that it passed. The expected values were worked out by hand, and each test was seen failing on a planted break before it was trusted.

## Cleanup

Remove the key from the keychain:

```bash
model-fit auth --delete
```

Remove the tool, and Harbor if you installed it only for this:

```bash
uv tool uninstall model-fit
```

```bash
uv tool uninstall harbor
```

Remove tasks, runs, reviews, and fetched price sheets:

```bash
rm -rf ~/.model-fit
```

Remove the probe images the task builder leaves in Docker:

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

- **Host and container toolchains differ.** Claude Code and Codex arms work on your Mac with your Node (25.8.1 in our tests), and grading uses the container's Node 24.23.0. A fix that depends on the Node version could pass where it ran and fail where it's graded.
- **Claude Code's built-in plugins can't be turned off** in headless mode. model-fit records which ones were loaded in each attempt's transcript.
- **The demo pack is easy.** In our own run, 433 of 450 attempts on its 10 tasks were solved (96.2%), so use it to see how model-fit works, and use your own repository's tasks to compare models. Every demo task carries a canary string (`7c1e2a90-5b3d-4f8e-9a61-model-fit-web`) so leaks into training data can be spotted later.
- **Small runs can't rank.** At 2 tasks and 1 attempt per arm the threshold is 99 points, so only one arm solving both tasks while the other solves neither can produce "keep" or "switch".
- **macOS on Apple silicon, JavaScript and TypeScript, and OpenRouter, Claude Code, and Codex** are the only setups tested so far.

## License

MIT, copyright 2026 Adham Khaled. See [LICENSE](LICENSE).
