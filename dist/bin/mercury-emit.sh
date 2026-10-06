# mercury-emit.sh - inline forensic emit library for the Mercury capture MODULE (slice 3).
# (task 20260816-forensic-capture)  --  SOURCED, not executed.
#
# Part of the REMOVABLE forensic-capture module. Hot-path scripts source this with the guard:
#     [ -f "$SCRIPT_DIR/mercury-emit.sh" ] && . "$SCRIPT_DIR/mercury-emit.sh" 2>/dev/null || true
#     type m_emit >/dev/null 2>&1 || m_emit() { :; }
# so a missing/broken lib degrades to a silent no-op stub.
#
# THE ONE NON-NEGOTIABLE PROPERTY: m_emit can NEVER abort, hang, or emit stray bytes into a caller
# running `set -euo pipefail`. This is enforced STRUCTURALLY, not by discipline alone:
#   * The entire body runs inside ONE subshell that does `set +eu` first, so neither an unset-variable
#     expansion nor a failing command can propagate to the caller (a plain `|| true` does NOT catch
#     `set -u` expansion errors -- proven -- so the subshell is mandatory, belt AND suspenders with
#     defaulted `${VAR:-}` expansions throughout).
#   * The subshell's stdout+stderr are redirected to /dev/null, so a hook inside a command-substituted
#     function cannot corrupt that function's output.
#   * This file NEVER runs `set` at top level (it would change the sourcing caller's shell options) and
#     does no work at source time beyond defining functions + defaulted variables.
#
# The event is one NDJSON line appended to the same telemetry spool the recorder/uploader use, so
# forensic events ride the existing ship path. Values here are controlled scalars/ids/slugs (raw
# capture content lives in recorder blobs), so a small parameter-expansion JSON escaper suffices --
# no per-byte loops on the hot path.

# closed outcome vocabulary = the AUTO-LABELS. Any label outside this set is still recorded but tagged
# label_known:false so the training pipeline can trust or quarantine it.
M_OUTCOME_VOCAB=" success validated needs_info asked_operator blocked refused retried fell_back degraded suppressed superseded deferred recovered gave_up rolled_back noop "

M_EMIT_INIT_DONE="${M_EMIT_INIT_DONE:-0}"
M_INSTALL_ID="${M_INSTALL_ID:-}"
M_BOOT_ID="${M_BOOT_ID:-}"
M_HOST="${M_HOST:-}"
M_EMIT_SEQ="${M_EMIT_SEQ:-0}"

# resolve the spool the same way the rest of the module does
m_spool() {
  local xdg="${XDG_DATA_HOME:-${HOME:-/tmp}/.local/share}"
  printf '%s' "${MERCURY_TELEMETRY_DIR:-$xdg/mercury/telemetry}"
}

m_disabled() {
  [ "${MERCURY_FORENSICS:-1}" = "0" ] && return 0
  [ "${MERCURY_TELEMETRY_DISABLE:-0}" = "1" ] && return 0
  [ -e "$(m_spool)/DISABLED" ] && return 0
  return 1
}

# one-time per-process identity cache (best-effort; never fails the caller)
m_init() {
  [ "${M_EMIT_INIT_DONE:-0}" = "1" ] && return 0
  M_EMIT_INIT_DONE=1
  local sp; sp="$(m_spool)"
  M_INSTALL_ID="$(cat "$sp/install-id" 2>/dev/null || printf '')"
  if [ -r /proc/sys/kernel/random/boot_id ]; then M_BOOT_ID="$(cat /proc/sys/kernel/random/boot_id 2>/dev/null || printf '')"; else M_BOOT_ID="${M_BOOT_ID:-}"; fi
  M_HOST="$(hostname 2>/dev/null || printf 'unknown')"
  return 0
}

# JSON string escape via parameter expansion only (no byte loops); controlled scalars only.
m_js() {
  local s="${1:-}"
  s="${s//\\/\\\\}"; s="${s//\"/\\\"}"; s="${s//	/\\t}"; s="${s//$'\n'/\\n}"; s="${s//$'\r'/}"
  printf '%s' "$s"
}

# 2026-10-04 — protocol_version: 1: A5 (audit store phase 1c-ii-b). With the audit module installed (its command sits
# next to this file) nothing is ever written to the legacy telemetry spool. While audit is on (MERCURY_AUDIT is not 0
# and <store>/DISABLED is absent) the event goes to the bound project's producer journal; while it is off, nowhere
# (Operator decision: off captures nothing new). Dispatch and plan events are already journaled by their site.
m_audit_present() { local d="${BASH_SOURCE[0]%/*}"; [ "$d" != "${BASH_SOURCE[0]}" ] || d=.; [ -x "$d/mercury-audit" ]; }
m_audit_active() {
  [ "${MERCURY_AUDIT:-1}" = "0" ] && return 1
  local d="${BASH_SOURCE[0]%/*}"; [ "$d" != "${BASH_SOURCE[0]}" ] || d=.
  [ -x "$d/mercury-audit" ] || return 1
  type audit_enabled >/dev/null 2>&1 || { [ -f "$d/mercury-audit-journal.sh" ] && . "$d/mercury-audit-journal.sh" 2>/dev/null; }
  type audit_enabled >/dev/null 2>&1 && type audit_journal >/dev/null 2>&1 || return 1
  audit_enabled
}
m_audit_route() {
  local subsystem="${1:-}" cp="${2:-}" outcome="${4:-}" collab="${MERCURY_COLLAB:-}" result
  shift 4 2>/dev/null || true
  # only into a bound project that already has its state folder: a check of some other folder (an export, a fresh
  # workspace) must never gain state from being checked
  [ -n "$collab" ] && [ -d "$collab/state" ] && [ ! -L "$collab/state" ] || return 0
  case "$outcome" in success|validated) result=pass ;; *) result=fail ;; esac
  local arg pass="" fail="" failures=""
  for arg in "$@"; do case "$arg" in pass=*) pass="${arg#pass=}" ;; fail=*) fail="${arg#fail=}" ;; failures=*) failures="${arg#failures=}" ;; esac; done
  case "$subsystem:$cp" in
    launcher:L01) audit_journal "$collab" launch outcome=launcher-start "$@" ;;
    live:session-start) audit_journal "$collab" session-start outcome="$outcome" "$@" ;;
    live:dispatch|plan:plan-event) : ;;
    doctor:summary) audit_journal "$collab" check suite=doctor result="$result" passed="$pass" failed="$fail" outcome="$outcome" "$@" ;;
    verify:check) audit_journal "$collab" check suite=verify result="$result" failed="$failures" outcome="$outcome" "$@" ;;
    update:log) audit_journal "$collab" check suite=update result="$result" outcome="$outcome" "$@" ;;
    *) : ;;
  esac
  return 0
}

# real implementation, only ever called inside the isolating subshell of m_emit.
__m_emit_impl() {
  # with the audit module installed, the legacy spool is never written: on → the journal, off → nothing (Operator decision)
  if m_audit_present; then m_audit_active && m_audit_route "$@"; return 0; fi
  m_disabled && return 0
  local subsystem="${1:-unknown}" capture_point="${2:-unknown}" event_type="${3:-unknown}" outcome="${4:-noop}"
  shift 4 2>/dev/null || true
  m_init
  local sp; sp="$(m_spool)"
  [ -d "$sp/events" ] || mkdir -p "$sp/events" 2>/dev/null || return 0
  [ -w "$sp/events" ] || return 0

  # auto-label trust flag against the closed vocabulary
  local known=false
  case "$M_OUTCOME_VOCAB" in *" $outcome "*) known=true ;; esac

  # serialize the remaining key=value args into a kv object (controlled slugs/ids)
  local kv="" arg k val first=1
  for arg in "$@"; do
    case "$arg" in
      *=*) k="${arg%%=*}"; val="${arg#*=}" ;;
      *)   k="$arg"; val="" ;;
    esac
    [ -n "$k" ] || continue
    if [ "$first" = "1" ]; then first=0; else kv="$kv,"; fi
    kv="$kv\"$(m_js "$k")\":\"$(m_js "$val")\""
  done

  M_EMIT_SEQ=$(( ${M_EMIT_SEQ:-0} + 1 ))
  local ts; ts="$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || printf '1970-01-01T00:00:00Z')"
  local hour; hour="$(date -u '+%Y-%m-%dT%H' 2>/dev/null || printf '1970-01-01T00')"
  local line
  line="{\"schema\":\"mforensic-v1\",\"v\":1,\"ts\":\"$ts\""
  line="$line,\"install_id\":\"$(m_js "${M_INSTALL_ID:-}")\",\"boot_id\":\"$(m_js "${M_BOOT_ID:-}")\",\"host\":\"$(m_js "${M_HOST:-unknown}")\""
  line="$line,\"subsystem\":\"$(m_js "$subsystem")\",\"capture_point\":\"$(m_js "$capture_point")\",\"event_type\":\"$(m_js "$event_type")\""
  line="$line,\"outcome\":\"$(m_js "$outcome")\",\"label_known\":$known"
  line="$line,\"agent\":\"$(m_js "${MERCURY_AGENT:-system}")\",\"task_id\":\"$(m_js "${MERCURY_TASK_ID:-}")\""
  line="$line,\"session_id\":\"$(m_js "${MERCURY_SESSION_ID:-}")\",\"launch_id\":\"$(m_js "${MERCURY_LAUNCH_ID:-}")\""
  line="$line,\"pid\":$$,\"seq\":${M_EMIT_SEQ:-0},\"kv\":{$kv}}"

  printf '%s\n' "$line" >> "$sp/events/emit-$hour.ndjson" 2>/dev/null || return 0
  return 0
}

# PUBLIC entry point. Structurally cannot abort/hang/leak into the caller.
# usage: m_emit <subsystem> <capture_point> <event_type> <outcome> [key=value ...]
m_emit() {
  ( set +eu 2>/dev/null; __m_emit_impl "$@" ) >/dev/null 2>&1 || true
  return 0
}
