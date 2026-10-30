#!/usr/bin/env bash
# 2026-09-20 — protocol_version: 1: repository governance survives release verification.
set -euo pipefail
ROOT="${MERCURY_SOURCE_ROOT_UNDER_TEST:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
export HOME="$WORK/home" GIT_CONFIG_NOSYSTEM=1 GIT_AUTHOR_NAME=jaiharness GIT_AUTHOR_EMAIL=jaiharness@localhost GIT_COMMITTER_NAME=jaiharness GIT_COMMITTER_EMAIL=jaiharness@localhost
mkdir -p "$HOME" "$WORK/repo/dist" "$WORK/repo/git-hooks" "$WORK/repo/.github"
cd "$WORK/repo"
git init -q
printf 'payload\n' > dist/file
printf '#!/bin/sh\nexit 0\n' > install.sh
cp "$ROOT/packaging/frozen-repo/pre-push" git-hooks/pre-push
chmod +x install.sh git-hooks/pre-push
printf '* @fixture-owner\n' > .github/CODEOWNERS
"$ROOT/bin/mercury-package" inventory dist > RELEASE-MANIFEST.tsv
sha() { shasum -a 256 "$1" | awk '{print $1}'; }
furniture="$( { printf 'install.sh\t755\t%s\n' "$(sha install.sh)"; printf 'git-hooks/pre-push\t755\t%s\n' "$(sha git-hooks/pre-push)"; } | shasum -a 256 | awk '{print $1}')"
printf 'version: v2026.9.20\ninventory_hash: %s\nfurniture_hash: %s\nstate_schema: 1\n' "$(sha RELEASE-MANIFEST.tsv)" "$furniture" > PROVENANCE.txt
git add .; git commit -qm 'jaiharness: policy fixture'
good="$(git rev-parse HEAD)"
pass=0; fail=0
check() { if "$@" > "$WORK/out" 2>&1; then pass=$((pass+1)); printf 'PASS %s\n' "$*"; else fail=$((fail+1)); printf 'FAIL %s\n' "$*"; cat "$WORK/out"; fi; }
verify() { "$ROOT/bin/mercury-package" verify-commit "$PWD" HEAD; }
hook() { printf 'refs/heads/main %s refs/heads/main %040d\n' "$(git rev-parse HEAD)" 0 | bash "$ROOT/packaging/frozen-repo/pre-push" origin https://github.com/jaysteelmind/mercury.git; }
refused() { ! "$@"; }
check verify; check hook
mkdir -p .github/workflows; printf 'not allowed\n' > .github/workflows/extra.yml
git add .; git commit -qm 'jaiharness: unexpected repository file'
check refused verify; check refused hook
git reset -q --hard "$good"
rm .github/CODEOWNERS; ln -s ../dist/file .github/CODEOWNERS
git add .; git commit -qm 'jaiharness: symlink governance file'
check refused verify; check refused hook
printf '%s passed, %s failed\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
