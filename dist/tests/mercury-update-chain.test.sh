#!/usr/bin/env bash
# 2026-09-09T19:03:27-05:00 — protocol_version: 1
# REAL package build -> install -> update. Battery-only: never recurse into package smoke.
set -euo pipefail
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
WORK="$(mktemp -d)"
cleanup() {
  local rc=$?
  if [ "$rc" -ne 0 ]; then
    for log in "$WORK"/*.log; do [ ! -f "$log" ] || tail -45 "$log"; done
  fi
  rm -rf "$WORK"
  exit "$rc"
}
trap cleanup EXIT
TEST_HOME="$WORK/home"; SOURCE="$WORK/source home"; PREFIX="$WORK/install"; USER_BIN="$WORK/bin"
mkdir -p "$TEST_HOME" "$WORK/repo"
run() { env -i HOME="$TEST_HOME" PATH="$PATH" TMPDIR="$WORK" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 "$@"; }
digest() {
  python3 - "$1" <<'PY'
import hashlib, os, stat, sys
root=sys.argv[1]; h=hashlib.sha256()
for parent, dirs, files in os.walk(root):
    dirs.sort()
    for name in sorted(dirs+files):
        path=os.path.join(parent,name); st=os.lstat(path)
        h.update(os.fsencode(os.path.relpath(path,root)))
        h.update(str(stat.S_IMODE(st.st_mode)).encode())
        if stat.S_ISLNK(st.st_mode): h.update(os.fsencode(os.readlink(path)))
        elif stat.S_ISREG(st.st_mode):
            with open(path,'rb') as f: h.update(f.read())
print(h.hexdigest())
PY
}
run env MERCURY_SOURCE_ROOT="$ROOT" MERCURY_HOME="$SOURCE" MERCURY_PROJECT="$WORK/repo" \
  "$ROOT/bin/mercury-init" > "$WORK/init.log" 2>&1
mkdir -p "$SOURCE/notes/operator" "$SOURCE/packaging/frozen-repo"
printf 'private state\n' > "$SOURCE/notes/operator/keep.md"
printf 'publisher tooling\n' > "$SOURCE/packaging/frozen-repo/keep"
run "$SOURCE/bin/mercury-package" build --source "$SOURCE" --output "$WORK/export" > "$WORK/build.log" 2>&1
run "$WORK/export/install.sh" --install --confirm --source "$WORK/export" --install-dir "$PREFIX/versions/old" \
  --current-link "$PREFIX/current" --bin-dir "$USER_BIN" --workspace "$WORK/new workspace" --project "$WORK/repo" \
  --version old > "$WORK/install.log" 2>&1
[ -f "$WORK/new workspace/memory/INDEX.jaiharness.md" ]
grep -qxF "working_tree: $WORK/new workspace" "$WORK/new workspace/HANDOFF.md"
printf 'PASS real-fresh-install-complete-workspace\n'
printf '\n# jaiharness update-chain fixture; 2026-09-09; protocol_version: 1\n' >> "$SOURCE/bin/mercury"
before="$(digest "$SOURCE")"
run "$SOURCE/bin/mercury" update --confirm --source "$SOURCE" --installed "$PREFIX/current" \
  --bin-dir "$USER_BIN" --workspace "$SOURCE" --project "$WORK/repo" --version new > "$WORK/update.log" 2>&1
[ "$(readlink "$PREFIX/current")" = "$PREFIX/versions/new" ]
[ -f "$PREFIX/versions/old/.mercury-install-root" ]
cmp "$SOURCE/bin/mercury" "$PREFIX/current/bin/mercury"
[ "$(digest "$SOURCE")" = "$before" ]
printf 'PASS real-update-preserves-source-home-and-old-version\n'
run "$SOURCE/bin/mercury" update --confirm --source "$SOURCE" --installed "$PREFIX/current" \
  --bin-dir "$USER_BIN" --workspace "$SOURCE" --project "$WORK/repo" --version no-op > "$WORK/no-op.log" 2>&1
grep -q 'result=up-to-date action=no-op' "$WORK/no-op.log"
[ ! -e "$PREFIX/versions/no-op" ]
[ "$(digest "$SOURCE")" = "$before" ]
printf 'PASS real-repeat-update-is-no-op\n3 passed, 0 failed\n'
