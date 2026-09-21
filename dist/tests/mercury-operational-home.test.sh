#!/usr/bin/env bash
# codex — 2026-09-21T03:57:23.180920+00:00 — protocol_version: 1: numeric menu selector alignment.
# codex — 2026-09-18 — protocol_version: 1: operational legacy retirement boundary.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
SH="${MERCURY_TEST_OLDBASH:-bash}"; WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
mkdir -p "$WORK/tmp" "$WORK/repo"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
snapshot() { (cd "$1" && find . -print | LC_ALL=C sort | while IFS= read -r p; do printf '%s ' "$p"; if [ -L "$p" ]; then readlink "$p"; elif [ -f "$p" ]; then cksum < "$p"; else echo directory; fi; done) | cksum; }
base() { env -i HOME="$H" PATH="$H/.local/bin:$PATH" TMPDIR="$WORK/tmp" USER=tester MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_ATTACH=0 MERCURY_CLAUDE_BIN=/bin/true MERCURY_CODEX_BIN=/bin/true MERCURY_LIVE_BIN=/bin/true MERCURY_INIT_BIN="$H/.local/bin/init-probe" CALLS="$WORK/calls" "$@"; }
for kind in missing legacy file broken-link; do
 H="$WORK/$kind home"; mkdir -p "$H/.local/bin"
 for stub in tmux init-probe; do printf '#!/usr/bin/env bash\nprintf "CHILD %%s\\n" "$0 $*" >> "$CALLS"\nexit 99\n' > "$H/.local/bin/$stub"; chmod +x "$H/.local/bin/$stub"; done
 case "$kind" in
 missing) route='mercury init' ;;
 legacy) mkdir -p "$H/.mercury/state"; printf retained > "$H/.mercury/state/sentinel"; route='mercury migrate layout --dry-run' ;;
 file) printf retained > "$H/.mercury"; route='not a directory' ;;
 broken-link) ln -s "$WORK/absent" "$H/.mercury"; route='not a directory' ;;
 esac
 for mode in launch first-contact import-menu dry register old-register import new; do
  case "$mode" in
   launch) args=(--select 2);; first-contact) args=(--select 0);; import-menu) args=(--select 1);;
   dry) args=(--select 0 --dry-run);; register) args=(add-project Alpha "$WORK/repo");;
   old-register) args=(add-project Alpha "$WORK/external-collab" "$WORK/repo");;
   import) args=(import --dry-run "$WORK/missing-dossier");; new) args=(new --no-launch);;
  esac
  : > "$WORK/calls"; before="$(snapshot "$H")"; out="$(base "$SH" "$ROOT/bin/mercury" "${args[@]}" 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && printf '%s' "$out" | grep -Fq "$route" && ok "O1-$kind-$mode-route" || no "O1-$kind-$mode-route" "rc=$rc $out"
  [ ! -s "$WORK/calls" ] && [ "$(snapshot "$H")" = "$before" ] && ok "O2-$kind-$mode-zero-write-no-child" || no "O2-$kind-$mode-zero-write-no-child" "$(cat "$WORK/calls")"
 done
 before="$(snapshot "$H")"; out="$(base "$SH" "$ROOT/bin/mercury" --help 2>&1)"; rc=$?
 [ "$rc" -eq 0 ] && [ "$(snapshot "$H")" = "$before" ] && ok "O3-$kind-help-available" || no "O3-$kind-help-available" "$out"
 # Update/package must remain reachable to install the release that can migrate this home.
 for verb in update package; do
  out="$(base MERCURY_UPDATE_BIN=/bin/echo MERCURY_PACKAGE_BIN=/bin/echo "$SH" "$ROOT/bin/mercury" "$verb" maintenance-sentinel 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ "$out" = maintenance-sentinel ] && [ "$(snapshot "$H")" = "$before" ] && ok "O4-$kind-$verb-available" || no "O4-$kind-$verb-available" "$out"
 done
done
# Retire implementation, not only its call site. Recovery parsers in migrate/session are intentionally excluded.
for symbol in mercury_row_id mercury_validate_project_registration mercury_commit_project_registration mercury_registration_begin mercury_registration_recover_pending; do
 if grep -q "^$symbol()" "$ROOT/bin/mercury"; then no "O5-retired-$symbol"; else ok "O5-retired-$symbol"; fi
done
if grep -q 'PROJECT_ID=bootstrap\|SESSION=.*mercury-bootstrap\|binding=bootstrap' "$ROOT/bin/mercury"; then no O6-no-bootstrap-selection; else ok O6-no-bootstrap-selection; fi
printf '\noperational-home: %s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
