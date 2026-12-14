# LAST7 v0.8.5 (Experimental Early Access)

- Added `last7 try`: a read-only preview of the reducer on a real `git diff` of your repository (last 1, 3, 10 or 30 commits; committed changes only). No hooks, permission changes, AI calls or network requests. Numbers are shown only after a temporary copy of the original matches byte for byte; the copy is then deleted.
- `last7 try --share` prints a counts-only summary you may post to Discussion #10. Nothing is sent.
- It reports character reduction, **not** measured token, cost or quota savings.
- No reducer, Gateway, benchmark or payment changes.
- Limitation: `last7 try` removes its temporary copy of the diff on normal exit, errors and Ctrl-C. If the process is terminated or force-killed (SIGTERM, SIGKILL, power loss), an owner-only copy may remain in a `tmp*` folder in the system temporary directory until you or the OS remove it.
- Known limitation (installer unchanged in this release): on Debian or Ubuntu without `python3-venv`, `install.sh` can pick a system Python that cannot create a virtual environment and stops with an error. Install the matching `python3.X-venv` package and run it again.
- Known issue (also in earlier releases): on Windows recovery cannot be verified, so output is not reduced and `last7 try` shows no result; the CI Windows jobs fail.
