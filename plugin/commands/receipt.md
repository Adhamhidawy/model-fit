---
description: Show a model-fit receipt (the latest run, or a run id)
argument-hint: [run id]
allowed-tools: Bash(model-fit:*), Bash(ls:*)
---
Show the model-fit receipt for run $ARGUMENTS. If no run id is given, use the newest folder in `~/.model-fit/runs/`
that has a receipt.json. Run `model-fit report <run-id> --receipt` and quote its verdict line word for word, then its `Review:` line as printed.
If that line names unreviewed tasks that decided the result, offer `model-fit review <run-id> --open` (the page is for
the user; do not open review.html yourself).
