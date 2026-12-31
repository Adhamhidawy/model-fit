# model-fit

I built model-fit to answer a question leaderboards couldn't answer for me: on my own code, which model and effort level is enough?

It takes real bug fixes from a repository's history and has each model make them again. The tests that came with the real fix check every answer. At the end I see what each model solved, what it cost, and how long it took, and I make the choice myself.

This is the end of my latest run, on five bug fixes from [Hono](https://github.com/honojs/hono), a web framework:

![model-fit results in my terminal: DeepSeek V4.1 Flash, Haiku 5.5, and Opus 5.6 each solved 15 of 15 attempts on Hono, at an estimated cost of $0.21, $1.72, and $5.39](docs/images/hono-results.png)

<details>
<summary>The same output as text</summary>

```
hono: 5 tasks, 3 attempts each

  model                                 solved     est. cost   per solve   time
  DeepSeek V4.1 Flash, max (OpenCode)   15 of 15   $0.21       $0.01       53 s
  Haiku 5.5, max (Claude Code)          15 of 15   $1.72       $0.11       7.6 min
  Opus 5.6, medium (Claude Code)        15 of 15   $5.39       $0.36       44 s

Every model solved every task, so this run can't tell them apart on quality.
Costs are estimates at public list prices. Your plans bill differently.
```

</details>

I ran it from OpenCode. It also runs inside Claude Code, Codex, and Antigravity, and it has a small chat of its own if you'd rather not use any of them. I've tested it in the terminal version of all four tools and in Claude's desktop app. The other desktop apps read the same plugin folders, but I haven't tested them yet.

## Let your agent set it up

You need a Mac with Apple silicon (the only kind I've tested), [Docker Desktop](https://docs.docker.com/desktop/setup/install/mac-install/) running, and a JavaScript or TypeScript repository with vitest or jest tests. An OpenRouter key is optional.

**Only use it on repositories you trust.** To test your own tools' models, model-fit installs old versions of the project on your Mac, and their install scripts run as you.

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

## My run on Hono

I started by picking five fixes. model-fit turned two of them down because their tests didn't work in its setup, so I swapped in two others. The final five were merged between December 24 and 30, 2026, less than a week before I ran them.

I compared three models and gave each one three attempts per fix. That made 45 attempts on my own Claude Code and OpenCode plans, and the whole run took just under two hours.

All 45 attempts passed, so on quality it was a tie. I don't read that as proof that the three models are equal, because fixes this small may be too easy to separate them.

The cost was far apart. At list prices, Opus 5.6 came to $5.39 and DeepSeek V4.1 Flash to $0.21 for the same work, about 25 times less. My plans don't bill per attempt, so these are estimates.

Haiku 5.5 at max effort was the slow one. A typical attempt took it 7.6 minutes, while the other two stayed under a minute.

### When the models don't agree

In an earlier run, I took two fixes from [pathe](https://github.com/unjs/pathe), a path library, with one attempt each. Opus 5.5 at high effort failed one that DeepSeek V4.1 Flash 1214 at max solved.

Then I looked at why. For Opus, 2 of the 379 tests failed, both over the exact format of a Windows network path, and the task's description never said which format the tests expected. So I don't count that one against Opus. It was a weak spot in the task, and model-fit now asks for exact values and formats when a description is written.

<details>
<summary>See the pathe results</summary>

```
pathe: 2 tasks, 1 attempt each

  model                                        solved   cost    per solve   time
  Opus 5.5, high (OpenRouter)                  1 of 2   $0.50   $0.50       1.5 min
  DeepSeek V4.1 Flash 1214, max (OpenRouter)   2 of 2   $0.07   $0.04       3.7 min

The models differed on 1 of 2 tasks. That's a small sample: luck, or which tasks were picked, can cause a gap like this. More tasks would tell you more than more attempts.

Tasks where they differed
  task             Opus 5.5, high (OpenRouter)   DeepSeek V4.1 Flash 1214, max (OpenRouter)
  pathe-b52fcacc   failed                        solved

A broken test can cause a gap like this. To check that task's tests: model-fit review run-20261221-135825 --open

More: model-fit results run-20261221-135825 --details
```

</details>

I wouldn't pick a model from that run anyway. Two tasks are a tiny sample, and model-fit says so under the table.

It also names the tasks where the models differed, because an unfair task can hand one of them a fake win. You can open those on a local review page and decide for yourself.

## How it works

1. **Pick your models.** You can mix the models in your own tools (your Claude Code, Codex, OpenCode, or Antigravity login) and models on [OpenRouter](https://openrouter.ai).
2. **Pick your tasks.** model-fit reads your repository's history and suggests recent commits that changed both code and tests. Each one becomes a task: the code as it was before the fix, a short description of the bug, and the fix's tests kept hidden.
3. **Check the tests first.** Before any model runs, the old code has to fail those tests and the real fix has to pass them. That's the step that turned down two of my Hono picks.
4. **See the price.** For models billed to your OpenRouter key: one short trial run each, then an estimate against your spending cap. The trial counts toward the cap too. Your own tools' models use your plans, so there's nothing to price. Nothing big runs until you say yes.
5. **Run and read.** Every attempt runs in its own clean copy of the code and is graded in a Docker container. You get the results table.

**Where your code goes:** to the companies behind the models you pick, the same as when you code with those models. Each attempt sends them parts of your repository. OpenRouter models get it through OpenRouter. Pick only models you're allowed to share the code with.

The AI tool you run model-fit from also sees the new tests while it writes a task's description. If you use the built-in chat, or ask for a draft with `model-fit text --draft`, DeepSeek gets that material through OpenRouter. A saved OpenRouter key alone sends nothing.

I don't collect anything: model-fit has no tracking, and it turns off the usage statistics Harbor would normally send.

I also built in a demo pack of 10 small tasks. It's a quick way to see how model-fit works. For real answers, use your own repository.

## Install

Besides Docker Desktop, you need git and [uv](https://docs.astral.sh/uv/getting-started/installation/).

If you don't have uv yet:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Then install the `model-fit` command straight from GitHub. You don't need to clone anything:

```bash
uv tool install git+https://github.com/Adhamhidawy/model-fit.git
```

model-fit runs and grades tasks with [Harbor](https://docs.harborframework.com/), so install that too, in the version I tested with:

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

I'd make a key just for this and give it a [credit limit](https://openrouter.ai/settings/keys). It's the safest cap on what any run can spend.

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

**OpenCode** plugins are JavaScript, and model-fit's isn't, so use `model-fit install --tool opencode`. It adds the same skill and commands.

The plugin runs the `model-fit` command for you. If you add the plugin first and the command is missing, your tool shows you the install line and asks before running it.

## Use it in your AI tool

Start a new session in your tool and type:

| Tool | Start with |
|---|---|
| Claude Code | `/model-fit-setup` (`/model-fit:model-fit-setup` if you added the plugin from GitHub) |
| Codex | `$model-fit-setup` |
| OpenCode | `/model-fit-setup` |
| Antigravity | `/model-fit-setup` |

It explains what model-fit does, checks your setup, and lists every model you can compare. From there, `model-fit-compare` walks you through a comparison, and `model-fit-results` shows a run's results again. You can also ask in your own words: "use model-fit to compare two models on my repo".

The model lists are live: your tools report their own models, and OpenRouter's newest come from its public list. If your Claude Code, Codex, or Antigravity is too old to know its maker's newest model, model-fit tells you to update it.

You pick the models, the tasks, the number of attempts, and the spending cap (only needed for OpenRouter models). I wrote the plugin to ask you before pricing and before running. In Claude Code, only model-fit's free, read-only commands run without a permission prompt.

model-fit needs Docker and its own folder, so its commands can't run inside a sandbox. When Codex or Antigravity asks to run one outside its sandbox, approve that one command. Don't turn the sandbox off for the whole session. [Setups](docs/setups.md#driving-model-fit-from-each-tool) has the details for each tool.

**Use a small model to drive it.** The work is light: running commands and showing you the output. In my Hono run, DeepSeek V4.1 Flash 1214 did it, which is the small line at the bottom of the screenshot. The models you compare are set separately.

## Or use the chat

If you'd rather not use another tool, run model-fit with no command:

```bash
model-fit
```

It opens a chat in your terminal where a cheap model (DeepSeek V4.1 Flash 1214, through your OpenRouter key) runs model-fit for you. Answer in your own words. Free steps run on their own; anything that spends money, saves an approval, or isn't a plain model-fit command waits for you to press Enter. The chat itself stops at 50 cents.

## How I built it

My first question was when extra thinking stops helping. It turned into a bigger one: for a given task, which model and effort level gives reliable results at a cost and speed I can accept? So I read how people evaluate coding agents and built the smallest thing that could answer that honestly. Four sources shaped it most:

- **[Evals for AI Engineers](https://oreil.ly/evals-for-ai-eng)** by Shreya Shankar and Hamel Husain. Their advice to start from real tasks in your own work, keep the set small and honest, and read the failures is why model-fit builds tasks from your repository and points you at the tasks where models disagreed.
- **[SWE-bench](https://github.com/SWE-bench/SWE-bench).** Its idea of turning real GitHub fixes and their tests into tasks, where the test fails before the fix and passes after it, is the core of how model-fit builds tasks.
- **[Harbor](https://docs.harborframework.com/) and [mini-swe-agent](https://mini-swe-agent.com).** Harbor, from the team behind Terminal-Bench, runs and grades each task in its own container. mini-swe-agent is the small agent that runs OpenRouter models, and the chat runs inside it.
- **Anthropic's [Demystifying evals for AI agents](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents).** It argues for code-based graders wherever possible and tasks that two experts would grade the same way. model-fit grades with the fix's own tests and checks them before any model runs.

### What my own runs changed

The run that changed model-fit the most was on [ufo](https://github.com/unjs/ufo), a URL library. The three models solved every task, and nearly everything I learned was about my own tool:

- **It failed good work.** 5 of the 27 attempts were marked as failed even though their code passed every test, because the model had also edited a test file. model-fit puts the original tests back before grading, so those attempts now count as solved, with a note.
- **It called a paid model "free".** My OpenCode plan covered the model, so OpenCode reported $0. Now you get an estimate at list price.
- **It listed old models.** I had written the OpenRouter list by hand, and within two weeks it was missing new releases. All the lists are live now.
- **It printed too much.** I cut the results down to one table and the few lines that change how you read it. The rest is behind `--details`.

## Learn more

- [Every command, step by step](docs/commands.md), including a demo-pack quick start
- [The models you can compare and how each runs](docs/setups.md), with isolation and the vendors' terms
- [What it costs](docs/costs.md), and how subscription estimates work
- [Reading the results](docs/results.md), the review page, and what each run saves
- [Known limits](docs/limits.md)

## Update it

```bash
uv tool upgrade model-fit
```

```bash
model-fit install
```

The second line refreshes the plugin in your AI tools. If you added the plugin from GitHub instead, [update it from the tool](docs/setups.md#updating-the-plugin).

## Report a problem

Open an [issue](https://github.com/Adhamhidawy/model-fit/issues) with the output of `model-fit --version`, the step that failed, and the error. Run folders and review pages contain your code and tests, so don't attach them if the repository is private.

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
