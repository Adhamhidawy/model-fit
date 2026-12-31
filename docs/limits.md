# Known limits

- **Tested setups:** macOS on Apple silicon; JavaScript and TypeScript repositories with vitest or jest (jest and Yarn 2+ were each checked on one small project); OpenRouter, Claude Code, Codex, OpenCode, and Antigravity.
- **Different Node versions:** your own tools' attempts run on your Mac with your Node (25.8.1 in my tests), and grading uses the container's Node 24.23.0. A fix that depends on the Node version could pass where it ran and fail where it's graded.
- **Claude Code's built-in plugins** can't be turned off when it runs headless. model-fit records which ones loaded.
- **Repositories with several packages:** model-fit installs and runs tests from the repository's main folder. A fix in a package with its own test setup may not become a task: `model-fit build` then says no test command works and moves on. For example, 1 of the 5 Hono fixes I first picked was in its separate `aws-lambda` package.
- **A task is only as fair as its description.** The checks prove that the old code fails and the real fix passes. They can't prove that the description says everything the tests expect, so read it before you approve it.
- **Fixes that only change types:** model-fit runs your tests, not your type checker, so a fix that only a type check can see won't become a task.
- **OpenCode's shell has no OS sandbox.** model-fit's rules block plain reads outside the workspace and downloads, but they match command text, so a command written another way can get past them. Don't use OpenCode setups on a Mac where that worries you. What ran is flagged.
- **Antigravity's web search can't be turned off,** and your own Antigravity rules and skills still load. Attempts that search the web are flagged.
- **OpenCode effort variants** aren't listed by OpenCode, so model-fit accepts the variant you name without checking it.
- **The demo pack is easy.** In my own run, 444 of 450 attempts on its 10 tasks were solved (98.7%). Use it to see how model-fit works, and your own repository to compare models. Every demo task carries a marker string (`7c1e2a90-5b3d-4f8e-9a61-model-fit-web`) so a leak into training data can be spotted.
- **Small runs can't rank.** With a handful of tasks, almost any gap could be luck or down to which tasks you picked. Use more tasks when the choice matters.
