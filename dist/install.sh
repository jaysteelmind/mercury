#!/usr/bin/env bash
# codex — 2026-09-09T19:03:27-05:00 — protocol_version: 1
# Revised by codex at 2026-09-09T19:30:55-05:00; protocol_version: 1
# Mercury installer. Dry-run prints the plan; real install requires --install --confirm.
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ORIGINAL_ARGS=("$@")
. "$SCRIPT_DIR/bin/mercury-install-state.sh"
SOURCE_ROOT="${MERCURY_INSTALL_SOURCE:-$SCRIPT_DIR}"
VERSION="${MERCURY_VERSION:-install-$(date -u +%Y%m%dT%H%M%SZ)-$$}"
INSTALL_DIR="${MERCURY_INSTALL_DIR:-$HOME/.local/share/mercury/versions/$VERSION}"
INSTALL_DIR_EXPLICIT=0
[ "${MERCURY_INSTALL_DIR+x}" = "x" ] && INSTALL_DIR_EXPLICIT=1
CURRENT_LINK="${MERCURY_CURRENT_LINK:-$HOME/.local/share/mercury/current}"
BIN_DIR="${MERCURY_BIN_DIR:-$HOME/.local/bin}"
WORKSPACE_DIR="${MERCURY_INSTALL_WORKSPACE:-${MERCURY_HOME:-$HOME/.mercury}}"
PROJECT_DIR="${MERCURY_PROJECT:-${MERCURY_REPO:-$PWD}}"
INSTALL_PROFILE="${MERCURY_INSTALL_PROFILE:-generic}"
DRY_RUN=0
INSTALL=0
CONFIRM=0
MARKER_FILE=".mercury-install-root"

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
  --source DIR           packaged source tree (default: directory containing install.sh)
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

prepare_install_dir() {
  local stage
  mkdir -p "$(dirname "$INSTALL_DIR")"
  stage="$(mercury_tx_stage "$JOURNAL" "$(dirname "$INSTALL_DIR")")"
  cp -pR "$SOURCE_ROOT/." "$stage/"
  printf 'protocol_version: 1\nversion: %s\nsource: %s\n' "$VERSION" "$SOURCE_ROOT" > "$stage/$MARKER_FILE"
  install_dir_is_replaceable
  mercury_tx_publish "$JOURNAL" "$stage" "$INSTALL_DIR"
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
    if workspace_is_mercury "$WORKSPACE_DIR"; then
      printf 'WORKSPACE reuse=%s\n' "$WORKSPACE_DIR"
      printf 'WORKSPACE preserved=1\n'
      return 0
    fi
    die "workspace exists and is not a Mercury workspace: $WORKSPACE_DIR"
  fi

  printf 'WORKSPACE init=%s\n' "$WORKSPACE_DIR"
  local stage
  mkdir -p "$(dirname "$WORKSPACE_DIR")"
  stage="$(mercury_tx_stage "$JOURNAL" "$(dirname "$WORKSPACE_DIR")")"
  run_mercury_env "$stage/workspace" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury" init
  workspace_is_mercury "$stage/workspace" || die "initializer did not produce a workspace"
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
  preflight_targets
  verify_source
  mercury_tx_begin "$JOURNAL"
  trap cleanup_install EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
  printf 'INSTALL_START version=%s source=%s install_dir=%s current_link=%s bin_dir=%s workspace=%s project=%s\n' \
    "$VERSION" "$SOURCE_ROOT" "$INSTALL_DIR" "$CURRENT_LINK" "$BIN_DIR" "$WORKSPACE_DIR" "$PROJECT_DIR"
  prepare_install_dir
  init_or_reuse_workspace
  verify_installed_tree
  post_install_verify
  link_commands
  verify_command_links
  mercury_tx_commit "$JOURNAL"
  trap - EXIT INT TERM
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
    --source)
      [ $# -ge 2 ] || die "--source requires a value"
      SOURCE_ROOT="$2"
      shift 2
      ;;
    --source=*)
      SOURCE_ROOT="${1#--source=}"
      shift
      ;;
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
normalize_targets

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

run_install
