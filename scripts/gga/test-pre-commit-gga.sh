#!/usr/bin/env bash
# Tests the GGA pre-commit hook in a scratch repository with a fake `gga`; no model is called.
set -u
src=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d) || exit 1
trap 'rm -rf -- "${work:?}"' EXIT
fails=0

check() { # $1 name, $2 expected, $3 actual
  if [ "$2" = "$3" ]; then echo "ok $1"; else echo "not ok $1 (expected <$2>, got <$3>)"; fails=$((fails + 1)); fi
}

mkdir -p "$work/repo/scripts/gga" "$work/brain/_meta/gga/bin" "$work/bin"
cp "$src/pre-commit-gga.sh" "$src/instalar-hook.sh" "$work/repo/scripts/gga/"
printf '#!/bin/sh\nexit 0\n' > "$work/brain/_meta/gga/bin/codex"
cat > "$work/bin/gga" <<'FAKE'
#!/bin/sh
echo called >> "$GGA_CALLS"
echo "STATUS: ${FAKE_STATUS:-PASSED}"
[ "${FAKE_STATUS:-PASSED}" = PASSED ]
FAKE
chmod +x "$work/brain/_meta/gga/bin/codex" "$work/bin/gga"
cd "$work/repo" || exit 1
git init -q .
export GGA_CALLS="$work/calls" GGA_PROVEEDOR_ESTADO="$work/state" SEGUNDO_CEREBRO="$work/brain"
export HOME="$work/home" PATH="$work/bin:/usr/bin:/bin" GIT_CONFIG_NOSYSTEM=1
calls() { if [ -f "$GGA_CALLS" ]; then wc -l < "$GGA_CALLS" | tr -d ' '; else echo 0; fi; }
run() { rm -f "$GGA_CALLS"; bash scripts/gga/pre-commit-gga.sh >"$work/out" 2>&1; echo $?; }

echo doc > a.md && git add a.md
check "docs only: passes" 0 "$(run)"
check "docs only: no model call" 0 "$(calls)"

echo 'const a = 1' > a.ts && git add a.ts
check "PASSED verdict: passes" 0 "$(FAKE_STATUS=PASSED run)"
check "code: model called once" 1 "$(calls)"
check "FAILED verdict: blocks" 1 "$(FAKE_STATUS=FAILED run)"

check "no Cerebro: passes" 0 "$(SEGUNDO_CEREBRO="$work/missing" run)"
check "no Cerebro: warns" 1 "$(grep -c 'sin revisión' "$work/out")"
check "no Cerebro: records the pending review" 1 "$(wc -l < "$work/state/pendientes-revision.tsv" | tr -d ' ')"

mkdir -p .git/hooks && printf '#!/bin/sh\necho previous >> "%s/previous"\n' "$work" > .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit
bash scripts/gga/instalar-hook.sh >/dev/null 2>&1
bash scripts/gga/instalar-hook.sh >/dev/null 2>&1
rm -f "$GGA_CALLS"
FAKE_STATUS=FAILED git -c user.name=t -c user.email=t@example.invalid commit -qm x >/dev/null 2>&1
check "installed hook: FAILED stops the commit" 1 "$?"
check "installed hook: previous hook still runs once" 1 "$(wc -l < "$work/previous" | tr -d ' ')"
git -c user.name=t -c user.email=t@example.invalid commit -qm x >/dev/null 2>&1
check "installed hook: PASSED lets the commit in" 0 "$?"

[ "$fails" = 0 ] && echo "ALL OK" || { echo "$fails failed"; exit 1; }
