#!/bin/sh
# LAST7 installer: private virtual environment + one symlink. Read it first; it is short. No sudo, no telemetry, TLS verification untouched.
#   sh scripts/install.sh               install or upgrade (builds aside, verifies, then swaps; the previous install is kept if anything fails)
#   sh scripts/install.sh --uninstall   remove only what this script created
# Overrides: LAST7_REF (git tag/branch, default v0.10.0), LAST7_SRC (any pip requirement or local path), LAST7_HOME (~/.local/share/last7), LAST7_BIN (~/.local/bin)
# Your LAST7 data (~/.last7 and every project's .last7 folder) is never touched. Your shell profile is never edited.
set -eu
REF="${LAST7_REF:-v0.10.0}"
SRC="${LAST7_SRC:-git+https://github.com/vasabiiagent/last7.git@$REF}"
DEST="${LAST7_HOME:-$HOME/.local/share/last7}"
BIN="${LAST7_BIN:-$HOME/.local/bin}"
LEGACY="$HOME/.last7"   # releases up to 0.8.2 put the venv here, which is also LAST7's data folder
say() { printf '%s\n' "$*"; }
die() { say "last7 install: $*" >&2; exit 1; }

case "$DEST" in ""|/|"$HOME"|"$HOME/"|"$LEGACY"|"$HOME/.ssh"*|"$HOME/.claude"*|"$HOME/.config"|/usr|/usr/*|/etc|/etc/*|/bin|/sbin|/System*|/Library) die "refusing to use $DEST as the install folder; set LAST7_HOME to a dedicated folder";; esac
case "$DEST" in /*) ;; *) die "LAST7_HOME must be an absolute path";; esac

owned() { [ -f "$1/.last7-venv" ]; }
unlink_bin() { [ -L "$BIN/last7" ] && case "$(readlink "$BIN/last7")" in "$DEST"/*|"$LEGACY"/*) rm -f "$BIN/last7";; esac; return 0; }

if [ "${1:-}" = "--uninstall" ]; then
  unlink_bin
  for d in "$DEST" "$DEST.prev"; do if owned "$d"; then rm -rf "$d"; fi; done
  if owned "$LEGACY"; then rm -rf "$LEGACY"; fi   # only an old installer's venv, recognised by its marker; real data folders have none
  say "LAST7 removed (your data and your projects' .last7 folders are untouched)."; exit 0
fi

usable() {   # Python 3.10+, and on macOS one that reports its macOS version (builds that report "" break pip's certificate store; seen in Homebrew 3.13.18 and 3.15.2 on macOS 26)
  "$1" -I - 2>/dev/null <<'PYTHON'
import sys, platform
if sys.version_info < (3, 10) or (sys.platform == "darwin" and not platform.mac_ver()[0]):
    sys.exit(1)
# Debian/Ubuntu ship ensurepip separately. Check imports, never bootstrap system pip.
try:
    import venv, ensurepip
except ImportError:
    print("python%d.%d-venv" % sys.version_info[:2])
    sys.exit(1)
PYTHON
}
PY=""
missing=""
for c in python3.14 python3.13 python3.12 python3.11 python3.10 python3 python3.15 /Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14 /Library/Frameworks/Python.framework/Versions/3.13/bin/python3.13 /Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12 /usr/local/bin/python3.14 /usr/local/bin/python3.13; do
  command -v "$c" >/dev/null 2>&1 || continue
  if package=$(usable "$c"); then PY="$(command -v "$c")"; break; fi
  if [ -z "$missing" ]; then missing="$package"; fi
done
if [ -z "$PY" ]; then
  if [ -n "$missing" ]; then
    die "no suitable Python 3.10+ with venv and ensurepip found; nothing was changed. On Debian/Ubuntu install $missing and run this again"
  fi
  say "Note: some Homebrew Pythons on macOS 26 (seen: 3.13.18, 3.15.2) report an empty macOS version, which makes pip crash before installing anything."
  die "no usable Python 3.10+ found; nothing was changed. macOS: install Python 3.14 from https://www.python.org/downloads/macos/ and run this again"
fi
if [ -e "$DEST" ] && ! owned "$DEST"; then die "$DEST exists and was not created by this script; nothing was changed. Set LAST7_HOME to another folder"; fi

# venvs embed their own path, so the new build is made at the final path; the previous install waits at $DEST.prev and is restored on ANY failure
mkdir -p "$(dirname "$DEST")"
if [ -e "$DEST.prev" ] && ! owned "$DEST.prev"; then die "$DEST.prev exists and is not ours; nothing was changed"; fi
rm -rf "$DEST.prev"
if [ -e "$DEST" ]; then mv "$DEST" "$DEST.prev"; fi
rollback() { rm -rf "$DEST"; if [ -e "$DEST.prev" ]; then mv "$DEST.prev" "$DEST"; fi; }
fail() { trap - EXIT; rollback; die "$1; your previous install, if any, was restored"; }
trap 'rc=$?; [ $rc -eq 0 ] || rollback' EXIT
"$PY" -m venv "$DEST" || fail "could not create a virtual environment with $PY"
: > "$DEST/.last7-venv"
"$DEST/bin/python" -m pip install --quiet --disable-pip-version-check "$SRC" || fail "pip could not install $SRC (check your network)"
"$DEST/bin/last7" --version >/dev/null 2>&1 || fail "the new build does not run"
trap - EXIT
rm -rf "$DEST.prev"
if owned "$LEGACY"; then rm -rf "$LEGACY"; fi   # leftover venv from releases <= 0.8.2 (marker-checked); a data folder is never removed
mkdir -p "$BIN" && ln -sf "$DEST/bin/last7" "$BIN/last7"
say "LAST7 $("$DEST/bin/last7" --version | sed 's/^LAST7 //') installed (Python $("$PY" -c 'import sys;print("%d.%d" % sys.version_info[:2])'))."
case ":$PATH:" in *":$BIN:"*) ;; *) say "Not on your PATH yet. Run now:  export PATH=\"$BIN:\$PATH\"   (add that line to your shell profile to keep it; this script does not edit it)";; esac
"$DEST/bin/last7" doctor | tail -1
