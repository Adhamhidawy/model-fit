---
description: Check that model-fit can run here (Docker, Harbor, the OpenRouter key) and list the models
allowed-tools: Bash(model-fit:*)
---
Run `model-fit doctor` and `model-fit models`. For each FAIL line, tell the user the fix it prints. Never ask for or
print an API key: if no key is stored, tell the user to run `model-fit auth` in their own terminal.
