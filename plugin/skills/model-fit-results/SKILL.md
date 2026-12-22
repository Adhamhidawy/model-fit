---
name: model-fit-results
description: "Show a model-fit run's results: each model's scores, cost, time, and tokens"
---
Use the model-fit skill to show results for run: whatever the person typed after the command

If no run id is given, use the newest folder in `~/.model-fit/runs/` that starts with `run-`. Run
`model-fit results <run-id>` and show its output as printed, without picking a winner. If its `Review:` line names
tasks where the models disagreed, offer the review page (`model-fit review <run-id> --open`).
