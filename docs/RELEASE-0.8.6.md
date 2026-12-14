# LAST7 v0.8.6 (Experimental Early Access)

- macOS and Linux are the supported platforms. Windows is deferred to a future release; CI no longer runs Windows jobs, and the Windows installation instructions were removed from the usage guide.
- `guard exec` no longer assumes POSIX-only process APIs (`SIGHUP`, `killpg`), and Gateway diagnostics no longer assume `O_NOFOLLOW`. This does not make Windows supported.
- Tests read repository files as UTF-8, and hash-pinned arena fixtures keep their line endings on checkout.
- Installation docs now list Git as a requirement; outdated version pins and upgrade commands were corrected.
- No new features or dependencies, and no new performance claims. MIT licensed.
- Known limitation (installer logic unchanged): on Debian or Ubuntu without `python3-venv`, `install.sh` can pick a system Python that cannot create a virtual environment and stops with an error. Install the matching `python3.X-venv` package and run it again.
