#!/usr/bin/env bash
# Mercury installer. Dry-run prints the plan; real install requires --install --confirm.
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$PATH"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SOURCE_ROOT="${MERCURY_INSTALL_SOURCE:-$SCRIPT_DIR}"
VERSION="${MERCURY_VERSION:-dev}"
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
  --version VERSION       planned Mercury version (default: MERCURY_VERSION or dev)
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
  env -u MERCURY_DEFAULT_PROFILE -u MERCURY_VERIFY_MODE -u MERCURY_DOCTOR_MODE \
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
  [ -f "$dir/PROTOCOL_VERSION" ] && [ -f "$dir/STARTUP.md" ] && [ -x "$dir/bin/mercury" ]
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
    [ -f "$INSTALL_DIR/$MARKER_FILE" ] || die "install dir exists and is not Mercury-owned: $INSTALL_DIR"
  fi
}

workspace_is_reusable() {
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
  local parent staging
  parent="$(dirname "$INSTALL_DIR")"
  mkdir -p "$parent"

  install_dir_is_replaceable
  if [ -e "$INSTALL_DIR" ] || [ -L "$INSTALL_DIR" ]; then
    rm -rf "$INSTALL_DIR"
  fi

  staging="$INSTALL_DIR.tmp.$$"
  [ ! -e "$staging" ] || die "temporary install dir already exists: $staging"
  mkdir -p "$staging"
  cp -pR "$SOURCE_ROOT/." "$staging/"
  printf 'protocol_version: 1\nversion: %s\nsource: %s\n' "$VERSION" "$SOURCE_ROOT" > "$staging/$MARKER_FILE"
  mv "$staging" "$INSTALL_DIR"
}

link_commands() {
  mkdir -p "$(dirname "$CURRENT_LINK")" "$BIN_DIR"
  replaceable_symlink_path "$CURRENT_LINK" current_link
  replaceable_symlink_path "$BIN_DIR/mercury" bin_mercury
  replaceable_symlink_path "$BIN_DIR/mercurynew" bin_mercurynew

  ln -sfn "$INSTALL_DIR" "$CURRENT_LINK"
  ln -sfn "$CURRENT_LINK/bin/mercury" "$BIN_DIR/mercury"
  ln -sfn "$CURRENT_LINK/bin/mercurynew" "$BIN_DIR/mercurynew"
}

init_or_reuse_workspace() {
  if [ -d "$WORKSPACE_DIR" ] && ! is_empty_dir "$WORKSPACE_DIR"; then
    if workspace_is_mercury "$WORKSPACE_DIR"; then
      printf 'WORKSPACE reuse=%s\n' "$WORKSPACE_DIR"
      run_mercury_env "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury" init --refresh
      return 0
    fi
    die "workspace exists and is not a Mercury workspace: $WORKSPACE_DIR"
  fi

  printf 'WORKSPACE init=%s\n' "$WORKSPACE_DIR"
  run_mercury_env "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$INSTALL_DIR/bin/mercury" init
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
  print_command cp -pR -- "$SOURCE_ROOT/." "$INSTALL_DIR.tmp.\$\$/"
  print_command mv -- "$INSTALL_DIR.tmp.\$\$" "$INSTALL_DIR"
  print_command ln -sfn -- "$INSTALL_DIR" "$CURRENT_LINK"
  print_command ln -sfn -- "$CURRENT_LINK/bin/mercury" "$BIN_DIR/mercury"
  print_command ln -sfn -- "$CURRENT_LINK/bin/mercurynew" "$BIN_DIR/mercurynew"
  if [ -d "$WORKSPACE_DIR" ] && ! is_empty_dir "$WORKSPACE_DIR"; then
    print_env_command "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$CURRENT_LINK/bin/mercury" init --refresh
  else
    print_env_command "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$CURRENT_LINK/bin/mercury" init
  fi
  print_env_command "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$BIN_DIR/mercury" --check --profile "$INSTALL_PROFILE"
  print_env_command "$WORKSPACE_DIR" "$PROJECT_DIR" "$INSTALL_PROFILE" "$BIN_DIR/mercury" doctor --profile "$INSTALL_PROFILE"

  printf 'DRY_RUN_INVARIANT writes=0 privilege_escalation=0 shell_config=0 symlinks_created=0\n'
  printf 'INSTALL_DRY_RUN PASS\n'
}

run_install() {
  verify_source
  preflight_targets
  printf 'INSTALL_START version=%s source=%s install_dir=%s current_link=%s bin_dir=%s workspace=%s project=%s\n' \
    "$VERSION" "$SOURCE_ROOT" "$INSTALL_DIR" "$CURRENT_LINK" "$BIN_DIR" "$WORKSPACE_DIR" "$PROJECT_DIR"
  prepare_install_dir
  init_or_reuse_workspace
  verify_installed_tree
  post_install_verify
  link_commands
  verify_command_links
  printf 'AUTH claude=run claude and complete its login before launching Mercury if it is not already authenticated\n'
  printf 'AUTH codex=run codex and complete its login before launching Mercury if it is not already authenticated\n'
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
