#!/usr/bin/env bash
# GGA review on every commit. The model provider lives in the Segundo Cerebro (single source,
# `_meta/gga/bin/codex`); this public repository only keeps its own rules and this hook.
# A FAILED verdict or a gga error blocks. If the review cannot run (no gga, no Cerebro) the commit
# passes with a warning and a pending row.
set -u
set -o pipefail

brain="${SEGUNDO_CEREBRO:-$HOME/Segundo-Cerebro}"
state="${GGA_PROVEEDOR_ESTADO:-$HOME/.local/state/tubemaster/gga}"
root=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "gga: not a git repository" >&2; exit 1; }
staged=$(git diff --cached --name-only --no-renames --diff-filter=ACMR | grep -E '\.(ts|tsx|js|mjs|py|sh)$|^\.github/workflows/.*\.yml$' | tr '\n' ',' | sed 's/,$//')
[ -n "$staged" ] || exit 0

pass_with_warning() { # $1 reason
  if ! { mkdir -p "$state" && printf '%s\t%s\t%s\t%s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$root" "$staged" "$1" >> "$state/pendientes-revision.tsv"; }; then
    echo "gga: commit BLOCKED: sin revisión ($1) and the pending row could not be written in $state" >&2
    exit 1
  fi
  echo "⚠ GGA: sin revisión: $1; the commit passes and stays pending ($state/pendientes-revision.tsv)" >&2
  exit 0
}

[ -x "$brain/_meta/gga/bin/codex" ] || pass_with_warning "no Segundo Cerebro provider"
export PATH="$brain/_meta/gga/bin:$PATH:$HOME/.local/bin"
command -v gga >/dev/null 2>&1 || pass_with_warning "gga is not installed"
export GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=diff.renames GIT_CONFIG_VALUE_0=false
export GGA_REPO="$root" GGA_STAGED="$staged" GGA_PROVEEDOR_ESTADO="$state"
cd "$root" || exit 1
gga run --no-cache
