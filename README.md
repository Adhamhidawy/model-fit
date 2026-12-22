# model-fit

Is a cheaper model, or a lower effort level, good enough for your code? model-fit finds out by testing models on your own repository.

It turns real bug fixes from your project's history into tasks, has each model make the fix again, and checks every answer with the tests that came with the real fix. Then it shows you each model's solves, cost, time, and tokens side by side, and leaves the choice to you.

It runs inside the AI tool you already use (Claude Code, Codex, OpenCode, or Antigravity, in the terminal or the desktop app), or in its own small chat.

## Let your agent set it up

Paste this into Claude Code, Codex, OpenCode, or Antigravity:

```text
Set up model-fit for me: https://github.com/Adhamhidawy/model-fit

1. Run: uv tool install git+https://github.com/Adhamhidawy/model-fit.git
   Then run: uv tool install harbor==0.28.0
   (If uv is missing, ask me before installing it: https://docs.astral.sh/uv/)
2. Run: model-fit install
   This adds the plugin to every AI tool on this Mac. If the command isn't found, use ~/.local/bin/model-fit.
3. Run: model-fit doctor
   Explain anything marked FAIL or WARN in plain words.

Then tell me to start a new session and type /model-fit-setup ($model-fit-setup in Codex). Don't start a comparison yet.
```

Prefer to do it yourself? See [Install](#install).

## How it works

1. **Pick your models.** Any mix of the models in your own tools (your Claude Code, Codex, OpenCode, or Antigravity login) and models on [OpenRouter](https://openrouter.ai).
2. **Pick your tasks.** model-fit reads your repository's history and suggests recent commits that changed both code and tests. Each one becomes a task: the code as it was before the fix, a short description of the bug, and the fix's tests kept hidden.
3. **Check the tests first.** Before any model runs, model-fit makes sure the old code fails those tests and the real fix passes them, so a task can't be broken from the start.
4. **See the price.** One short trial run per paid model, then an estimate against your spending cap. Nothing big runs until you say yes.
5. **Run and read.** Every attempt runs in its own clean copy of the code and is graded in a Docker container. You get the results table.

**Where your code goes:** to the companies behind the models you pick, the same as when you code with those models. Each attempt sends them parts of your repository. OpenRouter models get it through OpenRouter. Pick only models you're allowed to share the code with. model-fit itself collects nothing.

There's also a 10-task demo pack built in. It's a quick way to see how model-fit works; for real answers, use your own repository.

## What you get

A real run on [pathe](https://github.com/unjs/pathe), an open-source path library, comparing Claude Opus 5.5 at high effort with DeepSeek V4.1 Flash 1214 at max effort, 2 tasks and 1 attempt each:

```
Results for run run-20261221-135825 (2026-12-21)
2 tasks, 1 attempt per task, 2 models

  model               solved   cost      per solve   median time   calls
  opus-5.5@high       1 of 2   $0.5014   $0.5014     1.5 min       19
  deepseek-1214@max   2 of 2   $0.0725   $0.0363     3.7 min       67

Tokens
  model               input    cached   output   reasoning
  opus-5.5@high       260.7k   220.9k   12.9k    4.8k
  deepseek-1214@max   3.30M    3.21M    81.6k    65.8k

Per task
  task             opus-5.5@high   deepseek-1214@max
  pathe-14928279   solved          solved
  pathe-b52fcacc   failed          solved

With 2 attempts per model, a gap under 99 points in solve rate could be luck.

OpenRouter spend matched the change in your key's usage.

Review: 0 of 2 tasks reviewed; the 1 task where the models disagreed was not: pathe-b52fcacc.
  Review them with: model-fit review run-20261221-135825
```

A few things to notice:

- Opus failed one task: 2 of its 379 tests failed, both about how a Windows network path should come out. DeepSeek passed it.
- The luck line is why that one task doesn't prove much. With so few attempts, a gap has to be huge before it's more than chance. More tasks and attempts shrink that bar: 20 tasks at 3 attempts each bring it down to about 18 points.
- The last line points at the task where the models disagreed. A broken test there could hand one model a fake win, so you can look it over on a local review page.
- Cost per solve counts every attempt, so Opus's $0.5014 includes the attempt it failed. For your own subscription tools, model-fit shows an estimate at the vendor's list price, since your plan bills differently.

<details>
<summary>The same two models on the demo pack</summary>

```
Results for run run-20261221-134327 (2026-12-21)
2 tasks, 1 attempt per task, 2 models

  model               solved   cost      per solve   median time   calls
  opus-5.5@high       2 of 2   $0.4313   $0.2156     55 s          18
  deepseek-1214@max   2 of 2   $0.0230   $0.0115     65 s          27

Tokens
  model               input    cached   output   reasoning
  opus-5.5@high       256.2k   214.4k   9.0k     1.0k
  deepseek-1214@max   546.7k   494.3k   22.8k    13.7k

Per task
  task                      opus-5.5@high   deepseek-1214@max
  web-02-yearly-numbering   solved          solved
  web-04-overdue-fields     solved          solved

With 2 attempts per model, a gap under 99 points in solve rate could be luck.

OpenRouter spend matched the change in your key's usage.

Review: the 2 tasks come from a model-fit pack, approved with the pack.
```

Both solved both tasks, and DeepSeek cost about 19 times less per solve.

</details>

## Install

You need a Mac with Apple silicon (the only setup tested so far), [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/) running, git, and [uv](https://docs.astral.sh/uv/getting-started/installation/). Your repository needs JavaScript or TypeScript tests run by vitest or jest.

If you don't have uv yet:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then install the `model-fit` command straight from GitHub. You don't need to clone anything:

```bash
uv tool install git+https://github.com/Adhamhidawy/model-fit.git
```

model-fit runs and grades tasks with [Harbor](https://docs.harborframework.com/), so install that too, in the version model-fit was tested with:

```bash
uv tool install harbor==0.28.0
```

Then check your setup:

```bash
model-fit doctor
```

It lists each tool it found and how many models you can compare in it. If a line says FAIL, it tells you the fix. If your shell says `command not found: model-fit`, run `uv tool update-shell` and open a new terminal window.

An OpenRouter key is optional. Your own tools' models work without one. To also compare OpenRouter models, store a key in your Mac's keychain (it asks with a hidden prompt):

```bash
model-fit auth
```

Use a key made just for this, with a [credit limit](https://openrouter.ai/settings/keys). It's the safest cap on what any run can spend.

## Add the plugin to your AI tools

The quickest way is one command. It finds Claude Code, Codex, OpenCode, and Antigravity on your Mac and adds model-fit to each one:

```bash
model-fit install
```

For just one tool, name it (`claude-code`, `codex`, `opencode`, or `agy`):

```bash
model-fit install --tool codex
```

### Or add it from the tool itself

Three of the tools can add the plugin straight from GitHub with their own commands. Use this or `model-fit install`, so the plugin doesn't show up twice.

**Claude Code**

```bash
claude plugin marketplace add Adhamhidawy/model-fit
```

```bash
claude plugin install model-fit@model-fit
```

**Codex**

```bash
codex plugin marketplace add Adhamhidawy/model-fit
```

```bash
codex plugin add model-fit@model-fit
```

**Antigravity**

```bash
agy plugin install https://github.com/Adhamhidawy/model-fit/tree/main/plugin
```

**OpenCode** only accepts JavaScript packages as plugins, so use `model-fit install --tool opencode`.

The plugin runs the `model-fit` command for you. If you add the plugin first and the command is missing, your tool shows you the install line and asks before running it.

## Use it in your AI tool

Start a new session in your tool, in the terminal or the desktop app, and type:

| Tool | Start with |
|---|---|
| Claude Code | `/model-fit-setup` (`/model-fit:model-fit-setup` if you added the plugin from GitHub) |
| Codex | `$model-fit-setup` |
| OpenCode | `/model-fit-setup` |
| Antigravity | `/model-fit-setup` |

It explains what model-fit does, checks your setup, and lists every model you can compare. From there, `model-fit-compare` walks you through a comparison, and `model-fit-results` shows a run's results again. You can also ask in your own words: "use model-fit to compare two models on my repo".

You pick the models, the tasks, the number of attempts, and the spending cap. The tool is told to ask you before pricing and before running. In Claude Code, only model-fit's free, read-only commands run without a permission prompt.

model-fit needs Docker and its own folder, so if your tool runs commands in a sandbox (Codex and Antigravity do), let model-fit's commands run outside it. [Setups](docs/setups.md#driving-model-fit-from-each-tool) has the details for each tool.

**Use a small model for this.** Driving model-fit is light work: running commands and showing you the output. A small, cheap model at low effort is plenty. The models you compare are set separately.

## Or use the chat

If you'd rather not use another tool, run model-fit with no command:

```bash
model-fit
```

It opens a chat in your terminal where a cheap model (DeepSeek V4.1 Flash 1214, through your OpenRouter key) runs model-fit for you. Answer in your own words. Free steps run on their own; anything that spends money, saves an approval, or isn't a plain model-fit command waits for you to press Enter. The chat itself stops at 50 cents.

## How I built it

I wanted to know when a cheaper model is enough for real work, and public leaderboards couldn't tell me that for my own code. So I dug into how people evaluate coding agents and built the smallest thing that could answer it honestly. Four sources shaped it most:

- **[Evals for AI Engineers](https://oreil.ly/evals-for-ai-eng)** by Shreya Shankar and Hamel Husain. Their advice to start from real tasks in your own work, keep the set small and honest, and read the failures is why model-fit builds tasks from your repository and points you at the tasks where models disagreed.
- **[SWE-bench](https://github.com/SWE-bench/SWE-bench).** Its idea of turning real GitHub fixes and their tests into tasks, where the test fails before the fix and passes after it, is the core of how model-fit builds tasks.
- **[Harbor](https://docs.harborframework.com/) and [mini-swe-agent](https://mini-swe-agent.com).** Harbor, from the team behind Terminal-Bench, runs and grades each task in its own container. mini-swe-agent is the small agent that runs OpenRouter models, and the chat runs inside it.
- **Anthropic's [Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents).** It argues for code-based graders wherever possible and tasks that two experts would grade the same way. model-fit grades with the fix's own tests and checks them before any model runs.

## Learn more

- [Every command, step by step](docs/commands.md), including a demo-pack quick start
- [The models you can compare and how each runs](docs/setups.md), with isolation and the vendors' terms
- [What it costs](docs/costs.md), and how subscription estimates work
- [Reading the results](docs/results.md), the review page, and what each run saves
- [Known limits](docs/limits.md)

## Remove it

```bash
model-fit uninstall
```

```bash
uv tool uninstall model-fit harbor
```

```bash
rm -rf ~/.model-fit
```

The first removes what `model-fit install` added to your tools, the second removes the command and Harbor (leave out `harbor` if you use it for something else), and the third removes tasks, runs, and saved results. To remove your OpenRouter key from the keychain, run `model-fit auth --delete` before uninstalling. If you added the plugin from the tool itself, remove it there too, for example with `claude plugin uninstall model-fit@model-fit`.

## License

MIT, copyright 2026 Adham Khaled. See [LICENSE](LICENSE).
