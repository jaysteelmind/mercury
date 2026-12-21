#!/usr/bin/env bash
# 2026-09-18T20:56:39-05:00 — protocol_version: 1: explicit operational home boundary; legacy path retirement
# 2026-09-11 — protocol_version: 1
# mercury-resolve.sh — the ONE resolution of Mercury's three anchors, shared by every tool (S3a of the
# 20260827-project-home-layout consensus). No effects when sourced.
#   APP    = the tree this library lives in (BASH_SOURCE, symlinks resolved), or MERCURY_SOURCE_ROOT when set
#   ROOT   = the Mercury home root: MERCURY_HOME, else MERCURY_COLLAB (legacy alias), else the default home
#   COLLAB = the selected collaboration workspace: MERCURY_COLLAB, else MERCURY_HOME (legacy alias), else the default home
#   default home = $HOME/.mercury for every app, source or installed
# In this slice every launch still emits HOME=COLLAB; ROOT and COLLAB differ only when an Operator sets both
# explicitly, and then the explicit COLLAB routes a bound command. Selecting a NEW launch never reads these
# (the launcher's menu/registry does that); the recorder stays unbound without an explicit binding.
mercury_resolve_script_path() {
  local source="$1" dir target
  while [ -L "$source" ]; do
    dir="$(cd "$(dirname "$source")" && pwd -P)"
    target="$(readlink "$source")"
    case "$target" in
      /*) source="$target" ;;
      *) source="$dir/$target" ;;
    esac
  done
  dir="$(cd "$(dirname "$source")" && pwd -P)"
  printf '%s/%s\n' "$dir" "$(basename "$source")"
}
mercury_resolve_lib_dir() { printf '%s\n' "$(cd "$(dirname "$(mercury_resolve_script_path "${BASH_SOURCE[0]}")")" && pwd -P)"; }
mercury_resolve_app() {
  if [ -n "${MERCURY_SOURCE_ROOT:-}" ]; then printf '%s\n' "$MERCURY_SOURCE_ROOT"; else printf '%s\n' "$(cd "$(mercury_resolve_lib_dir)/.." && pwd -P)"; fi
}
mercury_resolve_default_home() {
  # 2026-09-18 — protocol_version: 1: one home, independent of app provenance.
  printf '%s\n' "$HOME/.mercury"
}
mercury_resolve_explicit_home() { # the explicit HOME root (legacy alias COLLAB only when HOME is absent), or nothing (never a default)
  if [ -n "${MERCURY_HOME:-}" ]; then printf '%s\n' "$MERCURY_HOME"; else printf '%s\n' "${MERCURY_COLLAB:-}"; fi
}
mercury_resolve_explicit_collab() { # the binding given explicitly, or nothing (never a default)
  if [ -n "${MERCURY_COLLAB:-}" ]; then printf '%s\n' "$MERCURY_COLLAB"; else printf '%s\n' "${MERCURY_HOME:-}"; fi
}
# SSH may forward categories missing on the destination. locale can succeed
# while reporting unusable settings on stderr. Keep valid overrides intact.
mercury_ensure_locale() {
  local diagnostics
  diagnostics="$(locale charmap 2>&1 >/dev/null)" || diagnostics=unavailable
  [ -n "$diagnostics" ] || return 0
  if [ "$(env LC_ALL=C.UTF-8 locale charmap 2>/dev/null || :)" = UTF-8 ]; then
    export LC_ALL=C.UTF-8
  else
    export LC_ALL=C
  fi
}
mercury_resolve() { # sets MERCURY_APP_RESOLVED, MERCURY_DEFAULT_HOME, MERCURY_HOME_RESOLVED (root), COLLAB
  mercury_ensure_locale
  MERCURY_APP_RESOLVED="$(mercury_resolve_app)"
  MERCURY_DEFAULT_HOME="$(mercury_resolve_default_home "$MERCURY_APP_RESOLVED")"
  MERCURY_HOME_RESOLVED="${MERCURY_HOME:-}"
  [ -n "$MERCURY_HOME_RESOLVED" ] || MERCURY_HOME_RESOLVED="${MERCURY_COLLAB:-}"
  [ -n "$MERCURY_HOME_RESOLVED" ] || MERCURY_HOME_RESOLVED="$MERCURY_DEFAULT_HOME"
  COLLAB="${MERCURY_COLLAB:-}"
  [ -n "$COLLAB" ] || COLLAB="${MERCURY_HOME:-}"
  [ -n "$COLLAB" ] || COLLAB="$MERCURY_DEFAULT_HOME"
  # Resolve the selected directory once; keep explicit environment bindings for
  # the separate target/actor check. This also supports missing bootstrap tails.
  COLLAB="$(LC_ALL=C perl "$(mercury_resolve_lib_dir)/../packaging/project-record.pl" directory "$COLLAB")" || return $?
}

# Selected authority only: the neutral resolver has already bound COLLAB to its
# physical path. Never relabel exported bindings or resolve this context again.
mercury_selected_project_id() {
  perl "$(mercury_resolve_lib_dir)/../packaging/project-format.pl" project-id "$COLLAB" "${1:-}"
}

# ---- S3b: project records (projects/<id>/project.md) — ONE parser, ONE validator, ONE enumeration ----------
# Layout boundary: a home carrying `.mercury-home` is a v2 home whose menu/registration use records; any other
# home is legacy (registry + briefs) and is never migrated implicitly.
mercury_home_is_v2() { [ -f "$1/.mercury-home" ]; }
# S3b r3/r4 (RC3, RD2): the marker's CONTENT decides whether this Mercury may treat the home as current v2, under ONE
# interpretation: exactly the two lines `protocol_version: 1` and `layout: 2`, each once, nothing else (no duplicate or
# conflicting field, no unknown field, no control byte, no blank line). Anything else is neither read as v2 nor written
# to (the explicit self-record repair of a SUPPORTED home is the only repair path). mercury_home_marker_reason says why.
mercury_home_marker_reason() { # HOME -> empty when supported, else one reason
  local f="$1/.mercury-home" line pv=0 ly=0 n=0
  [ -f "$f" ] && [ ! -L "$f" ] || { printf 'marker missing or not a regular file: %s\n' "$f"; return 0; }
  if LC_ALL=C grep -aq '[[:cntrl:]]' "$f"; then printf 'marker carries a control byte: %s\n' "$f"; return 0; fi
  while IFS= read -r line || [ -n "$line" ]; do
    n=$((n + 1))
    case "$line" in
      'protocol_version: 1') pv=$((pv + 1)) ;;
      'layout: 2') ly=$((ly + 1)) ;;
      protocol_version:*) printf 'unsupported protocol_version in %s: %s (this Mercury supports 1)\n' "$f" "${line#protocol_version:}"; return 0 ;;
      layout:*) printf 'unsupported layout in %s: %s (this Mercury supports 2)\n' "$f" "${line#layout:}"; return 0 ;;
      *) printf 'unknown marker line in %s: %s\n' "$f" "$line"; return 0 ;;
    esac
  done < "$f"
  [ "$pv" -eq 1 ] || { printf 'marker %s must carry protocol_version exactly once (found %s)\n' "$f" "$pv"; return 0; }
  [ "$ly" -eq 1 ] || { printf 'marker %s must carry layout exactly once (found %s)\n' "$f" "$ly"; return 0; }
  [ "$n" -eq 2 ] || { printf 'marker %s must carry exactly two lines (found %s)\n' "$f" "$n"; return 0; }
  return 0
}
mercury_home_marker_supported() { [ -z "$(mercury_home_marker_reason "$1")" ]; }
# S3b revision 2 (2026-09-11 - protocol_version: 1): ONE lexical interpretation of a project record.
# The header is the block of lines before the first blank or whitespace-only line; each line is `key: value`
# (the value is trimmed of leading blanks). The reader and the validator both take the header from
# mercury_record_header, so no line can be header for one and body for the other. The body (the brief, its
# ## Rules) is never parsed. Nothing here is evaluated: locators are literal prefixes.
mercury_record_header() { LC_ALL=C perl "$(mercury_resolve_lib_dir)/../packaging/project-record.pl" header "$1"; }
mercury_record_raw_field() { # FILE KEY -> validated header value (empty when absent)
  LC_ALL=C perl "$(mercury_resolve_lib_dir)/../packaging/project-record.pl" field "$1" "$2"
}
mercury_record_home_of() { (cd "$(dirname "$1")/../.." 2>/dev/null && pwd -P); }   # FILE -> the home the record lives in
# repo_dir locators: `$HOME/x` and `~/x` name the user's home; `$MERCURY_HOME` / `$MERCURY_HOME/x` name the home the
# RECORD lives in (projects/<id>/project.md -> its own ../..), never the environment's alias.
mercury_record_locator() { # FILE VALUE -> expanded path
  local v="$2" h
  case "$v" in
    '$HOME/'*) v="$HOME/${v#\$HOME/}" ;;
    '~/'*) v="$HOME/${v#"~/"}" ;;
    '$MERCURY_HOME'|'$MERCURY_HOME/'*) h="$(mercury_record_home_of "$1")"; [ -z "$h" ] || v="$h${v#\$MERCURY_HOME}" ;;
  esac
  printf '%s\n' "$v"
}
mercury_project_field() { # FILE KEY -> value (empty when absent); repo_dir locators expanded
  local v; v="$(mercury_record_raw_field "$1" "$2")" || return $?
  [ "$2" != repo_dir ] || v="$(mercury_record_locator "$1" "$v")"
  printf '%s\n' "$v"
}
mercury_record_is_iso() { case "$1" in [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]T[0-9][0-9]:[0-9][0-9]:[0-9][0-9]Z) return 0 ;; esac; return 1; }
# mercury_project_validate DIR [EXPECTED_ID] [EXPECTED_HOME] -> 0 when DIR/project.md is a valid record whose project_id is
# EXPECTED_ID (default: DIR's physical name; a staged record names its intended final id) for the home EXPECTED_HOME
# (default: DIR/../..; a staged self record names the home it will be published as, which need not exist yet: the
# only existence waiver is a repo_dir equal to that intended home); otherwise one reason per line, rc 1.
# Contract: the header carries no control bytes; every key once, keys [a-z0-9_]; protocol_version 1; record
# project|mercury-project; project_id ^[a-z0-9][a-z0-9-]{0,39}$ == the expected id; state in {provisional, active,
# ready, needs-repo, archived}; created and (for active/ready/archived) finalized are ISO-8601 UTC stamps; created_by in
# {init, add-project, import, migrate}; project_name unless provisional; for active/ready/archived a repo_dir that is
# absolute after locator expansion, outside <home>/projects/, equal to the home only for id mercury, and (active/ready)
# an existing directory.
# 2026-09-18 — protocol_version: 1: fourth argument waives only repo existence for explicit destination preparation/repair.
mercury_project_validate() {
  local dir="$1" expect="${2:-}" f="$1/project.md" bad=0 line key dirp home id name state repo created ver rec origin fin repop header n seen=" " pending_home="${3:-}"
  [ -f "$f" ] && [ ! -L "$f" ] || { printf 'record missing: %s\n' "$f"; return 1; }
  dirp="$(cd "$dir" 2>/dev/null && pwd -P)" || { printf 'record directory unreadable: %s\n' "$dir"; return 1; }
  f="$dirp/project.md"
  if [ -n "$pending_home" ]; then home="$pending_home"; else home="$(cd "$dirp/../.." 2>/dev/null && pwd -P)"; fi
  [ -n "$expect" ] || expect="$(basename "$dirp")"
  # The validator reports errors on stdout. Redirect outside the command
  # substitution so helper warnings cannot become project fields.
  { header="$(mercury_record_header "$f")"; } 2>&1 || return 1
  [ -n "$header" ] || { printf 'empty header: %s\n' "$f"; return 1; }
  while IFS= read -r line; do
    case "$line" in
      *:*) key="${line%%:*}" ;;
      *) printf 'malformed header line: %s\n' "$line"; bad=1; continue ;;
    esac
    case "$key" in ''|*[!a-z0-9_]*) printf 'malformed header key: %s\n' "$key"; bad=1; continue ;; esac
    case "$seen" in *" $key "*) printf 'duplicate header key: %s\n' "$key"; bad=1 ;; esac
    seen="$seen$key "
  done <<< "$header"
  ver="$(mercury_record_raw_field "$f" protocol_version)"; rec="$(mercury_record_raw_field "$f" record)"; id="$(mercury_record_raw_field "$f" project_id)"
  name="$(mercury_record_raw_field "$f" project_name)"; state="$(mercury_record_raw_field "$f" state)"; created="$(mercury_record_raw_field "$f" created)"
  origin="$(mercury_record_raw_field "$f" created_by)"; fin="$(mercury_record_raw_field "$f" finalized)"; repo="$(mercury_project_field "$f" repo_dir)"
  # S5: a staged candidate resolves home-relative locators at its intended home, not the staging directory.
  if [ -n "$pending_home" ]; then
    case "$(mercury_record_raw_field "$f" repo_dir)" in
      '$MERCURY_HOME'|'$MERCURY_HOME/'*) repo="$pending_home$(mercury_record_raw_field "$f" repo_dir | sed 's/^\$MERCURY_HOME//')" ;;
    esac
  fi
  [ "$ver" = 1 ] || { printf 'unsupported protocol_version: %s\n' "${ver:-missing}"; bad=1; }
  case "$rec" in project|mercury-project) ;; *) printf 'unsupported record type: %s\n' "${rec:-missing}"; bad=1 ;; esac
  case "$id" in '') printf 'missing project_id\n'; bad=1 ;; *[!a-z0-9-]*|-*) printf 'malformed project_id: %s\n' "$id"; bad=1 ;; esac
  [ -z "$id" ] || [ "${#id}" -le 40 ] || { printf 'project_id too long: %s\n' "$id"; bad=1; }
  [ -z "$id" ] || [ "$id" = "$expect" ] || { printf 'project_id %s does not match its directory %s\n' "$id" "$expect"; bad=1; }
  case "$state" in provisional|active|ready|needs-repo|archived) ;; *) printf 'unsupported state: %s\n' "${state:-missing}"; bad=1 ;; esac
  mercury_record_is_iso "$created" || { printf 'created must be an ISO-8601 UTC stamp (YYYY-MM-DDTHH:MM:SSZ): %s\n' "${created:-missing}"; bad=1; }
  case "$origin" in init|add-project|import|migrate) ;; '') printf 'missing created_by (init, add-project, import or migrate)\n'; bad=1 ;; *) printf 'unsupported created_by: %s (init, add-project, import or migrate)\n' "$origin"; bad=1 ;; esac
  [ "$state" = provisional ] || [ -n "$name" ] || { printf 'missing project_name\n'; bad=1; }
  case "$state" in
    active|ready|archived)
      mercury_record_is_iso "$fin" || { printf 'finalized must be an ISO-8601 UTC stamp for state %s: %s\n' "$state" "${fin:-missing}"; bad=1; }
      case "$repo" in
        '') printf 'missing repo_dir\n'; bad=1 ;;
        /*)
          repop="$(cd "$repo" 2>/dev/null && pwd -P || printf '%s' "$repo")"
          case "$repop" in "$home/projects/"*|"$home/projects") printf 'repo_dir lies inside the record tree %s/projects/\n' "$home"; bad=1 ;; esac
          if [ "$repop" = "$home" ] && [ "$id" != mercury ]; then printf 'repo_dir equals the home %s (only id mercury may)\n' "$home"; bad=1; fi
          case "$state" in active|ready)
            if [ -n "$pending_home" ] && [ "$repop" = "$home" ]; then :   # the self record of a home that is being published
            else [ "${4:-}" = allow-missing-repo ] || [ -d "$repo" ] || { printf 'repo_dir does not exist (state %s needs an existing directory; use state needs-repo until it does): %s\n' "$state" "$repo"; bad=1; }; fi ;;
          esac ;;
        *) printf 'repo_dir must be absolute (or $HOME/, ~/, $MERCURY_HOME/ prefixed): %s\n' "$repo"; bad=1 ;;
      esac ;;
  esac
  [ "$bad" -eq 0 ]
}
# Enumeration. mercury_record_rows: the SELECTABLE rows (valid active/ready non-self records) as
# created<TAB>id<TAB>name<TAB>repo<TAB>state<TAB>dir, sorted by created then id (menu 2..N in creation order);
# mercury_record_pending: valid non-self records in every other state (provisional, needs-repo, archived) as
# id<TAB>state<TAB>name<TAB>repo (shown unnumbered, never launched); mercury_record_invalid: id<TAB>first reason
# for records that fail validation. Hidden entries and record-less directories (claims, archives) are skipped.
mercury_record_rows() { # HOME
  local d f id name repo state created
  for d in "$1"/projects/*/; do
    d="${d%/}"; [ -d "$d" ] || continue; f="$d/project.md"; [ -f "$f" ] || continue
    mercury_project_validate "$d" >/dev/null 2>&1 || continue
    id="$(mercury_record_raw_field "$f" project_id)"; [ "$id" != mercury ] || continue
    state="$(mercury_record_raw_field "$f" state)"; case "$state" in active|ready) ;; *) continue ;; esac
    name="$(mercury_record_raw_field "$f" project_name)"; repo="$(mercury_project_field "$f" repo_dir)"; created="$(mercury_record_raw_field "$f" created)"
    printf '%s\t%s\t%s\t%s\t%s\t%s\n' "$created" "$id" "$name" "$repo" "$state" "$d"
  done | LC_ALL=C sort -t "$(printf '\t')" -k1,1 -k2,2
}
mercury_record_pending() { # HOME
  local d f id name repo state
  for d in "$1"/projects/*/; do
    d="${d%/}"; [ -d "$d" ] || continue; f="$d/project.md"; [ -f "$f" ] || continue
    mercury_project_validate "$d" >/dev/null 2>&1 || continue
    id="$(mercury_record_raw_field "$f" project_id)"; [ "$id" != mercury ] || continue
    state="$(mercury_record_raw_field "$f" state)"; case "$state" in active|ready) continue ;; esac
    name="$(mercury_record_raw_field "$f" project_name)"; repo="$(mercury_project_field "$f" repo_dir)"
    printf '%s\t%s\t%s\t%s\n' "$id" "$state" "$name" "$repo"
  done | LC_ALL=C sort
}
mercury_record_invalid() { # HOME -> id<TAB>reason for records that fail validation
  local d reason
  for d in "$1"/projects/*/; do
    d="${d%/}"; [ -d "$d" ] && [ -f "$d/project.md" ] || continue
    if reason="$(mercury_project_validate "$d" 2>/dev/null)"; then continue; fi
    printf '%s\t%s\n' "$(basename "$d")" "$(printf '%s\n' "$reason" | head -n 1)"
  done
}
# mercury_home_boundary HOME -> 0 when HOME is a COMPLETE v2 home: marker content, the record tree and a valid self
# record (projects/mercury); otherwise one reason per line, rc 1. Read-only.
mercury_home_boundary() {
  local home="$1" bad=0 reason
  [ -f "$home/.mercury-home" ] || { printf 'marker missing: %s/.mercury-home\n' "$home"; return 1; }
  reason="$(mercury_home_marker_reason "$home")"
  [ -z "$reason" ] || { printf 'marker content unsupported: %s (expected exactly protocol_version: 1 and layout: 2)\n' "$reason"; bad=1; }
  [ -d "$home/projects" ] && [ ! -L "$home/projects" ] || { printf 'record tree missing: %s/projects/\n' "$home"; bad=1; }
  if [ -f "$home/projects/mercury/project.md" ]; then
    reason="$(mercury_project_validate "$home/projects/mercury" mercury 2>&1)" || { printf 'self record invalid: %s\n' "$(printf '%s' "$reason" | head -n 1)"; bad=1; }
  else printf 'self record missing: %s/projects/mercury/project.md\n' "$home"; bad=1; fi
  [ "$bad" -eq 0 ]
}
# 2026-09-22 — protocol_version: 1: project ids are unique; repositories may be shared.
mercury_record_slug() { # NAME -> id: lower-case, runs of anything but [a-z0-9] become one '-', trimmed, at most 40 characters
  printf '%s' "$1" | LC_ALL=C tr '[:upper:]' '[:lower:]' | LC_ALL=C tr -cs 'a-z0-9' '-' | sed 's/^-*//; s/-*$//' | cut -c1-40 | sed 's/-*$//'
}
# mercury_v2_registration_preflight HOME NAME REPO [FINALIZE_ID] -> stdout `id<TAB>repo_physical<TAB>home_physical`, rc 0; or the
# refusal reason, rc 2. READ-ONLY and complete: `import --dry-run` runs exactly this, and registration runs it before
# and again under the home lock, so a dry-run plan and the registration agree.
mercury_v2_registration_preflight() { # HOME NAME REPO [FINALIZE_ID]
  local home="$1" name="$2" repo="$3" fin="${4:-}" slug repop homep fstate fname
  [ -n "$name" ] || { printf 'project name is empty\n'; return 2; }
  # a shell pattern, not a line tool: a newline inside the value is a line separator to grep, a control byte to case
  case "$name" in *[[:cntrl:]]*) printf 'project name must not contain control bytes (tabs, newlines)\n'; return 2 ;; esac
  case "$repo" in *[[:cntrl:]]*) printf 'repo path must not contain control bytes (tabs, newlines)\n'; return 2 ;; esac
  case "$repo" in '') printf 'repo path is empty\n'; return 2 ;; /*) ;; *) printf 'repo path must be absolute: %s\n' "$repo"; return 2 ;; esac
  [ -d "$repo" ] || { printf 'repo directory does not exist: %s; create it before registering\n' "$repo"; return 2; }
  # S4: finalizing names an EXISTING provisional record - its immutable id is the target (the name's slug is only a
  # display name then); a new registration claims slug(name), which must not be a reserved id
  if [ -n "$fin" ]; then
    slug="$fin"
    [ -f "$home/projects/$fin/project.md" ] || { printf "project '%s' has no record at %s/projects/%s/project.md (nothing to finalize)\n" "$fin" "$home" "$fin"; return 2; }
    if ! fstate="$(mercury_project_validate "$home/projects/$fin" "$fin" 2>&1)"; then printf "project '%s' has an invalid record: %s\n" "$fin" "$(printf '%s' "$fstate" | head -n 1)"; return 2; fi
    fstate="$(mercury_record_raw_field "$home/projects/$fin/project.md" state)"; fname="$(mercury_record_raw_field "$home/projects/$fin/project.md" project_name)"
    # agentchange S2d-3 (R2): a ready record that still holds its provisional bootstrap roster is an unfinished
    # adoption - the one finalization retry admitted here (revalidated under the final locks); any other ready record
    # is finalized.
    if [ "$fstate" != provisional ] && ! { [ "$fstate" = ready ] && [ -f "$home/projects/$fin/state/roster.provisional.json" ] && [ ! -L "$home/projects/$fin/state/roster.provisional.json" ]; }; then
      printf "project '%s' is not provisional (state %s): already finalized as '%s' - nothing was written\n" "$fin" "$fstate" "$fname"; return 2
    fi
  else
    slug="$(mercury_record_slug "$name")"; [ -n "$slug" ] || { printf "project name '%s' has no usable slug characters\n" "$name"; return 2; }
    mercury_record_id_reserved "$slug" && { printf "project id '%s' is reserved (mercury, bootstrap and the provisional p-<stamp> form)\n" "$slug"; return 2; }
  fi
  repop="$(cd "$repo" 2>/dev/null && pwd -P)" || { printf 'repo directory unreadable: %s\n' "$repo"; return 2; }
  homep="$(cd "$home" 2>/dev/null && pwd -P)" || { printf 'home unreadable: %s\n' "$home"; return 2; }
  case "$repop" in "$homep/projects/"*|"$homep/projects") printf "repo '%s' lies inside the record tree %s/projects/ - a repository is never a project collab\n" "$repo" "$home"; return 2 ;; esac
  [ "$repop" != "$homep" ] || { printf "repo '%s' is the Mercury home itself (only the self record may)\n" "$repo"; return 2; }
  if [ -z "$fin" ] && { [ -e "$home/projects/$slug" ] || [ -L "$home/projects/$slug" ]; }; then
    if [ -f "$home/projects/$slug/project.md" ]; then printf "project id '%s' already registered at %s/projects/%s\n" "$slug" "$home" "$slug"
    else printf "project id '%s' is already claimed at %s/projects/%s (an interrupted registration? remove the empty directory to retry)\n" "$slug" "$home" "$slug"; fi
    return 2
  fi
  printf '%s\t%s\t%s\n' "$slug" "$repop" "$homep"
}
# S4 (2026-09-18 - protocol_version: 1): the reserved ids - the static menu ids and the form the launcher
# mints for an unnamed new project (p-<YYYYMMDD-HHMMSS>[-n]); shared by registration, the launcher and the migration.
mercury_record_id_reserved() { # ID -> 0 when reserved
  case "$1" in mercury|bootstrap|p-[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]-[0-9][0-9][0-9][0-9][0-9][0-9]*) return 0 ;; esac
  return 1
}

# Operational entry points require a supported, complete home. Read-only; callers choose the actual
# launch/registration root before calling. Maintenance tools do not call this gate.
mercury_operational_home() { # ROOT TOOL -> status 2 with a concrete repair route, or 0
  local home="$1" tool="${2:-mercury}" reason
  if [ ! -e "$home" ] && [ ! -L "$home" ]; then
    printf '%s: Mercury home is missing: %s; initialize explicitly with: mercury init %q --layout v2\n' "$tool" "$home" "$home" >&2; return 2
  fi
  if [ ! -d "$home" ]; then
    printf '%s: Mercury home is not a directory (or is a broken link): %s; repair this path before initialization or migration\n' "$tool" "$home" >&2; return 2
  fi
  if [ ! -e "$home/.mercury-home" ] && [ ! -L "$home/.mercury-home" ]; then
    printf '%s: legacy home at %s; nothing was written. Review migration with: MERCURY_HOME=%q mercury migrate layout --dry-run\n' "$tool" "$home" "$home" >&2; return 2
  fi
  if ! mercury_home_marker_supported "$home"; then
    printf '%s: unsupported .mercury-home marker at %s: %s; update Mercury or restore the marker\n' "$tool" "$home" "$(mercury_home_marker_reason "$home")" >&2; return 2
  fi
  if ! reason="$(mercury_home_boundary "$home" 2>&1)"; then
    printf '%s: incomplete home at %s: %s; repair explicitly with: mercury init %q --layout v2\n' "$tool" "$home" "$reason" "$home" >&2; return 2
  fi
}
