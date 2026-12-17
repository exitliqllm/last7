#!/bin/sh
# Public installer lifecycle in an isolated HOME: previous release -> this tree -> hook under bash and zsh -> rollback -> uninstall.
# Needs network access to GitHub and PyPI. Uses the `python` on PATH as the only Python the installer can find.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
PREV=${PREV_REF:-v0.9.0}
T=$(mktemp -d); T=$(cd "$T" && pwd -P); trap 'rm -rf "$T"' EXIT
mkdir -p "$T/home" "$T/shim" "$T/proj"
VER=$(python -c 'import sys; print("%d.%d" % sys.version_info[:2])')
# the installer takes the newest interpreter it finds: hide the runner's other Pythons so the matrix version is the one tested
for v in 3 3.15 3.14 3.13 3.12 3.11 3.10; do printf '#!/bin/sh\nexit 1\n' > "$T/shim/python$v"; chmod +x "$T/shim/python$v"; done
ln -sf "$(python -c 'import sys; print(sys.executable)')" "$T/shim/python$VER"
export HOME="$T/home" LAST7_HOME="$T/dest" LAST7_BIN="$T/bin"
PATH="$T/shim:/usr/bin:/bin"; export PATH
install() { LAST7_REF="$1" LAST7_SRC="$2" sh "$ROOT/scripts/install.sh" >"$T/log" 2>&1 || { cat "$T/log"; exit 1; }; grep "installed (Python $VER)" "$T/log" || { echo "expected Python $VER:"; cat "$T/log"; exit 1; }; }

echo "== install $PREV"; install "$PREV" ""
echo "== upgrade to this tree"; install "$PREV" "$ROOT"
echo "== a failed upgrade keeps the previous install"
if LAST7_SRC="$T/does-not-exist" sh "$ROOT/scripts/install.sh" >"$T/log" 2>&1; then echo "broken source installed"; exit 1; fi
"$T/bin/last7" --version

echo "== hook"
export PATH="$T/bin:$PATH"
cd "$T/proj"; git init -q
for n in 0 1 2; do i=0; while [ $i -lt 6 ]; do seq $((n * 1000)) $((n * 1000 + 300)) > "f$i.txt"; i=$((i + 1)); done; git add -A; git -c user.name=t -c user.email=t@example.invalid commit -qm "change $n"; done
last7 guard install --claude --reduce --yes >/dev/null
"$T/dest/bin/python" - <<'PY'
import json, os, shutil, stat, subprocess, sys
from pathlib import Path
hooks = json.loads(Path(".claude/settings.local.json").read_text())["hooks"]["PostToolUse"]
command = next(h["command"] for g in hooks for h in g["hooks"] if "--reduce" in h["command"])
shells = [s for s in ("bash", "zsh") if shutil.which(s)]
assert sys.platform != "darwin" or shells == ["bash", "zsh"], shells
for shell in shells:
    def hook(cmd):
        out = subprocess.run([shell, "-c", cmd], capture_output=True, text=True, check=True).stdout
        payload = {"session_id": "ci", "hook_event_name": "PostToolUse", "cwd": os.getcwd(), "tool_name": "Bash",
                   "tool_input": {"command": cmd}, "tool_response": {"stdout": out}}
        return out, subprocess.run([shell, "-c", command], input=json.dumps(payload), capture_output=True, text=True, check=True).stdout
    for cmd in ("git log -p; echo END", 'env "$SHELL" -c "git log -p; echo END"', "git log -p | cat"):
        out, got = hook(cmd)
        assert len(out) > 8000 and "updatedToolOutput" not in got, (shell, cmd)
    out, got = hook("git log -p")
    view = json.loads(got)["hookSpecificOutput"]["updatedToolOutput"]["stdout"]
    kept = Path(view.rsplit("Full output: ", 1)[1].rstrip("]"))
    assert len(view) < len(out) // 2 and kept.read_bytes() == out.encode(), shell
    assert stat.S_IMODE(kept.stat().st_mode) == 0o600, oct(kept.stat().st_mode)
    print(f"{shell}: hook resolves on PATH; compound, wrapper, pipe native; {len(out)} -> {len(view)}; recovery exact, 0600")
PY
last7 guard uninstall >/dev/null
! grep -q 'last7 guard' .claude/settings.local.json 2>/dev/null
cd "$T"

echo "== rollback to $PREV"; install "$PREV" ""
echo "== uninstall"; sh "$ROOT/scripts/install.sh" --uninstall
test ! -e "$T/bin/last7"; test ! -e "$T/dest"
for f in .claude .claude.json .zshrc .zprofile .bashrc .bash_profile .profile; do test ! -e "$HOME/$f" || { echo "unexpected global file: $f"; exit 1; }; done
echo "lifecycle OK: $(uname -s) $(uname -m), Python $VER"
