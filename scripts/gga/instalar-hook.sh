#!/usr/bin/env bash
# Installs the GGA review as the local pre-commit hook, keeping any previous hook. Do not use
# `gga install`: it would overwrite that hook.
set -eu
root=$(git rev-parse --show-toplevel)
hooks=$(git rev-parse --git-path hooks)
mkdir -p "$hooks"
dest="$hooks/pre-commit"
if [ -f "$dest" ] && grep -qF 'scripts/gga/pre-commit-gga.sh' "$dest"; then echo "already installed: $dest"; exit 0; fi
[ -f "$dest" ] && cp -p "$dest" "$dest.previous"
cat > "$dest" <<'HOOK'
#!/bin/sh
here=$(dirname -- "$0")
if [ -x "$here/pre-commit.previous" ]; then "$here/pre-commit.previous" "$@" || exit $?; fi
script="$(git rev-parse --show-toplevel)/scripts/gga/pre-commit-gga.sh"
# A checkout of a branch without the script has nothing to review with.
[ -f "$script" ] || exit 0
exec bash "$script"
HOOK
chmod +x "$dest"
echo "installed: $dest"
