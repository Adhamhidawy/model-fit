# The models you can compare, and how each runs

## Names

| Where the model runs | Name | Example |
|---|---|---|
| Your own Claude Code | `claude-code.<model>@<effort>` | `claude-code.claude-haiku-5-5@low` |
| Your own Codex | `codex.<model>@<effort>` | `codex.gpt-6-luna@low` |
| Your own OpenCode | `opencode.<provider/model>@<variant>` or `@default` | `opencode.opencode-go/glm-5.4@default` |
| Your own Antigravity | `agy.<model-id>@default` (the id carries the effort) | `agy.gemini-4-neon-high@default` |
| OpenRouter, curated | `<key>@<effort>` | `deepseek-1214@high` |
| OpenRouter, any other model | `or.<id>@default` | `or.qwen/qwen3.8-max@default` |

`model-fit models` lists what you can use. It asks each installed tool for its own list, with no prompt sent and nothing spent: Claude Code and Codex report each model with its effort levels, OpenCode and Antigravity report their model ids. OpenCode's effort variants aren't listed reliably, so model-fit accepts the variant you name and OpenCode itself refuses an unknown one at the price step.

The 10 curated OpenRouter models are each pinned to their maker's own endpoint, with the effort levels I checked and the date I checked them. model-fit refuses an unlisted effort and a floating "latest" alias, so you always know what ran.

## Driving model-fit from each tool

model-fit itself needs Docker, the network, and its own folder (`~/.model-fit`), so the tool driving it has to let model-fit's commands run outside any sandbox:

- **Claude Code:** the model-fit commands pre-approve `model-fit` commands only; anything else still asks you.
- **Codex:** its default sandbox blocks model-fit. In my tests I started Codex with `--dangerously-bypass-approvals-and-sandbox` and asked it to run only model-fit commands; weigh that before you do the same.
- **OpenCode:** it has no sandbox, and its default permissions allow shell commands.
- **Antigravity:** allow `command(model-fit*)` in its permissions. In my test it first ran model-fit inside its terminal sandbox, which failed, then reran it outside the sandbox, which worked.

## How your own tools' models run

model-fit launches the official tool you already have installed, as you, under the login it already has. It never reads, copies, or stores your logins. Each attempt:

1. copies the task's old code into a fresh folder under `~/.model-fit/workspaces/` and installs its dependencies there;
2. runs the tool headless in that folder (`claude -p`, `codex exec`, `opencode run`, or `agy -p`) with settings that keep it to the folder;
3. saves the change it made as a patch and deletes the folder;
4. grades the patch in the same Docker container, with the same tests, as every other model.

How tightly each tool can be held to the folder differs:

| Tool | How it's held to the workspace | What my probes showed |
|---|---|---|
| Claude Code | Its OS sandbox plus workspace-only permissions; only Bash, Read, Edit, Write, Glob, and Grep; no web tools, memory, MCP servers, or your settings | Reads of the home folder, the hidden tests, and `~/.ssh` refused; no outside network |
| Codex | An ephemeral session that ignores your config, a workspace-write permission profile, web search off, localhost-only network | The same refusals |
| OpenCode | A private server with an empty config folder, deny rules for outside folders, web, MCP, subagents, and shell commands that name home folders, URLs, or download tools | Outside reads and `curl` refused after the rules; it has **no OS sandbox** for its shell, so the rules match command text, not every possible path |
| Antigravity | Its terminal sandbox (no network), workspace-only file access, URL and MCP access denied | Outside reads and `curl` refused; **its web search can't be turned off**, and your own Antigravity rules and skills still load |

Any read outside the folder that shows up in a transcript, any command that reaches for the network, and any web or browser tool use flags the attempt for review. Results say which models ran less isolated.

## How OpenRouter models run

mini-swe-agent runs each OpenRouter model inside the task's Docker container, through your OpenRouter key. Inside each container model-fit pins Node 24.23.0, uv 0.13.13, mini-swe-agent 2.4.6, litellm 1.114.0, orjson 3.13.0, and fastapi 0.168.1, with uv's `--exclude-newer 2026-12-18T00:00:00Z` so nothing they pull in drifts. Each run's manifest records the Docker base-image digests.

## The vendors' terms

I read Anthropic's and OpenAI's terms on 2026-12-17. Neither talks about this exact case: a script on your own machine that runs the unmodified official tool under your own login.

- Anthropic's [Claude Code legal page](https://code.claude.com/docs/en/legal-and-compliance) says it does not "prevent an end user from signing in to the unmodified Claude Code binary with their own Claude subscription", and that Pro, Max, and Ultra usage limits "assume ordinary, individual usage of Claude Code and the Agent SDK." Anthropic's [consumer terms](https://www.anthropic.com/legal/consumer-terms) (effective Oct 8, 2025) bar access "through automated or non-human means, whether through a bot, script, or otherwise", unless it's through an API key or Anthropic explicitly allows it.
- OpenAI's [Codex non-interactive page](https://developers.openai.com/codex/noninteractive) documents `codex exec` for scripts and CI. It says `codex exec` reuses your saved sign-in by default, and it recommends API keys as the default for automation. OpenAI's [Terms of Use](https://openai.com/policies/row-terms-of-use/) (effective Jan 1, 2026) bar sharing your account credentials and getting around rate limits.

I haven't reviewed OpenCode's or Antigravity's terms for this use yet. Decide for yourself whether your use fits. OpenRouter models are billed to your OpenRouter key and never touch a subscription, so the question doesn't come up for them.
