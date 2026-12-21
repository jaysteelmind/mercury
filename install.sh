#!/usr/bin/env bash
# 2026-09-09 — protocol_version: 1
# Mercury one-step installer — the friendly front door for the frozen distribution. SOURCE-OWNED furniture
# (packaging/frozen-repo/install.sh); `mercury release` stamps it into the distribution repo root.
#
#   ./install.sh                real install to a user-owned prefix; workspace + project default to
#                               ${MERCURY_HOME:-$HOME/.mercury} (a clean, project-less Mercury)
#   ./install.sh --dry-run ...  print the plan + dependency status, write nothing (extra args forwarded)
#   ./install.sh <args...>      forwarded verbatim to dist/install.sh (--install --confirm implied)
#
# Integrity FIRST: PROVENANCE.txt and RELEASE-MANIFEST.tsv are parsed as data (never sourced) and the
# payload is checked against its inventory with the BUNDLED verifier BEFORE any installer runs. A fresh
# clone has nothing else to check itself with: this proves the checkout is intact against its own
# metadata, not who published it (unsigned) — the trust boundary is the git remote you cloned from.
# Later updates (consumer slice) verify with the already-installed Mercury instead.
set -euo pipefail
# Guard the pre-verification tools before we can load any payload code.
if [ -n "$(locale charmap 2>&1 >/dev/null || printf unavailable)" ]; then
  export LC_ALL=C
fi
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INNER="$HERE/dist/install.sh"
PKG="$HERE/dist/bin/mercury-package"
PROV="$HERE/PROVENANCE.txt"
MAN="$HERE/RELEASE-MANIFEST.tsv"

die() { printf 'mercury install: %s\n' "$*" >&2; exit 1; }

[ -x "$INNER" ] || die "bundled installer missing or not executable: $INNER"
[ -x "$PKG" ] || die "bundled verifier missing or not executable: $PKG"
[ -f "$PROV" ] || die "PROVENANCE.txt missing: this is not a released distribution checkout"
[ -f "$MAN" ] || die "RELEASE-MANIFEST.tsv missing: this is not a released distribution checkout"
version="$(sed -n 's/^version:[[:space:]]*//p' "$PROV" | head -n 1)"
declared="$(sed -n 's/^inventory_hash:[[:space:]]*//p' "$PROV" | head -n 1)"
case "$version" in
  v[0-9]*) case "$version" in *[!v0-9.]*) die "malformed PROVENANCE version: $version" ;; esac ;;
  *) die "malformed PROVENANCE.txt (no version)" ;;
esac
case "$declared" in
  *[!0-9a-f]*|'') die "malformed PROVENANCE.txt (no inventory_hash)" ;;
esac
# The bundled verifier needs core Perl (including shasum). On minimal Linux,
# the trusted wrapper itself installs it before executing any payload code.
if ! perl -MJSON::PP -MDigest::SHA -MFile::Temp -MCwd -MFcntl -e 1 >/dev/null 2>&1 || ! command -v shasum >/dev/null 2>&1; then
  readonly_request=0
  for arg in "$@"; do case "$arg" in --dry-run|--help|-h) readonly_request=1 ;; esac; done
  [ "$readonly_request" -eq 0 ] || die 'Perl unavailable; preview did not install dependencies'
  [ "$(uname -s)" = Linux ] || die 'required system Perl is unavailable'
  printf 'Mercury setup: installing Perl for package verification (normal OS administrator authorization).\n' >&2
  elevate=()
  if [ "$(id -u)" != 0 ]; then
    command -v sudo >/dev/null 2>&1 || die 'administrator authorization requires sudo'
    elevate=(sudo)
  fi
  if command -v apt-get >/dev/null 2>&1; then
    "${elevate[@]}" apt-get update
    "${elevate[@]}" apt-get install -y perl
  elif command -v dnf >/dev/null 2>&1; then "${elevate[@]}" dnf install -y perl
  elif command -v yum >/dev/null 2>&1; then "${elevate[@]}" yum install -y perl
  elif command -v pacman >/dev/null 2>&1; then "${elevate[@]}" pacman -S --needed --noconfirm perl
  elif command -v zypper >/dev/null 2>&1; then "${elevate[@]}" zypper --non-interactive install perl
  else die 'no supported OS package manager found'; fi
fi
actual="$(shasum -a 256 "$MAN" | awk '{ print $1 }')"
[ "$actual" = "$declared" ] || die "integrity: RELEASE-MANIFEST.tsv does not match PROVENANCE inventory_hash"
if ! "$PKG" inventory "$HERE/dist" 2>/dev/null | cmp -s - "$MAN"; then
  die "integrity: dist/ does not match its inventory (tampered or partial checkout); re-clone before installing"
fi
printf 'WRAPPER integrity=verified version=%s inventory_hash=%s trust=integrity-only verifier=bundled\n' "$version" "$declared"

# 2026-09-20 — protocol_version: 1: explicit portable transition, after integrity verification.
sha="$(git -C "$HERE" rev-parse --short HEAD 2>/dev/null || true)"
label="$version-${sha:-nogit}"
if [ "${1:-}" = --upgrade ]; then
  shift
  exec "$HERE/dist/bin/mercury-upgrade" --distribution "$HERE" --version "$label" "$@"
fi

full_sha="$(git -C "$HERE" rev-parse HEAD 2>/dev/null || printf 'none')"
WORKSPACE="${MERCURY_HOME:-$HOME/.mercury}"
# Channel bootstrap (once): the clone's origin and branch become this install root's update channel, so
# a plain `mercury update` works from the first install on. A copy without an origin saves nothing.
origin="$(git -C "$HERE" config --get remote.origin.url 2>/dev/null || true)"
branch="$(git -C "$HERE" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
case "$branch" in ''|HEAD) branch="main" ;; esac
channel_args=""
if [ -n "$origin" ]; then
  case "$origin" in *://*@*) printf 'mercury install: note: origin URL carries credentials; channel not saved (set it with mercury update --check --from <url> --save)\n' >&2 ;; *) channel_args=1 ;; esac
else
  printf 'mercury install: note: no git origin here; set the update channel later with: mercury update --check --from <url> --save\n' >&2
fi

dry=0 has_version=0 has_dir=0 has_workspace=0 has_project=0 has_install=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) dry=1 ;;
    --install) has_install=1 ;;
    --version|--version=*) has_version=1 ;;
    --install-dir|--install-dir=*) has_dir=1 ;;
    --workspace|--workspace=*|--home|--home=*) has_workspace=1 ;;
    --project|--project=*) has_project=1 ;;
  esac
done
set -- "$@"
[ "$has_version" -eq 1 ] || [ "$has_dir" -eq 1 ] || set -- --version "$label" "$@"
[ "$has_workspace" -eq 1 ] || set -- --workspace "$WORKSPACE" "$@"
[ "$has_project" -eq 1 ] || set -- --project "$WORKSPACE" "$@"
if [ "$dry" -eq 0 ] && [ "$has_install" -eq 0 ]; then set -- --install --confirm "$@"; fi
set -- --release "$version" --channel-commit "$full_sha" "$@"
[ -z "$channel_args" ] || set -- --channel "$origin" --ref "$branch" "$@"
exec "$INNER" "$@"
