#!/usr/bin/env bash
# Mercury one-step installer — the friendly front door for the frozen distribution.
# Clone the repo, `cd mercury`, and run `./install.sh`. This is a thin, generic wrapper around the real
# gated installer at dist/install.sh (which does the actual work + its own dependency/verification checks).
#
#   ./install.sh              real install to a user-owned prefix; workspace + project default to
#                             ${MERCURY_HOME:-$HOME/.mercury} (a clean, project-less Mercury)
#   ./install.sh --dry-run    print the install plan + dependency status, write nothing
#   ./install.sh <args...>    forwarded verbatim to dist/install.sh (advanced overrides; see --help)
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INNER="$HERE/dist/install.sh"
[ -x "$INNER" ] || { printf 'mercury install: bundled installer missing or not executable: %s\n' "$INNER" >&2; exit 1; }

# Default workspace + project to a neutral Mercury home so a bare `./install.sh` run from the clone does NOT
# pick up the clone directory as the "project" (dist/install.sh defaults --project to $PWD otherwise).
WORKSPACE="${MERCURY_HOME:-$HOME/.mercury}"

case "${1:-}" in
  '')        exec "$INNER" --install --confirm --workspace "$WORKSPACE" --project "$WORKSPACE" ;;
  --dry-run) exec "$INNER" --dry-run          --workspace "$WORKSPACE" --project "$WORKSPACE" ;;
  *)         exec "$INNER" "$@" ;;
esac
