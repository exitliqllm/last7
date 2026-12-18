# LAST7 v0.9.1: output integrity fix

Upgrade if you use `last7 guard install --reduce`.

## What was wrong
A chained command such as `git log -p; ls` could be shown as a `git log` summary without the later commands' output. The full original was saved locally, but the model was not shown that anything from `ls` existed.

## What changed
- The hook reduces only commands on an allowlist: `git diff`, `git log`, `pytest`, `python -m pytest`, `python -m unittest` and `cat` of one file. Arguments must match the Gateway's plain grammar; `cd DIR && ` before and ` 2>&1` after are allowed.
- Everything else is delivered unchanged: quoting, variables, substitutions, pipes, chains, wrappers, nested shells, scripts and unknown programs.
- Line counts in reduced views count original lines only, and `git log` views claim files-changed summaries only when present.

## What to expect
Much less is reduced than in 0.9.0. Builds, scripts, `grep`, `ls` and pipelines now reach the model in full. Failed commands are not reduced by the hook, as before.

## Limits
LAST7 sees the command text, not how your shell resolves it: an alias, function or PATH shim named like an allowed command cannot be detected. Test runners can print output from your own project code.

## Recovery
The retained file is byte-for-byte what the host delivered to LAST7. Claude Code may remove a trailing newline before the hook receives the output, so it can differ from the program's raw output by that newline.

## Economics
Unproven. A preregistered 12-pair synthetic benchmark was **inconclusive**. No token, cost, quota, speed or quality improvement is claimed.

## Update
Run the v0.9.1 installer again. To return to 0.9.0, run it with `LAST7_REF=v0.9.0`, which restores the defect.
