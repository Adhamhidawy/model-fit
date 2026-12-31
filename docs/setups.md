# The models you can compare, and how each runs

## Names

| Where the model runs | Name | Example |
|---|---|---|
| Your own Claude Code | `claude-code.<model>@<effort>` | `claude-code.claude-haiku-5-5@low` |
| Your own Codex | `codex.<model>@<effort>` | `codex.gpt-6-luna@low` |
| Your own OpenCode | `opencode.<provider/model>@<variant>` or `@default` | `opencode.opencode-go/glm-5.4@default` |
| Your own Antigravity | `agy.<model-id>@default` (the id carries the effort) | `agy.gemini-4-neon-high@default` |
| OpenRouter | `or.<id>@<effort>` or `@default` | `or.anthropic/claude-opus-5.6@high` |

`model-fit models` lists what you can use, and every list is live:

- **Your own tools** report their models themselves, with no prompt sent and nothing spent. A tool only knows the models its own version came with. If its maker has released a newer one, model-fit says so and tells you to update the tool. The list is read again as soon as a tool is updated.
- **OpenRouter** publishes every model with its release date, price, and effort levels. model-fit shows the newest of each family from labs that release coding models often, and `model-fit models <word>` searches all of them.

OpenCode's effort variants aren't listed reliably, so model-fit accepts the variant you name, and OpenCode decides what to do with one it doesn't know when the run starts.

For OpenRouter models, model-fit sends the exact dated version and uses the endpoint run by the model's own maker when there is one, because other hosts can serve a lower-precision copy. When there isn't one, OpenRouter picks the provider for each call, so it can change during a run. model-fit never picks a "contributor" endpoint by itself: those are cheaper because the provider may use what you send to improve its models. A model with "contributor" in its own name works the same way, in OpenCode too. To keep every OpenRouter call away from providers that train on prompts, turn that off in [your OpenRouter privacy settings](https://openrouter.ai/settings/privacy). Effort levels are the ones OpenRouter lists; two levels can still behave alike on some models. model-fit refuses an unlisted effort and a floating "latest" alias, so you always know what ran.

Ten models also have short names, such as `deepseek-1214@high`, from when I checked their effort levels by hand in December 2026. Those still work.

## Driving model-fit from each tool

model-fit itself needs Docker, the network, and its own folder (`~/.model-fit`), so the tool driving it has to let model-fit's commands run outside any sandbox:

- **Claude Code:** the model-fit commands pre-approve only `model-fit doctor`, `models`, `mine`, and `results`, which are free and change nothing in your project. Everything else asks you, including pricing and running.
- **Codex:** its sandbox blocks model-fit, so Codex asks before it runs a model-fit command outside it. Approve those one at a time. To skip the question for the free commands only, put this in `~/.codex/rules/default.rules` ([Codex's docs on rules](https://learn.chatgpt.com/codex/agent-configuration/rules)):

  ```python
  prefix_rule(pattern = ["model-fit", ["doctor", "models", "mine", "results"]], decision = "allow")
  ```

  `model-fit price` and `model-fit run` don't match it, so they still ask. I don't recommend starting Codex with its sandbox and approvals turned off.
- **OpenCode:** it has no sandbox, and its default permissions allow shell commands, so it won't show a prompt before a paid run. model-fit's skill tells it to ask you first, and the plan's cap is the hard limit on OpenRouter spending.
- **Antigravity:** its terminal sandbox blocks model-fit too. When it asks to run a command outside the sandbox, approve that one command. To skip the question for free commands, allow them by name in its [permissions](https://antigravity.google/docs/permissions/), for example `command(model-fit doctor)` and `command(model-fit results)`.

If your tool can't run a command at all, run it in a normal terminal window and paste the output back.

## Updating the plugin

`uv tool upgrade model-fit` updates the command, and `model-fit install` refreshes the plugin it added to your tools. If you added the plugin from GitHub instead:

- **Claude Code:** `claude plugin marketplace update model-fit`, then `claude plugin update model-fit@model-fit`
- **Codex:** `codex plugin marketplace upgrade`, then `codex plugin add model-fit@model-fit`
- **Antigravity:** run the same `agy plugin install` line again

`model-fit install` never replaces a file it didn't write. It does replace its own files, so keep your changes somewhere else.

Tasks you built with an older version keep that version's grader. Build and gate them again after an update that changes grading; the [release notes](https://github.com/Adhamhidawy/model-fit/releases) say when.

## How your own tools' models run

model-fit launches the official tool you already have installed, as you, under the login it already has. It never reads, copies, or stores your logins. Each attempt:

1. copies the task's old code into a fresh folder (under `~/.model-fit/workspaces/`, or your Mac's temporary folder for OpenCode) and installs its dependencies there;
2. runs the tool headless in that folder (`claude -p`, `codex exec`, `opencode run`, or `agy -p`) with settings that keep it to the folder;
3. saves the change it made as a patch and deletes the folder;
4. grades the patch in the same Docker container, with the same tests, as every other model.

**Only use repositories you trust.** Step 1 runs the repository's own install (`npm ci`, `pnpm install`, or `yarn install`) on your Mac, outside any sandbox, with the packages that old commit asked for. Install scripts in the repository or its packages run as you, just like when you install the project yourself.

Keys and tokens set in your terminal are kept out of both the install and the agent: any variable whose name looks like a key, token, secret, or password. Two exceptions: installs keep `NPM_TOKEN` and `NODE_AUTH_TOKEN` (for private packages), and Claude Code keeps its own login token. So sign in to each tool with its own login; a tool that relies on a key in an environment variable won't find it here.

How tightly each tool can be held to the folder differs:

| Tool | How it's held to the workspace | What my probes showed |
|---|---|---|
| Claude Code | Its OS sandbox plus workspace-only permissions; only Bash, Read, Edit, Write, Glob, and Grep; no web tools, memory, MCP servers, or your settings | Reads of the home folder, the hidden tests, and `~/.ssh` refused; no outside network |
| Codex | An ephemeral session that ignores your config, a workspace-write permission profile, web search off, localhost-only network | The same refusals |
| OpenCode | A private server with an empty config folder, deny rules for outside folders, web, MCP, subagents, and shell commands that name home folders, URLs, or download tools | Outside reads and `curl` refused after the rules; it has **no OS sandbox** for its shell, so the rules match command text, and a command written another way can get past them. Treat it as not isolated |
| Antigravity | Its terminal sandbox (no network), workspace-only file access, URL and MCP access denied | Outside reads and `curl` refused; **its web search can't be turned off**, and your own Antigravity rules and skills still load |

Any read outside the folder that shows up in a transcript, any command that reaches for the network, and any web or browser tool use flags the attempt for review. Results say which models ran less isolated.

## How OpenRouter models run

mini-swe-agent runs each OpenRouter model inside the task's Docker container, through your OpenRouter key.

While an attempt runs, the key is in that container and in the command that starts the agent. Another program on your Mac could read it from the process list, and a model that went looking for it inside the container could probably find it. The container can only reach `openrouter.ai`. A key with a credit limit keeps the risk small.

Inside each container model-fit pins Node 24.23.0, uv 0.13.13, mini-swe-agent 2.4.6, litellm 1.114.0, orjson 3.13.0, and fastapi 0.168.1, with uv's `--exclude-newer 2026-12-18T00:00:00Z` so nothing they pull in drifts. Each run's manifest records the Docker base-image digests.

Harbor normally sends its makers anonymous usage statistics (model names, token counts, cost, and timing; no code). model-fit turns that off. To allow it, set `HARBOR_TELEMETRY=1`.

## The vendors' terms

I read Anthropic's and OpenAI's terms on 2026-12-17. Neither talks about this exact case: a script on your own machine that runs the unmodified official tool under your own login.

- Anthropic's [Claude Code legal page](https://code.claude.com/docs/en/legal-and-compliance) says it does not "prevent an end user from signing in to the unmodified Claude Code binary with their own Claude subscription", and that Pro, Max, and Ultra usage limits "assume ordinary, individual usage of Claude Code and the Agent SDK." Anthropic's [consumer terms](https://www.anthropic.com/legal/consumer-terms) (effective Oct 8, 2025) bar access "through automated or non-human means, whether through a bot, script, or otherwise", unless it's through an API key or Anthropic explicitly allows it.
- OpenAI's [Codex non-interactive page](https://developers.openai.com/codex/noninteractive) documents `codex exec` for scripts and CI. It says `codex exec` reuses your saved sign-in by default, and it recommends API keys as the default for automation. OpenAI's [Terms of Use](https://openai.com/policies/row-terms-of-use/) (effective Jan 1, 2026) bar sharing your account credentials and getting around rate limits.

I haven't reviewed OpenCode's or Antigravity's terms for this use yet. Decide for yourself whether your use fits. OpenRouter models are billed to your OpenRouter key and never touch a subscription, so the question doesn't come up for them.
