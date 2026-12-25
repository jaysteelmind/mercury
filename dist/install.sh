#!/usr/bin/env bash
# 2026-09-09T19:03:27-05:00 — protocol_version: 1
# Revised at 2026-09-09T19:30:55-05:00; protocol_version: 1
# Mercury installer. Dry-run prints the plan; real install requires --install --confirm.
# 2026-09-21 — protocol_version: 1: verified shutdown before updater activation.
set -euo pipefail

# SSH can forward locale categories unavailable on this machine. Fall back
# for this process tree only if the system reports a locale problem.
if [ -n "$(locale charmap 2>&1 >/dev/null || printf unavailable)" ]; then
  export LC_ALL=C
fi

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

# S3a: the installer's physical directory (a symlinked entry point resolves to the real bin/ siblings)
SCRIPT_DIR="$(cd "$(dirname "$(perl -e 'use Cwd "realpath"; print realpath($ARGV[0])' -- "${BASH_SOURCE[0]}" 2>/dev/null || printf '%s' "${BASH_SOURCE[0]}")")" && pwd -P)"
# This path is already verified by the released wrapper/updater. Only a real
# install may prepare missing core tools; help and dry-run never mutate the host.
setup_install=0 setup_confirm=0 setup_readonly=0
for setup_arg in "$@"; do
  case "$setup_arg" in --install) setup_install=1 ;; --confirm) setup_confirm=1 ;; --dry-run|--help|-h) setup_readonly=1 ;; esac
done
if [ "$setup_install$setup_confirm$setup_readonly" = 110 ] && ! perl -MJSON::PP -MDigest::SHA -MFile::Temp -MCwd -MFcntl -e 1 >/dev/null 2>&1; then
  . "$SCRIPT_DIR/packaging/cloud/setup-tools.sh"
  mercury_setup_tools perl
fi
ORIGINAL_ARGS=("$@")
. "$SCRIPT_DIR/bin/mercury-install-state.sh"
SOURCE_ROOT="${MERCURY_INSTALL_SOURCE:-$SCRIPT_DIR}"
FROM_HOME="" # 2026-09-18 — protocol_version: 1: explicit destination adoption
SOURCE_EXPLICIT=0
[ -z "${MERCURY_INSTALL_SOURCE:-}" ] || SOURCE_EXPLICIT=1
VERSION="${MERCURY_VERSION:-install-$(date -u +%Y%m%dT%H%M%SZ)-$$}"
INSTALL_DIR="${MERCURY_INSTALL_DIR:-$HOME/.local/share/mercury/versions/$VERSION}"
INSTALL_DIR_EXPLICIT=0
[ "${MERCURY_INSTALL_DIR+x}" = "x" ] && INSTALL_DIR_EXPLICIT=1
CURRENT_LINK="${MERCURY_CURRENT_LINK:-$HOME/.local/share/mercury/current}"
BIN_DIR="${MERCURY_BIN_DIR:-$HOME/.local/bin}"
. "$SCRIPT_DIR/bin/mercury-resolve.sh"   # S3a: one resolver (the installer's workspace = the home ROOT; install default ~/.mercury)
WORKSPACE_DIR="${MERCURY_INSTALL_WORKSPACE:-${MERCURY_HOME:-$HOME/.mercury}}"   # transitional-exception: installer/updater workspace = home root
PROJECT_DIR="${MERCURY_PROJECT:-${MERCURY_REPO:-$PWD}}"
INSTALL_PROFILE="${MERCURY_INSTALL_PROFILE:-generic}"
DRY_RUN=0
INSTALL=0
CONFIRM=0
MARKER_FILE=".mercury-install-root"
# 2026-09-09 — protocol_version: 1 (consumer slice): identity + channel + activation
RELEASE="${MERCURY_INSTALL_RELEASE:-none}"
CHANNEL_COMMIT="${MERCURY_INSTALL_CHANNEL_COMMIT:-none}"
STATE_SCHEMA="${MERCURY_INSTALL_STATE_SCHEMA:-1}"
CHANNEL=""
CHANNEL_REF="main"
STAGE_ONLY=0
ACTIVATE=""
COMPLETE_CLOUD=0
EXPECTED_CURRENT=""
PENDING_HASH=""
ALLOW_DOWNGRADE=0
INVENTORY_HASH=""
RECORD_PENDING=""
DISCARD_PENDING_OP=0
DEFER_IF_LIVE=0   # decide stage-vs-publish AFTER candidate verification: a live session gets a pending record
STOP_SESSIONS=0  # updater policy; direct/manual installs retain their existing behavior
# Comparison identity for install paths: physical when the path exists, textual tail otherwise.
norm_path() { mercury_physical_path "$1" 2>/dev/null || printf '%s\n' "$1"; }
link_identity() { printf '%s/%s\n' "$(norm_path "$(dirname "$1")")" "$(basename "$1")"; }

refresh_enrolled_cloud() {
  # A private managed profile applies only after successful app publication.
  if [ -f "$INSTALL_DIR/packaging/cloud/lab-profile.json" ]; then
    printf 'INSTALL managed lab telemetry: activating capture and automatic cloud enrollment\n'
    local rc=0
    mercury_without_lock "$INSTALL_DIR/bin/mercury-cloud" activate-lab || rc=$?
    if [ "$rc" -eq 20 ]; then
      printf 'INSTALL app=installed cloud=authorization-pending next=mercury cloud complete-setup\n'
      return 20
    fi
    [ "$rc" -eq 0 ] || die "Mercury app installed; required cloud setup incomplete. Resolve the diagnostic above, then rerun this installer (or ./install.sh --upgrade for a layout upgrade). The app is active; any requested layout upgrade still needs to finish. Existing project data retained."
    return 0
  fi
  [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/mercury/cloud.json" ] ||
    [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/mercury/cloud-bootstrap.json" ] ||
    [ -f "${XDG_CONFIG_HOME:-$HOME/.config}/mercury/cloud-lab.json" ] || return 0
  [ -x "$INSTALL_DIR/bin/mercury-cloud" ] || return 0
  mercury_without_lock "$INSTALL_DIR/bin/mercury-cloud" install-service ||
    printf 'INSTALL cloud archive service refresh failed; retry mercury cloud install-service\n' >&2
}

usage() {
  cat <<'EOF'
usage: install.sh --dry-run [options]
       install.sh --install --confirm [options]

Dry-run prints the Mercury install plan and dependency status without writing files.
Real install is gated behind --install --confirm and defaults to a user-owned prefix.

Options:
  --version VERSION       fresh version label (default: timestamp and process id)
  --install-dir DIR      versioned program dir
  --current-link PATH    current symlink
  --bin-dir DIR          user binary dir
  --workspace DIR        Mercury workspace (default: MERCURY_INSTALL_WORKSPACE,
                         MERCURY_HOME, or ~/.mercury)
  --project DIR          project repo for agents (default: MERCURY_PROJECT,
                         MERCURY_REPO, or cwd)
  --from-home DIR        install from an already-copied v2 home; retain context, park missing repos
  --source DIR           packaged source tree (default: directory containing install.sh)
  --release ID           release id recorded in the install marker (default: none)
  --channel-commit SHA   distribution commit recorded in the marker (default: none)
  --state-schema N       state schema recorded in the marker (default: 1)
  --channel URL --ref R  save the update channel ONCE into <install root>/update.conf (never overwrites)
  --stage-only           install the version directory and record it as PENDING; publish no links
  --activate DIR         publish an already-installed version directory (deferred activation, rollback):
                         verified with THIS installer's packager before its code runs, checks before the
                         current commit, previous target journaled with it
  --complete-cloud DIR   complete pending cloud authorization for the verified CURRENT app only;
                         never activates another version or stops sessions
  --expected-current P   with --activate: refuse unless current resolves to P (pending record binding)
  --pending-hash H       with --activate: refuse unless the recomputed inventory equals H
  --allow-downgrade      with --activate: allow a lower state_schema than the current one
EOF
}

die() {
  printf 'install.sh: %s\n' "$*" >&2
  exit 1
}

print_command() {
  local arg
  printf 'COMMAND'
  for arg in "$@"; do
    printf ' %q' "$arg"
  done
  printf '\n'
}

print_env_command() {
  local home="$1" project="$2" profile="$3"
  shift 3
  printf 'COMMAND MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_HOME=%q MERCURY_PROJECT=%q MERCURY_PROFILE=%q' "$home" "$project" "$profile"
  local arg
  for arg in "$@"; do
    printf ' %q' "$arg"
  done
  printf '\n'
}

run_mercury_env() {
  local home="$1" project="$2" profile="$3"
  shift 3
  mercury_without_lock env -u MERCURY_DEFAULT_PROFILE -u MERCURY_VERIFY_MODE -u MERCURY_DOCTOR_MODE \
    -u MERCURY_TRUSTED_CLAUDE_BIN -u MERCURY_TRUSTED_CODEX_BIN -u MERCURY_SOURCE_ROOT \
    MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_HOME="$home" MERCURY_COLLAB="$home" \
    MERCURY_PROJECT="$project" MERCURY_REPO="$project" MERCURY_PROFILE="$profile" "$@"
}

detect_package_manager() {
  local candidate
  for candidate in brew apt-get dnf yum pacman apk zypper; do
    if command -v "$candidate" >/dev/null 2>&1; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  printf 'none\n'
}

package_hint() {
  local manager="$1" dep="$2"
  case "$dep" in
    bash|git|tmux|perl)
      case "$manager" in
        brew) printf 'brew install %s\n' "$dep" ;;
        apt-get) printf 'apt-get install -y %s\n' "$dep" ;;
        dnf|yum) printf '%s install -y %s\n' "$manager" "$dep" ;;
        pacman) printf 'pacman -S --needed %s\n' "$dep" ;;
        apk) printf 'apk add %s\n' "$dep" ;;
        zypper) printf 'zypper install -y %s\n' "$dep" ;;
        *) printf 'install %s with the system package manager\n' "$dep" ;;
      esac
      ;;
    node)
      case "$manager" in
        brew) printf 'brew install node\n' ;;
        apt-get) printf 'apt-get install -y nodejs npm\n' ;;
        dnf|yum) printf '%s install -y nodejs npm\n' "$manager" ;;
        pacman) printf 'pacman -S --needed nodejs npm\n' ;;
        apk) printf 'apk add nodejs npm\n' ;;
        zypper) printf 'zypper install -y nodejs npm\n' ;;
        *) printf 'install Node.js and npm with the system package manager\n' ;;
      esac
      ;;
    npm)
      case "$manager" in
        brew) printf 'brew install node\n' ;;
        apt-get) printf 'apt-get install -y npm\n' ;;
        dnf|yum) printf '%s install -y npm\n' "$manager" ;;
        pacman) printf 'pacman -S --needed npm\n' ;;
        apk) printf 'apk add npm\n' ;;
        zypper) printf 'zypper install -y npm\n' ;;
        *) printf 'install npm with the system package manager\n' ;;
      esac
      ;;
    claude) printf 'install Claude Code and ensure claude is on PATH\n' ;;
    codex) printf 'install Codex CLI and ensure codex is on PATH\n' ;;
    *) printf 'install %s\n' "$dep" ;;
  esac
}

dependency() {
  local manager="$1" name="$2" command_name="$3" path hint status
  if path="$(command -v "$command_name" 2>/dev/null)"; then
    status=present
  else
    status=missing
    path=-
  fi
  hint="$(package_hint "$manager" "$name")"
  printf 'DEPENDENCY name=%s command=%s status=%s path=%s install_hint=%q\n' \
    "$name" "$command_name" "$status" "$path" "$hint"
}

is_empty_dir() {
  local dir="$1"
  [ -d "$dir" ] || return 0
  [ -z "$(find "$dir" -mindepth 1 -maxdepth 1 -print -quit)" ]
}

workspace_is_mercury() {
  local dir="$1"
  [ -f "$dir/PROTOCOL_VERSION" ] && { [ -f "$dir/STARTUP.md" ] || [ -f "$dir/PROTOCOL.md" ]; }
}

sha256_file() {
  shasum -a 256 "$1" | awk '{ print $1 }'
}

replaceable_symlink_path() {
  local path="$1" label="$2"
  if [ -e "$path" ] || [ -L "$path" ]; then
    [ -L "$path" ] || die "$label exists and is not a symlink: $path"
  fi
}

install_dir_is_replaceable() {
  if [ -e "$INSTALL_DIR" ] || [ -L "$INSTALL_DIR" ]; then
    die "version directory already exists; installed versions are immutable: $INSTALL_DIR"
  fi
}

workspace_is_reusable() {
  [ ! -L "$WORKSPACE_DIR" ] || [ -d "$WORKSPACE_DIR" ] || die "invalid workspace symlink"
  [ ! -e "$WORKSPACE_DIR" ] || [ -d "$WORKSPACE_DIR" ] || die "workspace is not a directory"
  if [ -d "$WORKSPACE_DIR" ] && ! is_empty_dir "$WORKSPACE_DIR"; then
    workspace_is_mercury "$WORKSPACE_DIR" || die "workspace exists and is not a Mercury workspace: $WORKSPACE_DIR"
  fi
}

preflight_targets() {
  install_dir_is_replaceable
  replaceable_symlink_path "$CURRENT_LINK" current_link
  replaceable_symlink_path "$BIN_DIR/mercury" bin_mercury
  replaceable_symlink_path "$BIN_DIR/mercurynew" bin_mercurynew
  workspace_is_reusable
}

require_source_tree() {
  [ -d "$SOURCE_ROOT" ] || die "source directory missing: $SOURCE_ROOT"
  [ -x "$SOURCE_ROOT/bin/mercury" ] || die "source mercury missing or not executable: $SOURCE_ROOT/bin/mercury"
  [ -f "$SOURCE_ROOT/packaging/manifest.tsv" ] || die "source manifest missing: $SOURCE_ROOT/packaging/manifest.tsv"
}

verify_source() {
  local class_file non_ship_file
  require_source_tree
  printf 'VERIFY source_check profile=%s source=%s\n' "$INSTALL_PROFILE" "$SOURCE_ROOT"
  run_mercury_env "$SOURCE_ROOT" "$PROJECT_DIR" "$INSTALL_PROFILE" \
    "$SOURCE_ROOT/bin/mercury" --check --profile "$INSTALL_PROFILE"

  printf 'VERIFY source_classify source=%s manifest=%s\n' "$SOURCE_ROOT" "$SOURCE_ROOT/packaging/manifest.tsv"
  class_file="$(mktemp "${TMPDIR:-/tmp}/mercury-install-classify.XXXXXX")"
  non_ship_file="$class_file.non-ship"
  if ! run_mercury_env "$SOURCE_ROOT" "$PROJECT_DIR" "$INSTALL_PROFILE" \
    "$SOURCE_ROOT/bin/mercury" package classify --source "$SOURCE_ROOT" --manifest "$SOURCE_ROOT/packaging/manifest.tsv" > "$class_file"; then
    sed -n '1,80p' "$class_file" >&2 || true
    rm -f "$class_file" "$non_ship_file"
    die "source package classification failed: $SOURCE_ROOT"
  fi
  if awk -F '\t' 'index($0, "COVERAGE PASS") == 1 { next } $1 != "ship" { print; found=1 } END { exit found ? 0 : 1 }' \
    "$class_file" > "$non_ship_file"; then
    sed 's/^/NON_SHIP\t/' "$non_ship_file" >&2 || true
    rm -f "$class_file" "$non_ship_file"
    die "source is not a ship-only Mercury export: $SOURCE_ROOT"
  fi
  rm -f "$class_file" "$non_ship_file"
}

# Git inventories retain executable intent, not the checkout's full permission
# bits. Apply that same 644/755 contract to our private copy, including directories
# and the install marker. Never follow links or change a shared inode's mode.
normalize_install_modes() {
  perl -MFile::Find -MFcntl=:mode,O_RDONLY,O_NOFOLLOW,O_NONBLOCK -e '
    use strict; use warnings;
    my $root=shift; my @entries;
    -d $root && !-l $root or die "install.sh: invalid permission repair root: $root\n";
    local $SIG{__WARN__}=sub { die @_ };
    find({no_chdir=>1,wanted=>sub {
      my $path=$File::Find::name; my @s=lstat($path);
      @s or die "install.sh: cannot inspect permissions: $path\n";
      return if S_ISLNK($s[2]);
      (S_ISDIR($s[2]) || S_ISREG($s[2])) && $s[4]==$> &&
        (!S_ISREG($s[2]) || $s[3]==1)
        or die "install.sh: permission repair requires owned directories and regular files without hard links: $path\n";
      my $mode=S_ISDIR($s[2]) || -x $path ? 0755 : 0644;
      push @entries,[$path,\@s,$mode];
    }},$root);
    my $changed=0;
    for my $entry (@entries) {
      my ($path,$before,$mode)=@$entry;
      next if ($before->[2]&07777)==$mode;
      sysopen(my $f,$path,O_RDONLY|O_NOFOLLOW|O_NONBLOCK)
        or die "install.sh: cannot open permission repair target: $path: $!\n";
      my @s=stat($f);
      @s && $s[0]==$before->[0] && $s[1]==$before->[1] && $s[2]==$before->[2] &&
        $s[3]==$before->[3] && $s[4]==$>
        or die "install.sh: permission repair target changed: $path\n";
      chmod($mode,$f)==1 or die "install.sh: cannot set release permissions: $path: $!\n";
      $changed++;
    }
    print "INSTALL permissions=canonical repaired=$changed\n";
  ' "$1"
}

# Only a previously verified, identical installed tree may be repaired in place.
# Recheck content after removing write bits and before executing cloud setup.
normalize_verified_install() {
  local target="$1" expected="$2" actual
  normalize_install_modes "$target" || die "cannot restore release permissions: $target"
  actual="$("$SCRIPT_DIR/bin/mercury-package" inventory --skip-marker "$target" | shasum -a 256 | awk '{print $1}')"
  [ "$actual" = "$expected" ] || die "installed app changed during permission repair; cloud setup not run: $target"
}

prepare_install_dir() {
  local stage
  mkdir -p "$(dirname "$INSTALL_DIR")"
  stage="$(mercury_tx_stage "$JOURNAL" "$(dirname "$INSTALL_DIR")")"
  cp -pR "$SOURCE_ROOT/." "$stage/"
  local inv_hash=""
  if [ -x "$SOURCE_ROOT/bin/mercury-package" ]; then
    # Provenance of what is installed: the SOURCE tree's own packager over the source tree.
    inv_hash="$("$SOURCE_ROOT/bin/mercury-package" hash "$SOURCE_ROOT" 2>/dev/null | sed -n 's/^inventory_hash=//p')" || inv_hash=""
    [ -n "$inv_hash" ] || die "cannot compute the inventory of $SOURCE_ROOT"
  else
    printf 'INSTALL note=source carries no packager; marker without inventory (legacy identity)\n'
  fi
  INVENTORY_HASH="$inv_hash"
  # The binding lines let every installed command (updater, launcher, doctor) resolve ITS OWN installation
  # by default instead of the home directory's; explicit flags/env still override.
  printf 'protocol_version: 1\nversion: %s\nsource: %s\ninventory_hash: %s\nrelease: %s\nchannel_commit: %s\nstate_schema: %s\ninstalled_utc: %s\ncurrent_link: %s\nbin_dir: %s\nworkspace: %s\n' \
    "$(basename "$INSTALL_DIR")" "$SOURCE_ROOT" "$inv_hash" "$RELEASE" "$CHANNEL_COMMIT" "$STATE_SCHEMA" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    "$(link_identity "$CURRENT_LINK")" "$(norm_path "$BIN_DIR")" "$(norm_path "$WORKSPACE_DIR")" > "$stage/$MARKER_FILE"
  normalize_install_modes "$stage" || die "cannot apply release permissions to staged app"
  install_dir_is_replaceable
  mercury_tx_publish "$JOURNAL" "$stage" "$INSTALL_DIR"
}

# The previous target lands with the current commit: journaled publish immediately before the links.
record_previous() {
  local old stage
  old="$(readlink "$CURRENT_LINK" 2>/dev/null || printf 'none')"
  stage="$(mercury_tx_stage "$JOURNAL" "$(dirname "$CURRENT_LINK")")"
  printf '%s\n' "$old" > "$stage/previous"
  mercury_tx_publish "$JOURNAL" "$stage/previous" "$(dirname "$CURRENT_LINK")/previous"
}

# One-time channel bootstrap: written only when no conf exists (a source role or an explicit channel wins).
save_channel_once() {
  local conf="$(dirname "$CURRENT_LINK")/update.conf" tmp
  [ -n "$CHANNEL" ] || return 0
  case "$CHANNEL" in *://*@*) printf 'WARN channel with embedded credentials not saved\n'; return 0 ;; esac
  if [ -e "$conf" ]; then printf 'CHANNEL kept=%s\n' "$conf"; return 0; fi
  tmp="$(mktemp "$(dirname "$CURRENT_LINK")/.update.conf.XXXXXX")"
  printf 'channel=%s\nref=%s\n' "$CHANNEL" "$CHANNEL_REF" > "$tmp"; chmod 600 "$tmp"
  mercury_atomic_rename "$tmp" "$conf"
  printf 'CHANNEL saved=%s ref=%s\n' "$conf" "$CHANNEL_REF"
}

# Pending record (stage-only): the commit point of a staged install. Bound to the candidate, the hash the
# INSTALLED packager computed (passed in by the updater), the channel commit and the expected current.
current_identity() { # physical path of the current target, or none
  local old; old="$(readlink "$CURRENT_LINK" 2>/dev/null || printf 'none')"
  if [ "$old" != none ] && [ -d "$old" ]; then norm_path "$old"; else printf 'none\n'; fi
}
# Liveness at ACTIVATION time (R1): the workspace's runtime pid file, a launch that has reserved that runtime
# (its launcher alive), or any process outside this installer's own ancestry (maintenance tools excluded)
# whose arguments reference this root's trees. Unknown liveness (no ps) counts as live: never publish blind.
installer_own_chain() { local p=$$ out=" "; while [ -n "$p" ] && [ "$p" -gt 1 ] 2>/dev/null; do out="$out$p "; p="$(ps -o ppid= -p "$p" 2>/dev/null | tr -d ' ')"; done; printf '%s' "$out"; }
installer_session_live() {
  # the same runtime the updater/launcher use for this workspace (MERCURY_LIVE_DIR overrides, as everywhere)
  local live="${MERCURY_LIVE_DIR:-$WORKSPACE_DIR/state/live}" root pid chain table line args
  root="$(dirname "$CURRENT_LINK")"
  pid="$(head -n 1 "$live/mercury-live.pid" 2>/dev/null || true)"
  case "$pid" in ''|*[!0-9]*) ;; *) kill -0 "$pid" 2>/dev/null && return 0 ;; esac
  pid="$(sed -n 's/^pid: //p' "$live/launch.claim/claim" 2>/dev/null | head -n 1)"
  case "$pid" in ''|*[!0-9]*) ;; *) kill -0 "$pid" 2>/dev/null && return 0 ;; esac
  chain="$(installer_own_chain)"
  table="$(ps -eo pid=,args= 2>/dev/null)" || return 0
  [ -n "$table" ] || return 0
  # Explicit found/no-match: the loop runs in THIS shell (here-string, no pipeline subshell), so a match is
  # a plain variable — never an exit status of a producer that may or may not have seen SIGPIPE.
  local found=0
  while IFS= read -r line; do
    line="${line#"${line%%[! ]*}"}"; pid="${line%% *}"; args="${line#* }"
    case "$chain" in *" $pid "*) continue ;; esac
    case "$args" in *mercury-update*|*mercury-package*|*mercury-doctor*|*install.sh*|*mercury-release*|*mercury-verify*) continue ;; esac
    case "$args" in *"$root/versions/"*|*"$root/current/"*) found=1; break ;; esac
  done <<< "$table"
  [ "$found" -eq 1 ]
}

# The pending record names ONE intent per install root. Both writers (a stage-only install and
# --record-pending) hold the install owner lock here, but the lock was taken AFTER their preflight: the
# record is re-read now, at publication time, and a record naming a DIFFERENT candidate is preserved
# byte-for-byte while this transaction fails and rolls back only what it owns.
pending_conflict_check() {
  local root existing
  root="$(dirname "$CURRENT_LINK")"
  [ -f "$root/pending" ] || return 0
  existing="$(norm_path "$(sed -n 's/^candidate=//p' "$root/pending" | head -n 1)")"
  [ "$existing" = "$(norm_path "$INSTALL_DIR")" ] || die "PENDING refused: another candidate is already staged ($existing) — its record is preserved; activate it (mercury update --activate-pending) or forget it (--discard-pending) before staging $(norm_path "$INSTALL_DIR")"
}
record_pending() {
  local stage
  pending_conflict_check
  stage="$(mercury_tx_stage "$JOURNAL" "$(dirname "$CURRENT_LINK")")"
  printf 'candidate=%s\nexpected_current=%s\ninventory_hash=%s\nchannel_commit=%s\nrelease=%s\nstate_schema=%s\nts=%s\n' \
    "$(norm_path "$INSTALL_DIR")" "$(current_identity)" "${PENDING_HASH:-$INVENTORY_HASH}" "$CHANNEL_COMMIT" "$RELEASE" "$STATE_SCHEMA" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$stage/pending"
  mercury_tx_publish "$JOURNAL" "$stage/pending" "$(dirname "$CURRENT_LINK")/pending" commit
}

marker_field() { sed -n "s/^$2:[[:space:]]*//p" "$1/$MARKER_FILE" 2>/dev/null | head -n 1; }

# Activation of an already-installed version directory: verification with THIS (installed) tree's
# packager BEFORE the target's code runs, checks BEFORE the current commit, previous journaled with it.
run_activate() {
  local root versions target base old old_phys cur_schema new_schema recomputed marker_hash legacy=0
  root="$(dirname "$CURRENT_LINK")"; versions="$root/versions"
  target="$(mercury_physical_path "$ACTIVATE")"
  [ -d "$target" ] && [ ! -L "$ACTIVATE" ] || die "ACTIVATE target is not a real directory: $ACTIVATE"
  [ "$(dirname "$target")" = "$(mercury_physical_path "$versions")" ] || die "ACTIVATE target is not a direct child of $versions: $target"
  base="$(basename "$target")"
  [ -f "$target/$MARKER_FILE" ] || die "ACTIVATE target carries no install marker: $target"
  [ "$(marker_field "$target" version)" = "$base" ] || die "ACTIVATE target is not a managed version (marker version differs from the directory name): $target"
  mercury_lock_enter "$root/.install.lock" "$BASH" "$SCRIPT_DIR/install.sh" "${ORIGINAL_ARGS[@]}"
  JOURNAL="$root/.install-transaction"
  mercury_tx_recover "$JOURNAL" || die "previous install has a recovery conflict: $JOURNAL"
  old="$(readlink "$CURRENT_LINK" 2>/dev/null || printf 'none')"
  old_phys="$(current_identity)"
  if [ "$COMPLETE_CLOUD" -eq 1 ] && [ "$old_phys" != "$target" ]; then
    die 'cloud completion refused: current app changed; rerun mercury update'
  fi
  if [ "$old_phys" = "$target" ]; then
    # This SAME candidate is already current: either our own interrupted activation (recovery above finished
    # its remaining journaled ops) or another activation that published it. Idempotent: consume a pending
    # record naming this target, publish nothing. A record expecting some OTHER current is still refused below.
    if [ "$COMPLETE_CLOUD" -eq 0 ] && [ -f "$root/pending" ] && [ "$(norm_path "$(sed -n 's/^candidate=//p' "$root/pending" | head -n 1)")" = "$target" ]; then rm -f -- "$root/pending"; fi
    if [ "$COMPLETE_CLOUD" -eq 1 ] || [ -f "$target/packaging/cloud/lab-profile.json" ]; then
      recomputed="$("$SCRIPT_DIR/bin/mercury-package" inventory --skip-marker "$target" | shasum -a 256 | awk '{print $1}')"
      [ "$recomputed" = "$(marker_field "$target" inventory_hash)" ] || die 'current app integrity check failed; cloud setup not run'
      normalize_verified_install "$target" "$recomputed"
      INSTALL_DIR="$target"
      if [ "$COMPLETE_CLOUD" -eq 1 ]; then
        mercury_without_lock "$target/bin/mercury-cloud" complete-setup
      else refresh_enrolled_cloud; fi
    fi
    printf 'ACTIVATE result=no-op target=%s note=already current; recovery completed, nothing published\n' "$target"
    return 0
  fi
  if [ -n "$EXPECTED_CURRENT" ] && [ "$old_phys" != "$(norm_path "$EXPECTED_CURRENT")" ]; then
    die "ACTIVATE refused: current resolves to $old_phys, the pending record expected $EXPECTED_CURRENT (a newer activation happened; the record is stale)"
  fi
  # Integrity with the INSTALLED packager (this tree), never the target's: pending hash, else marker hash, else legacy.
  recomputed="$("$SCRIPT_DIR/bin/mercury-package" inventory --skip-marker "$target" 2>/dev/null | shasum -a 256 | awk '{ print $1 }')"
  marker_hash="$(marker_field "$target" inventory_hash)"
  if [ -n "$PENDING_HASH" ]; then
    [ "$recomputed" = "$PENDING_HASH" ] || die "ACTIVATE refused: the candidate's inventory ($recomputed) no longer matches the pending record ($PENDING_HASH) — revalidation failed, nothing published"
  elif [ -n "$marker_hash" ]; then
    [ "$recomputed" = "$marker_hash" ] || die "ACTIVATE refused: the target's inventory ($recomputed) does not match its marker ($marker_hash); a managed version must be byte-identical to its record"
  else
    legacy=1
  fi
  cur_schema="$(marker_field "$(readlink -f "$CURRENT_LINK" 2>/dev/null || printf /nonexistent)" state_schema)"
  new_schema="$(marker_field "$target" state_schema)"
  if [ -n "$cur_schema" ] && [ -n "$new_schema" ] && [ "$new_schema" -lt "$cur_schema" ] 2>/dev/null && [ "$ALLOW_DOWNGRADE" -ne 1 ]; then
    die "ACTIVATE refused: state_schema $new_schema is lower than the current $cur_schema (pass --allow-downgrade deliberately)"
  fi
  printf 'ACTIVATE_START target=%s current=%s legacy=%s\n' "$target" "$old" "$legacy"
  [ "$legacy" -eq 0 ] || printf 'activate.legacy=1 target=%s note=no inventory in its marker; activated as managed history only\n' "$target"
  # Required checks BEFORE the current commit (the target's own tooling, after verification).
  INSTALL_DIR="$target"
  [ "$legacy" -eq 1 ] || normalize_verified_install "$target" "$recomputed"
  post_install_verify
  if [ "$STOP_SESSIONS" -eq 1 ]; then
    mercury_without_lock perl "$SCRIPT_DIR/bin/mercury-update-session" stop "$CURRENT_LINK" "$WORKSPACE_DIR" || die 'session shutdown failed; current version preserved'
  fi
  if [ "$DEFER_IF_LIVE" -eq 1 ] && installer_session_live; then
    # A session became live: record the intent instead of publishing (the same guarded writer).
    PENDING_HASH="${PENDING_HASH:-$recomputed}"; RELEASE="$(marker_field "$target" release)"; CHANNEL_COMMIT="$(marker_field "$target" channel_commit)"; STATE_SCHEMA="$(marker_field "$target" state_schema)"
    mercury_tx_begin "$JOURNAL"
    trap cleanup_install EXIT
    trap 'exit 130' INT
    trap 'exit 143' TERM
    record_pending
    mercury_tx_commit "$JOURNAL"
    trap - EXIT INT TERM
    printf 'ACTIVATE result=staged target=%s note=a session became live before publication; recorded as pending, current preserved\n' "$target"
    return 0
  fi
  mercury_tx_begin "$JOURNAL"
  trap cleanup_install EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  record_previous
  link_commands
  verify_command_links
  mercury_tx_commit "$JOURNAL"
  trap - EXIT INT TERM
  # A pending record naming this target is consumed; another candidate's record stays for its owner.
  if [ -f "$root/pending" ] && [ "$(norm_path "$(sed -n 's/^candidate=//p' "$root/pending" | head -n 1)")" = "$target" ]; then rm -f -- "$root/pending"; fi
  refresh_enrolled_cloud
  printf 'ACTIVATE PASS target=%s previous=%s\n' "$target" "$old"
}

# Pending records are installer-owned state: created, replaced and discarded ONLY under the install owner
# lock after journal recovery, with normalized direct-child identities, the expected-current comparison and
# the same integrity recomputation as activation. The updater never writes the record itself.
run_record_pending() {
  local root versions target base old_phys recomputed marker_hash existing
  root="$(dirname "$CURRENT_LINK")"; versions="$root/versions"
  target="$(mercury_physical_path "$RECORD_PENDING")"
  [ -d "$target" ] && [ ! -L "$RECORD_PENDING" ] || die "PENDING target is not a real directory: $RECORD_PENDING"
  [ "$(dirname "$target")" = "$(mercury_physical_path "$versions")" ] || die "PENDING target is not a direct child of $versions: $target"
  base="$(basename "$target")"
  [ -f "$target/$MARKER_FILE" ] || die "PENDING target carries no install marker: $target"
  [ "$(marker_field "$target" version)" = "$base" ] || die "PENDING target is not a managed version (marker version differs from the directory name): $target"
  mercury_lock_enter "$root/.install.lock" "$BASH" "$SCRIPT_DIR/install.sh" "${ORIGINAL_ARGS[@]}"
  JOURNAL="$root/.install-transaction"
  mercury_tx_recover "$JOURNAL" || die "previous install has a recovery conflict: $JOURNAL"
  old_phys="$(current_identity)"
  if [ -n "$EXPECTED_CURRENT" ] && [ "$old_phys" != "$(norm_path "$EXPECTED_CURRENT")" ]; then
    die "PENDING refused: current resolves to $old_phys, the caller expected $EXPECTED_CURRENT"
  fi
  [ "$old_phys" != "$target" ] || die "PENDING refused: $target is already current"
  recomputed="$("$SCRIPT_DIR/bin/mercury-package" inventory --skip-marker "$target" 2>/dev/null | shasum -a 256 | awk '{ print $1 }')"
  if [ -n "$PENDING_HASH" ]; then
    [ "$recomputed" = "$PENDING_HASH" ] || die "PENDING refused: the target's inventory ($recomputed) does not match the caller's ($PENDING_HASH)"
  fi
  marker_hash="$(marker_field "$target" inventory_hash)"
  if [ -n "$marker_hash" ] && [ "$recomputed" != "$marker_hash" ]; then
    die "PENDING refused: the target's inventory ($recomputed) does not match its marker ($marker_hash)"
  fi
  if [ -f "$root/pending" ]; then
    existing="$(norm_path "$(sed -n 's/^candidate=//p' "$root/pending" | head -n 1)")"
    [ "$existing" = "$target" ] || die "PENDING refused: another candidate is already staged ($existing); activate or discard it first"
  fi
  INSTALL_DIR="$target"; PENDING_HASH="${PENDING_HASH:-$recomputed}"
  RELEASE="$(marker_field "$target" release)"; CHANNEL_COMMIT="$(marker_field "$target" channel_commit)"; STATE_SCHEMA="$(marker_field "$target" state_schema)"
  mercury_tx_begin "$JOURNAL"
  trap cleanup_install EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  record_pending
  mercury_tx_commit "$JOURNAL"
  trap - EXIT INT TERM
  printf 'PENDING recorded=%s/pending candidate=%s expected_current=%s\n' "$root" "$target" "$old_phys"
}

run_discard_pending() {
  local root cand
  root="$(dirname "$CURRENT_LINK")"
  mercury_lock_enter "$root/.install.lock" "$BASH" "$SCRIPT_DIR/install.sh" "${ORIGINAL_ARGS[@]}"
  JOURNAL="$root/.install-transaction"
  mercury_tx_recover "$JOURNAL" || die "previous install has a recovery conflict: $JOURNAL"
  if [ -f "$root/pending" ]; then
    cand="$(sed -n 's/^candidate=//p' "$root/pending" | head -n 1)"
    rm -f -- "$root/pending"
    printf 'PENDING discarded candidate=%s note=the directory is retained; use mercury update --prune\n' "$cand"
  else
    printf 'PENDING pending=none\n'
  fi
}

link_commands() {
  local stage name
  mkdir -p "$BIN_DIR"
  for name in mercury mercurynew; do
    replaceable_symlink_path "$BIN_DIR/$name" "bin_$name"
    stage="$(mercury_tx_stage "$JOURNAL" "$BIN_DIR")"
    ln -s "$CURRENT_LINK/bin/$name" "$stage/link"
    mercury_tx_publish "$JOURNAL" "$stage/link" "$BIN_DIR/$name"
  done
  replaceable_symlink_path "$CURRENT_LINK" current_link
  stage="$(mercury_tx_stage "$JOURNAL" "$(dirname "$CURRENT_LINK")")"
  ln -s "$INSTALL_DIR" "$stage/link"
  # The verified candidate becomes committed at this final pointer publication.
  mercury_tx_publish "$JOURNAL" "$stage/link" "$CURRENT_LINK" commit
}

init_or_reuse_workspace() {
  if [ -d "$WORKSPACE_DIR" ] && ! is_empty_dir "$WORKSPACE_DIR"; then
    # S3c: the installer identifies the layout before any write and never converts implicitly. A v2 home is
    # validated (read-only; an incomplete one is reported, never repaired here); a legacy home is preserved
    # byte-for-byte (`mercury migrate layout` is the explicit route); anything else refuses.
    if [ -f "$WORKSPACE_DIR/.mercury-home" ]; then
      printf 'WORKSPACE reuse=%s layout=v2\n' "$WORKSPACE_DIR"
      if reason="$(. "$INSTALL_DIR/bin/mercury-resolve.sh" && mercury_home_boundary "$WORKSPACE_DIR" 2>&1)"; then printf 'WORKSPACE v2-validated=1\n'
      else printf 'WORKSPACE v2-incomplete=1 reason=%s repair=mercury init %s --layout v2\n' "$(printf '%s' "$reason" | head -n 1)" "$WORKSPACE_DIR"; fi
      printf 'WORKSPACE preserved=1\n'
      return 0
    fi
    if workspace_is_mercury "$WORKSPACE_DIR"; then
      printf 'WORKSPACE reuse=%s layout=legacy\n' "$WORKSPACE_DIR"
      printf 'WORKSPACE legacy-preserved=1 migrate=mercury migrate layout --dry-run\n'
      printf 'WORKSPACE preserved=1\n'
      return 0
    fi
    die "workspace exists and is not a Mercury workspace: $WORKSPACE_DIR"
  fi

  # S3c r2 (R8): the initializer is invoked by its ACTUAL capability, read from its own usage text - never inferred
  # from a call that happened to succeed, never retried by weakening validation:
  #   --final-home supported  -> staged v2 home whose self record names the final path (current initializer)
  #   --layout v2 only        -> the initializer creates the v2 home directly at the final path (it stages and renames
  #                              internally; S3b-era initializer) - reported `via=direct-initializer`
  #   neither                 -> a legacy workspace, staged and published here (pre-S3b initializer), reported
  local stage caps mode
  caps="$(run_mercury_env "$JOURNAL/never-a-workspace" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury" init --help 2>&1 || true)"
  if printf '%s' "$caps" | grep -q -- '--final-home'; then mode=staged-v2
  elif printf '%s' "$caps" | grep -q -- '--layout v2'; then mode=direct-v2
  else mode=legacy; fi
  mkdir -p "$(dirname "$WORKSPACE_DIR")"
  if [ "$mode" = direct-v2 ]; then
    printf 'WORKSPACE init=%s layout=v2 via=direct-initializer\n' "$WORKSPACE_DIR"
    run_mercury_env "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury" init "$WORKSPACE_DIR" --layout v2 || die "initializer failed to create the v2 home at $WORKSPACE_DIR"
    [ -f "$WORKSPACE_DIR/.mercury-home" ] && [ -f "$WORKSPACE_DIR/projects/mercury/project.md" ] && workspace_is_mercury "$WORKSPACE_DIR" || die "initializer did not produce a v2 home at $WORKSPACE_DIR"
    . "$INSTALL_DIR/bin/mercury-workspace.sh"
    mercury_write_clean_handoff "$WORKSPACE_DIR/HANDOFF.md" "$PROJECT_DIR" "$WORKSPACE_DIR" mercury-init
    printf 'WORKSPACE published-by-initializer=1 note=retained if the app install fails afterwards\n'
    return 0
  fi
  stage="$(mercury_tx_stage "$JOURNAL" "$(dirname "$WORKSPACE_DIR")")"
  if [ "$mode" = staged-v2 ]; then
    printf 'WORKSPACE init=%s layout=v2\n' "$WORKSPACE_DIR"
    run_mercury_env "$stage/workspace" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury" init "$stage/workspace" --layout v2 --final-home "$WORKSPACE_DIR" || { rm -rf -- "$stage"; die "initializer failed (staged v2 home); nothing published"; }
    { workspace_is_mercury "$stage/workspace" && [ -f "$stage/workspace/.mercury-home" ] && [ -f "$stage/workspace/projects/mercury/project.md" ]; } || { rm -rf -- "$stage"; die "initializer did not produce a v2 home; nothing published"; }
  else
    printf 'WORKSPACE init=%s layout=legacy note=the initializer of this release does not create v2 homes\n' "$WORKSPACE_DIR"
    run_mercury_env "$stage/workspace" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury" init || { rm -rf -- "$stage"; die "initializer failed (legacy workspace); nothing published"; }
    workspace_is_mercury "$stage/workspace" || { rm -rf -- "$stage"; die "initializer did not produce a workspace; nothing published"; }
  fi
  # The neutral handoff must name the final collaboration, never its staging path.
  . "$INSTALL_DIR/bin/mercury-workspace.sh"
  mercury_write_clean_handoff "$stage/workspace/HANDOFF.md" "$PROJECT_DIR" "$WORKSPACE_DIR" mercury-init
  if [ -d "$WORKSPACE_DIR" ]; then rmdir "$WORKSPACE_DIR"; fi
  mercury_tx_publish "$JOURNAL" "$stage/workspace" "$WORKSPACE_DIR"
}

verify_installed_tree() {
  local source_sha installed_sha
  source_sha="$(sha256_file "$SOURCE_ROOT/bin/mercury")"
  installed_sha="$(sha256_file "$INSTALL_DIR/bin/mercury")"
  [ "$source_sha" = "$installed_sha" ] || die "installed mercury checksum differs from verified source"
  printf 'VERIFY installed_mercury_sha=%s source_mercury_sha=%s result=match\n' "$installed_sha" "$source_sha"
}

verify_command_links() {
  local current_target bin_target
  current_target="$(readlink "$CURRENT_LINK")"
  bin_target="$(readlink "$BIN_DIR/mercury")"
  [ "$current_target" = "$INSTALL_DIR" ] || die "current link points elsewhere: $CURRENT_LINK -> $current_target"
  [ "$bin_target" = "$CURRENT_LINK/bin/mercury" ] || die "mercury command link points elsewhere: $BIN_DIR/mercury -> $bin_target"

  printf 'VERIFY installed_mercury_symlink=%s->%s\n' "$BIN_DIR/mercury" "$bin_target"
  printf 'VERIFY current_symlink=%s->%s\n' "$CURRENT_LINK" "$current_target"
}

post_install_verify() {
  run_mercury_env "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury" --check --profile "$INSTALL_PROFILE"
  run_mercury_env "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury" doctor --profile "$INSTALL_PROFILE"
}

print_plan() {
  local os arch package_manager
  os="$(uname -s 2>/dev/null || printf unknown)"
  arch="$(uname -m 2>/dev/null || printf unknown)"
  package_manager="$(detect_package_manager)"

  printf 'INSTALL_DRY_RUN version=%s source=%s os=%s arch=%s package_manager=%s\n' \
    "$VERSION" "$SOURCE_ROOT" "$os" "$arch" "$package_manager"
  printf 'PLAN install_dir=%s\n' "$INSTALL_DIR"
  printf 'PLAN current_link=%s\n' "$CURRENT_LINK"
  printf 'PLAN bin_dir=%s\n' "$BIN_DIR"
  printf 'PLAN workspace_dir=%s\n' "$WORKSPACE_DIR"
  printf 'PLAN project_dir=%s\n' "$PROJECT_DIR"
  printf 'PLAN install_profile=%s\n' "$INSTALL_PROFILE"
  printf 'PLAN source_requires_verified_export=1\n'
  printf 'PLAN real_install_requires=--install --confirm\n'

  dependency "$package_manager" bash bash
  dependency "$package_manager" git git
  dependency "$package_manager" tmux tmux
  dependency "$package_manager" perl perl
  dependency "$package_manager" node node
  dependency "$package_manager" npm npm
  dependency "$package_manager" claude claude
  dependency "$package_manager" codex codex

  print_env_command "$SOURCE_ROOT" "$PROJECT_DIR" "$INSTALL_PROFILE" "$SOURCE_ROOT/bin/mercury" --check --profile "$INSTALL_PROFILE"
  print_env_command "$SOURCE_ROOT" "$PROJECT_DIR" "$INSTALL_PROFILE" "$SOURCE_ROOT/bin/mercury" package classify --source "$SOURCE_ROOT" --manifest "$SOURCE_ROOT/packaging/manifest.tsv"
  print_command mkdir -p -- "$(dirname "$INSTALL_DIR")" "$(dirname "$CURRENT_LINK")" "$BIN_DIR"
  printf 'PLAN lock=kernel-flock journal=%s/.install-transaction\n' "$(dirname "$CURRENT_LINK")"
  printf 'PLAN copy_to=fresh-sibling-stage publish=atomic-rename version_action=create-only\n'
  printf 'PLAN verify_candidate=before-activation command_links=atomic-rename current=last\n'
  if [ -d "$WORKSPACE_DIR" ] && ! is_empty_dir "$WORKSPACE_DIR"; then
    printf 'PLAN workspace_action=preserve\n'
  else
    print_env_command "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$CURRENT_LINK/bin/mercury" init
  fi
  print_env_command "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$BIN_DIR/mercury" --check --profile "$INSTALL_PROFILE"
  print_env_command "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$BIN_DIR/mercury" doctor --profile "$INSTALL_PROFILE"

  printf 'DRY_RUN_INVARIANT writes=0 privilege_escalation=0 shell_config=0 symlinks_created=0\n'
  printf 'INSTALL_DRY_RUN PASS\n'
}

normalize_targets() {
  local writable readonly
  SOURCE_ROOT="$(mercury_physical_path "$SOURCE_ROOT")"
  INSTALL_DIR="$(mercury_physical_path "$INSTALL_DIR")"
  # Resolve the link's parent, never follow the current symlink itself.
  CURRENT_LINK="$(mercury_physical_path "$(dirname "$CURRENT_LINK")")/$(basename "$CURRENT_LINK")"
  BIN_DIR="$(mercury_physical_path "$BIN_DIR")"
  WORKSPACE_DIR="$(mercury_physical_path "$WORKSPACE_DIR")"
  for writable in "$INSTALL_DIR" "$CURRENT_LINK" "$BIN_DIR" "$(dirname "$CURRENT_LINK")/.install-transaction"; do
    for readonly in "$SOURCE_ROOT" "$WORKSPACE_DIR"; do
      mercury_paths_overlap "$writable" "$readonly" && die "writable target overlaps source/workspace: $writable"
    done
  done
  mercury_paths_overlap "$INSTALL_DIR" "$BIN_DIR" && die "install and command directories overlap"
  mercury_paths_overlap "$INSTALL_DIR" "$CURRENT_LINK" && die "install directory overlaps current link"
  mercury_paths_overlap "$INSTALL_DIR" "$(dirname "$CURRENT_LINK")/.install-transaction" && die "install directory overlaps transaction journal"
  mercury_paths_overlap "$BIN_DIR" "$(dirname "$CURRENT_LINK")/.install-transaction" && die "command directory overlaps transaction journal"
  [ "$CURRENT_LINK" != "$BIN_DIR/mercury" ] && [ "$CURRENT_LINK" != "$BIN_DIR/mercurynew" ] || die "current link overlaps a command link"
  case "$CURRENT_LINK" in */.|*/..) die "invalid current link" ;; esac
  return 0
}

cleanup_install() {
  local rc=$?
  trap - EXIT
  if ! mercury_tx_recover "$JOURNAL"; then
    printf 'install.sh: recovery requires attention; journal retained: %s\n' "$JOURNAL" >&2
    rc=1
  fi
  exit "$rc"
}

run_install() {
  command -v perl >/dev/null 2>&1 || die "Perl is required for installation and recovery"
  require_source_tree
  mkdir -p "$(dirname "$CURRENT_LINK")"
  mercury_lock_enter "$(dirname "$CURRENT_LINK")/.install.lock" "$BASH" "$SCRIPT_DIR/install.sh" "${ORIGINAL_ARGS[@]}"
  JOURNAL="$(dirname "$CURRENT_LINK")/.install-transaction"
  mercury_tx_recover "$JOURNAL" || die "previous install has a recovery conflict: $JOURNAL"
  [ "$STAGE_ONLY" -eq 0 ] || pending_conflict_check   # cheap early refusal under the lock; the writer rechecks
  # A repeated private installer can finish post-publication setup, but must never
  # replace an active version or execute changed candidate bytes under its name.
  if [ "$STAGE_ONLY" -eq 0 ] && [ -f "$SOURCE_ROOT/packaging/cloud/lab-profile.json" ] &&
     [ "$(current_identity)" = "$(norm_path "$INSTALL_DIR")" ] && [ -f "$INSTALL_DIR/$MARKER_FILE" ]; then
    verify_source
    local source_hash installed_hash
    source_hash="$("$SCRIPT_DIR/bin/mercury-package" inventory "$SOURCE_ROOT" | shasum -a 256 | awk '{print $1}')"
    installed_hash="$("$SCRIPT_DIR/bin/mercury-package" inventory --skip-marker "$INSTALL_DIR" | shasum -a 256 | awk '{print $1}')"
    [ "$source_hash" = "$installed_hash" ] && [ "$installed_hash" = "$(marker_field "$INSTALL_DIR" inventory_hash)" ] ||
      die "active version differs from this installer; immutable version preserved"
    normalize_verified_install "$INSTALL_DIR" "$installed_hash"
    refresh_enrolled_cloud
    printf 'INSTALL PASS install_dir=%s action=cloud-setup-retried app=unchanged\n' "$INSTALL_DIR"
    return 0
  fi
  preflight_targets
  verify_source
  mercury_tx_begin "$JOURNAL"
  trap cleanup_install EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  printf 'INSTALL_START version=%s source=%s install_dir=%s current_link=%s bin_dir=%s workspace=%s project=%s\n' \
    "$VERSION" "$SOURCE_ROOT" "$INSTALL_DIR" "$CURRENT_LINK" "$BIN_DIR" "$WORKSPACE_DIR" "$PROJECT_DIR"
  prepare_install_dir
  if [ -n "$FROM_HOME" ]; then
    # Record preparation is restartable and retained if the later app install fails. Never delete context.
    run_mercury_env "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury-project" prepare-home --confirm
  fi
  init_or_reuse_workspace
  verify_installed_tree
  post_install_verify
  # Older channel updaters pass --stop-sessions to the incoming installer.
  # Preserve running agents on this first upgrade too.
  if [ "$STOP_SESSIONS" -eq 1 ] && [ "$STAGE_ONLY" -eq 0 ] && [ -z "$CHANNEL_COMMIT" ]; then
    mercury_without_lock perl "$SCRIPT_DIR/bin/mercury-update-session" stop "$CURRENT_LINK" "$WORKSPACE_DIR" || die 'session shutdown failed; current version preserved'
  fi
  # R1: the stage-vs-publish decision is taken HERE — after the candidate's own checks, under the install
  # lock — never from a liveness observation made before the build.
  if [ "$STAGE_ONLY" -eq 0 ] && [ "$DEFER_IF_LIVE" -eq 1 ] && installer_session_live; then
    printf 'INSTALL live_session=1 action=stage note=a session became live before publication; recorded as pending, current preserved\n'
    STAGE_ONLY=1
  fi
  if [ "$STAGE_ONLY" -eq 1 ]; then
    record_pending
    mercury_tx_commit "$JOURNAL"
    trap - EXIT INT TERM
    save_channel_once
    printf 'INSTALL_STAGED install_dir=%s pending=%s/pending expected_current=%s\n' "$INSTALL_DIR" "$(dirname "$CURRENT_LINK")" "$(readlink "$CURRENT_LINK" 2>/dev/null || printf 'none')"
    return 0
  fi
  record_previous
  link_commands
  verify_command_links
  mercury_tx_commit "$JOURNAL"
  trap - EXIT INT TERM
  save_channel_once
  # Channel installation is committed. Never create a store or let repairs
  # block activation. A busy or slow store gets another chance at launch.
  local audit_store="${MERCURY_AUDIT_STORE:-$HOME/.local/share/mercury/audit}"
  if [ "$CHANNEL_COMMIT" != none ] && [ -n "$CHANNEL_COMMIT" ] && [ -d "$audit_store" ]; then
    mercury_without_lock perl "$SCRIPT_DIR/packaging/audit/store.pl" update-id-index "$audit_store" ||
      printf '%s\n' 'Mercury installed. Audit check deferred to launch. Run mercury audit verify for details.' >&2
  fi
  refresh_enrolled_cloud
  printf 'INSTALL PASS install_dir=%s bin_dir=%s workspace=%s\n' "$INSTALL_DIR" "$BIN_DIR" "$WORKSPACE_DIR"
}

while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run)
      DRY_RUN=1
      shift
      ;;
    --install)
      INSTALL=1
      shift
      ;;
    --confirm)
      CONFIRM=1
      shift
      ;;
    --version)
      [ $# -ge 2 ] || die "--version requires a value"
      VERSION="$2"
      if [ "$INSTALL_DIR_EXPLICIT" -eq 0 ]; then
        INSTALL_DIR="$HOME/.local/share/mercury/versions/$VERSION"
      fi
      shift 2
      ;;
    --version=*)
      VERSION="${1#--version=}"
      if [ "$INSTALL_DIR_EXPLICIT" -eq 0 ]; then
        INSTALL_DIR="$HOME/.local/share/mercury/versions/$VERSION"
      fi
      shift
      ;;
    --install-dir)
      [ $# -ge 2 ] || die "--install-dir requires a value"
      INSTALL_DIR="$2"
      INSTALL_DIR_EXPLICIT=1
      shift 2
      ;;
    --install-dir=*)
      INSTALL_DIR="${1#--install-dir=}"
      INSTALL_DIR_EXPLICIT=1
      shift
      ;;
    --current-link)
      [ $# -ge 2 ] || die "--current-link requires a value"
      CURRENT_LINK="$2"
      shift 2
      ;;
    --current-link=*)
      CURRENT_LINK="${1#--current-link=}"
      shift
      ;;
    --bin-dir)
      [ $# -ge 2 ] || die "--bin-dir requires a value"
      BIN_DIR="$2"
      shift 2
      ;;
    --bin-dir=*)
      BIN_DIR="${1#--bin-dir=}"
      shift
      ;;
    --workspace|--home)
      [ $# -ge 2 ] || die "$1 requires a value"
      WORKSPACE_DIR="$2"
      shift 2
      ;;
    --workspace=*|--home=*)
      WORKSPACE_DIR="${1#*=}"
      shift
      ;;
    --project)
      [ $# -ge 2 ] || die "--project requires a value"
      PROJECT_DIR="$2"
      shift 2
      ;;
    --project=*)
      PROJECT_DIR="${1#--project=}"
      shift
      ;;
    --from-home) [ $# -ge 2 ] || die "--from-home requires DIR"; FROM_HOME="$2"; shift 2 ;;
    --from-home=*) FROM_HOME="${1#*=}"; shift ;;
    --source)
      SOURCE_EXPLICIT=1
      [ $# -ge 2 ] || die "--source requires a value"
      SOURCE_ROOT="$2"
      shift 2
      ;;
    --source=*)
      SOURCE_EXPLICIT=1
      SOURCE_ROOT="${1#--source=}"
      shift
      ;;
    --release) [ $# -ge 2 ] || die "--release requires a value"; RELEASE="$2"; shift 2 ;;
    --channel-commit) [ $# -ge 2 ] || die "--channel-commit requires a value"; CHANNEL_COMMIT="$2"; shift 2 ;;
    --state-schema) [ $# -ge 2 ] || die "--state-schema requires a value"; STATE_SCHEMA="$2"; shift 2 ;;
    --channel) [ $# -ge 2 ] || die "--channel requires a value"; CHANNEL="$2"; shift 2 ;;
    --ref) [ $# -ge 2 ] || die "--ref requires a value"; CHANNEL_REF="$2"; shift 2 ;;
    --stage-only) STAGE_ONLY=1; shift ;;
    --defer-if-live) DEFER_IF_LIVE=1; shift ;;
    --stop-sessions) STOP_SESSIONS=1; shift ;;
    --activate) [ $# -ge 2 ] || die "--activate requires DIR"; ACTIVATE="$2"; INSTALL=1; CONFIRM=1; shift 2 ;;
    --complete-cloud) [ $# -ge 2 ] || die "--complete-cloud requires DIR"; ACTIVATE="$2"; COMPLETE_CLOUD=1; INSTALL=1; CONFIRM=1; shift 2 ;;
    --expected-current) [ $# -ge 2 ] || die "--expected-current requires a path"; EXPECTED_CURRENT="$2"; shift 2 ;;
    --pending-hash) [ $# -ge 2 ] || die "--pending-hash requires a hash"; PENDING_HASH="$2"; shift 2 ;;
    --allow-downgrade) ALLOW_DOWNGRADE=1; shift ;;
    --record-pending) [ $# -ge 2 ] || die "--record-pending requires DIR"; RECORD_PENDING="$2"; INSTALL=1; CONFIRM=1; shift 2 ;;
    --discard-pending) DISCARD_PENDING_OP=1; INSTALL=1; CONFIRM=1; shift ;;
    --help|-h)
      usage
      exit 0
      ;;
    *)
      usage >&2
      exit 2
      ;;
  esac
done

case "$VERSION" in
  ''|.|..|*[!A-Za-z0-9._-]*) die "invalid version label: $VERSION" ;;
esac
if [ -n "$FROM_HOME" ]; then
  FROM_HOME="$(mercury_physical_path "$FROM_HOME")"
  [ "$FROM_HOME" = "$(mercury_physical_path "$HOME/.mercury")" ] || die "--from-home must name the installed launcher home $HOME/.mercury; copy there first (nothing installed)"
  WORKSPACE_DIR="$FROM_HOME"; PROJECT_DIR="$FROM_HOME"
  [ "$SOURCE_EXPLICIT" -eq 1 ] || SOURCE_ROOT="$FROM_HOME"
  [ -z "$ACTIVATE$RECORD_PENDING" ] && [ "$DISCARD_PENDING_OP" -eq 0 ] || die "--from-home cannot be combined with activation/pending operations"
  # Read-only complete record/exclusion validation before installation creates any destination state.
  run_mercury_env "$FROM_HOME" "$FROM_HOME" generic "$BASH" "$SCRIPT_DIR/bin/mercury-project" prepare-home --dry-run
fi
normalize_targets
# 2026-09-18 — protocol_version: 1: source preconditions shared by plan and confirm.
if [ -n "$FROM_HOME" ]; then
  [ -x "$SOURCE_ROOT/bin/mercury" ] && [ -x "$SOURCE_ROOT/bin/mercury-package" ] &&
    [ -f "$SOURCE_ROOT/packaging/manifest.tsv" ] ||
    die "--from-home requires Mercury application files at $SOURCE_ROOT; for a state-only home use --source <generic-export> with that export's install.sh"
  printf 'FROM_HOME_APPLICATION source=%s version_comparison=none\n' "$SOURCE_ROOT"
  if [ -e "$CURRENT_LINK" ] || [ -L "$CURRENT_LINK" ]; then
    printf 'NOTICE --from-home selects this application over the existing installation; it may be older. Use --source <generic-export> to select a known application version.\n'
  fi
fi

if [ "$DRY_RUN" -eq 1 ] && [ "$INSTALL" -eq 1 ]; then
  die "--dry-run and --install are mutually exclusive"
fi

if [ "$DRY_RUN" -eq 1 ]; then
  print_plan
  exit 0
fi

if [ "$INSTALL" -ne 1 ]; then
  die "real install requires --install --confirm; rerun with --dry-run to preview"
fi

if [ "$CONFIRM" -ne 1 ]; then
  die "real install requires --confirm"
fi

if [ -n "$ACTIVATE" ]; then
  run_activate
  exit 0
fi
if [ -n "$RECORD_PENDING" ]; then
  run_record_pending
  exit 0
fi
if [ "$DISCARD_PENDING_OP" -eq 1 ]; then
  run_discard_pending
  exit 0
fi
if [ -n "$FROM_HOME" ] && [ "$SOURCE_ROOT" = "$FROM_HOME" ]; then
  # Copying context and exporting executable files are separate. Build the installed app from the
  # copied source home through the existing verified package exporter, never copy context into a version.
  FROM_STAGE="$(mktemp -d "${TMPDIR:-/tmp}/mercury-from-home.XXXXXX")"
  trap 'rm -rf -- "$FROM_STAGE"' EXIT
  run_mercury_env "$FROM_HOME" "$FROM_HOME" generic "$BASH" "$SCRIPT_DIR/bin/mercury-package" build --source "$FROM_HOME" --output "$FROM_STAGE/package"
  "$BASH" "$FROM_STAGE/package/install.sh" "${ORIGINAL_ARGS[@]}" --source "$FROM_STAGE/package"
  exit $?
fi
run_install
