# What it costs

## OpenRouter models

They're billed to your OpenRouter key. Before a run, `model-fit price` spends one short attempt per paid model on one task and estimates the whole run as that cost × tasks × attempts × 2. Pricing is paid from the same cap: with a $0.50 cap and $0.10 spent on pricing, the run gets $0.40. If the estimate is over what's left, the run won't start, and during a run model-fit won't start an attempt unless its full per-attempt limit still fits under the cap. An attempt stops once it reaches that limit, so the most a run can go over is the last model call of an attempt. If you interrupt a run, what it already spent still counts when you resume. When an attempt ends without reporting its cost, model-fit counts it at its full limit until your key's own usage shows what it really cost.

The cost in the results includes attempts that crashed after they were billed. They never count as failures.

In my runs, one DeepSeek V4.1 Flash 1214 attempt cost from $0.0066 (a demo task, solved quickly) to $0.148 (a hard task where it hit the 100-call limit). Drafting a task description with `--draft` costs under a cent. Drafts and the chat are billed separately and don't count toward a plan's cap. After each run, model-fit checks that its own sum matches the change in your key's usage.

## Your own tools

Claude Code, Codex, OpenCode, and Antigravity have no per-attempt bill: they use your plan's allowance. They need no cap and no price step. When you write the plan, model-fit tells you how many attempts will run on each of your tools.

After the run, model-fit shows an estimated cost: the tokens each tool reported, priced at the public API list price. Prices come live from [models.dev](https://models.dev), the list OpenCode itself uses, so new models have one too. Each run keeps the prices it started with. With no network, model-fit uses a sheet I checked against the vendors' own pages (`src/model_fit/data/prices/official-2026-12-21.json`); on 2026-12-30 all 13 models on it had the same price on models.dev. It's always marked as an estimate, because your plan bills differently.

- Claude Code: input, cache writes (5-minute and 1-hour priced separately), cache reads, and output. Haiku 5.5's higher price for prompts over 100,000 tokens isn't applied, because the tool reports request sizes for its last request only.
- Codex: input, cached input, and output. The higher rate above 272,000 input tokens in one request isn't applied, because Codex reports usage per turn.
- Antigravity: new input, cache reads, and output (checked against its per-step usage).
- OpenCode: new input, cache reads and writes, output, and reasoning. If OpenCode reports a real charge, that's used instead. It reports $0 for models your OpenCode Go plan covers, so those get an estimate. Only its free models, and models running on your own Mac, show "free".

A model with no published price gets no estimate, and the results say why. If a tool is stopped at the time limit before it reports its tokens, the results say how many attempts the cost leaves out.

## The chat

The chat's own model (DeepSeek V4.1 Flash 1214, or the newest DeepSeek Flash once OpenRouter drops that one) stops at 50 cents per chat by default. A typical chat costs a few cents.
