# LAST7 v0.9.1: output integrity fix

Upgrade if you use `last7 guard install --reduce`.

## What was wrong
A chained command such as `git log -p; ls` could be shown as a `git log` summary without the later commands' output. The full original was saved locally, but the model was not shown that anything from `ls` existed.

## What changed
- Only a single command is reduced (`cd DIR &&` and redirections allowed). Chains, pipes, groups, substitutions, multi-line commands and nested shells are delivered unchanged.
- Line counts in reduced views count original lines only, and `git log` views claim files-changed summaries only when present.

## What to expect
Pipelines and chains now reach the model in full. A script or program that itself prints several kinds of output still counts as one command. Failed commands are not reduced by the hook, as before.

## Recovery
The retained file is byte-for-byte what the host delivered to LAST7. Claude Code may remove a trailing newline before the hook receives the output, so it can differ from the program's raw output by that newline.

## Economics
Unproven. A preregistered 12-pair synthetic benchmark was **inconclusive**. No token, cost, quota, speed or quality improvement is claimed.

## Update
Run the v0.9.1 installer again. To return to 0.9.0, run it with `LAST7_REF=v0.9.0`, which restores the defect.
