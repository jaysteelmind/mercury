#!/usr/bin/env bash
# codex — 2026-09-19 — protocol_version: 1: fixture state READMEs come from canonical templates.
# claude-code — 2026-09-09 — protocol_version: 1
# Publisher slice: `mercury release`, canonical inventory, PROVENANCE format 2, distribution furniture
# (wrapper + pre-push hook). Hermetic: temp HOME, a local bare "origin" and a clone as the dist repo.
# Fixture source with a stub launcher for the fast cases; ONE real release from this source tree at the end.
# Battery-only (it runs `package build`); never part of the package export smoke.
set -uo pipefail
ROOT="${MERCURY_SOURCE_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
TEST_SHELL="${MERCURY_TEST_OLDBASH:-bash}"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"' EXIT
TEST_HOME="$WORK/home"; mkdir -p "$TEST_HOME"
pass=0 fail=0
ok() { printf 'PASS %s\n' "$1"; pass=$((pass+1)); }
no() { printf 'FAIL %s\n  %s\n' "$1" "${2:-}"; fail=$((fail+1)); }
sha() { shasum -a 256 "$1" | awk '{print $1}'; }
run() { env -i PATH="$PATH" HOME="$TEST_HOME" TMPDIR="$WORK" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 \
  GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t "$@"; }
first_release="v2.0"

# ---- fixture source: stub launcher (package build = copy; other package verbs -> the REAL packager) ----
SRC="$WORK/src home"; mkdir -p "$SRC/bin" "$SRC/packaging" "$SRC/tests" "$SRC/templates/workspace/generic" "$SRC/notes"
cat > "$SRC/bin/mercury" <<STUB
#!/usr/bin/env bash
# fixture launcher; protocol_version: 1
case "\$1" in
  package)
    shift
    if [ "\${1:-}" = build ]; then
      shift; out=""; src=""
      while [ \$# -gt 0 ]; do case "\$1" in --output) out="\$2"; shift 2;; --source) src="\$2"; shift 2;; *) shift;; esac; done
      mkdir -p "\$out"
      ( cd "\$src" && find . \( -path ./notes -o -path ./packaging/frozen-repo -o -path './.git' \) -prune -o \( -type f -o -type l \) -print ) | sed 's#^\./##' | while IFS= read -r rel; do
        mkdir -p "\$out/\$(dirname "\$rel")"; cp -pP "\$src/\$rel" "\$out/\$rel"; done
      printf 'BUILD PASS\n'
    else exec "$ROOT/bin/mercury-package" "\$@"; fi ;;
  init) mkdir -p "\$MERCURY_HOME"; printf '1\n' > "\$MERCURY_HOME/PROTOCOL_VERSION"; printf 'startup\n' > "\$MERCURY_HOME/STARTUP.md" ;;
  *) exit 0 ;;
esac
STUB
chmod +x "$SRC/bin/mercury"
cp -p "$ROOT/bin/mercury-package" "$ROOT/bin/mercury-install-state.sh" "$ROOT/bin/mercury-workspace.sh" "$ROOT/bin/mercury-resolve.sh" "$SRC/bin/"
cp -p "$ROOT/install.sh" "$SRC/install.sh"
printf 'local-profile\tprefix\tpackaging/frozen-repo/\tsource-only\nship\tprefix\tbin/\tfixture\nship\tprefix\ttests/\tfixture\nship\tprefix\ttemplates/\tfixture\nship\tprefix\tpackaging/\tfixture\nship\texact\tinstall.sh\tfixture\nship\texact\tPROTOCOL_VERSION\tfixture\ncollaboration-history\tprefix\tnotes/\tfixture\n' > "$SRC/packaging/manifest.tsv"
printf '1\n' > "$SRC/PROTOCOL_VERSION"; printf 'plain test\n' > "$SRC/tests/plain.test.sh"; : > "$SRC/tests/empty file"
printf 'startup\n' > "$SRC/templates/workspace/generic/STARTUP.md"; ln -s ../../../PROTOCOL_VERSION "$SRC/templates/workspace/generic/PV-link"
printf 'private\n' > "$SRC/notes/private.md"
mkdir -p "$SRC/packaging/frozen-repo"; cp -p "$ROOT/packaging/frozen-repo/install.sh" "$ROOT/packaging/frozen-repo/pre-push" "$SRC/packaging/frozen-repo/" 2>/dev/null
src_digest() { ( cd "$SRC" && find . -type f -o -type l | LC_ALL=C sort | while IFS= read -r f; do if [ -L "$f" ]; then printf 'L %s %s\n' "$f" "$(readlink "$f")"; else printf 'F %s %s %s\n' "$f" "$(sha "$f")" "$( [ -x "$f" ] && echo x || echo - )"; fi; done ) | shasum -a 256 | awk '{print $1}'; }
before_src="$(src_digest)"

# ---- dist repo: bare origin + clone, seeded like today's legacy distribution ----
ORIGIN="$WORK/origin.git"; DIST="$WORK/dist clone"
run git init -q --bare "$ORIGIN"; run git clone -q "$ORIGIN" "$DIST" 2>/dev/null
mkdir -p "$DIST/dist/bin" "$DIST/git-hooks"; printf 'old payload\n' > "$DIST/dist/bin/mercury"; printf 'protocol_version: 1\nversion: v2026.7.3.2\nexport_hash: 0000\n' > "$DIST/PROVENANCE.txt"
printf 'legacy wrapper\n' > "$DIST/install.sh"; printf 'legacy hook\n' > "$DIST/git-hooks/pre-push"; printf 'MIT\n' > "$DIST/LICENSE"; printf '# dist\n' > "$DIST/README.md"; printf '*.swp\n' > "$DIST/.gitignore"
( cd "$DIST" && run git add -A && run git commit -q -m 'legacy distribution' && run git push -q origin HEAD:main 2>/dev/null && run git branch -q -M main ) || true
( cd "$DIST" && run git checkout -q main 2>/dev/null ) || true
origin_main_before="$(run git -C "$ORIGIN" rev-parse main 2>/dev/null)"
rel() { run MERCURY_DIST_DIR="$DIST" MERCURY_CURRENT_LINK="$WORK/no-install/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" "$@"; }

# codex — 2026-09-23 — protocol_version: 1: simplified versions preserve legacy tag history.
for invalid in v2.10 v02.0 v2.00 v2.-1; do
  out="$(rel --dry-run --allow-stale --version "$invalid" 2>&1)"; rc=$?
  [ "$rc" -ne 0 ] && echo "$out" | grep -qi 'invalid version' && ok "V-invalid-$invalid" || no "V-invalid-$invalid" "rc=$rc $out"
done
out="$(rel --dry-run --allow-stale --version v2.0 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q '^RELEASE version=v2.0 ' && ok V-explicit-v2.0 || no V-explicit-v2.0 "rc=$rc $out"

# R9: canonical inventory + hash (before any release)
inv="$(run "$ROOT/bin/mercury-package" inventory "$SRC" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && printf '%s\n' "$inv" | head -1 | grep -q '^# mercury-release-inventory-v1' && printf '%s\n' "$inv" | grep -q $'^f\t755\t[0-9a-f]\{64\}\tbin/mercury$' && printf '%s\n' "$inv" | grep -q $'^f\t644\t[0-9a-f]\{64\}\tPROTOCOL_VERSION$'; then
  ok R9-inventory-canonical-modes; else no R9-inventory-canonical-modes "rc=$rc $(printf '%s\n' "$inv" | head -3)"; fi
h1="$(run "$ROOT/bin/mercury-package" hash "$SRC/bin" 2>&1 | sed -n 's/^inventory_hash=//p')"
chmod -x "$SRC/bin/mercury-workspace.sh"; h2="$(run "$ROOT/bin/mercury-package" hash "$SRC/bin" 2>&1 | sed -n 's/^inventory_hash=//p')"; chmod +x "$SRC/bin/mercury-workspace.sh"
[ -n "$h1" ] && [ "$h1" != "$h2" ] && ok R9-mode-only-change-changes-inventory-hash || no R9-mode-only-change-changes-inventory-hash "h1=$h1 h2=$h2"
inv="$(run "$ROOT/bin/mercury-package" inventory "$SRC" 2>&1)"
printf '%s\n' "$inv" | grep -q $'^l\t-\t\.\./\.\./\.\./PROTOCOL_VERSION\ttemplates/workspace/generic/PV-link$' && ok R9-symlink-row-visible || no R9-symlink-row-visible "$inv"
mkdir -p "$WORK/bad"; ln -s /etc/passwd "$WORK/bad/escape"; run "$ROOT/bin/mercury-package" inventory "$WORK/bad" >/dev/null 2>&1; [ $? -ne 0 ] && ok R9-escaping-symlink-refused || no R9-escaping-symlink-refused
# R24 (B5): a link target with a trailing newline (one or two) is refused on its raw bytes; the plain
# target is accepted and never shares an inventory with the newline variant.
mkdir -p "$WORK/nl"; printf 'x\n' > "$WORK/nl/file"; ln -s $'file\n' "$WORK/nl/link"
run "$ROOT/bin/mercury-package" inventory "$WORK/nl" >/dev/null 2>&1; [ $? -ne 0 ] && ok R24-newline-link-target-refused || no R24-newline-link-target-refused
rm "$WORK/nl/link"; ln -s $'file\n\n' "$WORK/nl/link"
run "$ROOT/bin/mercury-package" inventory "$WORK/nl" >/dev/null 2>&1; [ $? -ne 0 ] && ok R24-double-newline-link-target-refused || no R24-double-newline-link-target-refused
rm "$WORK/nl/link"; ln -s file "$WORK/nl/link"
run "$ROOT/bin/mercury-package" inventory "$WORK/nl" 2>/dev/null | grep -q $'^l\t-\tfile\tlink$' && ok R24-plain-link-target-accepted || no R24-plain-link-target-accepted
mkdir -p "$WORK/bad2"; printf 'x\n' > "$WORK/bad2/tab	name"; run "$ROOT/bin/mercury-package" inventory "$WORK/bad2" >/dev/null 2>&1; [ $? -ne 0 ] && ok R9-tab-path-refused || no R9-tab-path-refused
# R29 (S3b r3): source classification is path-exact. A path with a newline under a local-state/history prefix is ONE
# path, classified by its prefix (never two half paths, never a coverage failure - a peer's retained evidence carried
# such a directory and broke every real build); a control byte in a SHIP path stays refused, with its reason.
{ cat "$SRC/packaging/manifest.tsv"; printf 'collaboration-history\tprefix\tartifacts/\tprobe evidence\n'; } > "$WORK/r29.manifest"
mkdir -p "$SRC/artifacts/probe/new
home/tests"; printf 'x\n' > "$SRC/artifacts/probe/new
home/tests/q.sh"
out="$(run "$ROOT/bin/mercury-package" classify --source "$SRC" --manifest "$WORK/r29.manifest" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ! printf '%s' "$out" | grep -q 'UNCLASSIFIED' && ok R29-newline-path-under-history-prefix-is-one-classified-path || no R29-newline-path-under-history-prefix-is-one-classified-path "rc=$rc $(printf '%s' "$out" | grep -i 'UNCLASSIFIED\|FAIL' | head -n 2 | tr '\n' '|')"
printf 'x\n' > "$SRC/tests/bad	name.sh"
out="$(run "$ROOT/bin/mercury-package" classify --source "$SRC" --manifest "$WORK/r29.manifest" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && printf '%s' "$out" | grep -qi 'control' && ok R29-control-byte-in-ship-path-refused-with-reason || no R29-control-byte-in-ship-path-refused-with-reason "rc=$rc $(printf '%s' "$out" | tail -n 2 | tr '\n' '|' | cut -c1-160)"
rm -f "$SRC/tests/bad	name.sh"; rm -rf "$SRC/artifacts"

# R21 (B2): the REAL package build refuses a shipped symlink that points outside the source (or at a
# non-shipped path) BEFORE copying anything; an internal shipped link is exported as a link.
LSRC="$WORK/link src"; mkdir -p "$LSRC"; cp -pR "$ROOT/bin" "$ROOT/templates" "$ROOT/tests" "$ROOT/packaging" "$LSRC/"; cp -p "$ROOT/install.sh" "$ROOT/.gitignore" "$ROOT/PROTOCOL_VERSION" "$LSRC/"; mkdir -p "$LSRC/locks" "$LSRC/tasks"; cp -p "$ROOT/templates/workspace/generic/locks/README.md" "$LSRC/locks/"; cp -p "$ROOT/templates/workspace/generic/tasks/README.md" "$LSRC/tasks/"
printf 'SYNTHETIC_OUTSIDE_PAYLOAD\n' > "$WORK/outside-bytes"; ln -s "$WORK/outside-bytes" "$LSRC/bin/foreign-payload"
out="$(run "$ROOT/bin/mercury-package" build --source "$LSRC" --output "$WORK/link-export" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -q 'LINK_REJECT.*foreign-payload' && [ ! -e "$WORK/link-export/bin/foreign-payload" ] && ! echo "$out" | grep -q 'GENERIC_SMOKE' \
  && ok R21-build-refuses-escaping-source-link-before-copy-or-smoke || no R21-build-refuses-escaping-link "rc=$rc $(echo "$out" | grep -E 'LINK|BUILD' | head -3)"
rm "$LSRC/bin/foreign-payload"; ln -s ../notes/private.md "$LSRC/bin/foreign-payload"; mkdir -p "$LSRC/notes"; printf 'p\n' > "$LSRC/notes/private.md"
out="$(run "$ROOT/bin/mercury-package" build --source "$LSRC" --output "$WORK/link-export2" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -q 'LINK_REJECT.*not shipped' && ok R21-build-refuses-link-to-unshipped-path || no R21-build-refuses-unshipped-link "rc=$rc $(echo "$out" | grep LINK | head -2)"
rm "$LSRC/bin/foreign-payload"; ln -s mercury-workspace.sh "$LSRC/bin/internal-link"
out="$(run "$ROOT/bin/mercury-package" build --source "$LSRC" --output "$WORK/link-export3" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ -L "$WORK/link-export3/bin/internal-link" ] && [ "$(readlink "$WORK/link-export3/bin/internal-link")" = mercury-workspace.sh ] && echo "$out" | grep -q 'LINK_OK' \
  && ok R21-internal-link-exported-as-link || no R21-internal-link-exported-as-link "rc=$rc $(echo "$out" | grep -E 'LINK|BUILD (PASS|FAIL)' | tail -3)"
rm -rf "$LSRC" "$WORK/link-export" "$WORK/link-export2" "$WORK/link-export3"

# C15: package status is mode-aware
INST="$WORK/inst"; mkdir -p "$INST"; cp -pR "$SRC/bin" "$SRC/tests" "$SRC/templates" "$SRC/packaging" "$INST/"; cp -p "$SRC/install.sh" "$SRC/PROTOCOL_VERSION" "$INST/"; rm -rf "$INST/packaging/frozen-repo"
printf 'protocol_version: 1\nversion: inst\n' > "$INST/.mercury-install-root"
st="$(run "$ROOT/bin/mercury-package" status --source "$SRC" --installed "$INST" 2>&1 | grep '^STATUS result')"
chmod +x "$INST/tests/plain.test.sh"
st2="$(run "$ROOT/bin/mercury-package" status --source "$SRC" --installed "$INST" 2>&1 | grep -E '^(STATUS result|CHANGED)')"
chmod -x "$INST/tests/plain.test.sh"
if echo "$st" | grep -q 'result=up-to-date' && echo "$st2" | grep -q 'result=stale' && echo "$st2" | grep -q $'^CHANGED\ttests/plain.test.sh'; then ok C15-status-mode-aware; else no C15-status-mode-aware "before=$st after=$st2"; fi

# R8a: an UNKNOWN existing hook is never replaced (confirm refused, file preserved); an ABSENT hook is
# reported by dry-run and installed by the first confirm (one-time setup, asserted after R2).
printf 'somebody else\n' > "$DIST/.git/hooks/pre-push"
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -qi 'pre-push' && [ "$(cat "$DIST/.git/hooks/pre-push")" = 'somebody else' ] && [ "$(run git -C "$DIST" rev-list --count HEAD)" = 1 ] \
  && ok R8a-unknown-hook-refused-preserved || no R8a-unknown-hook-refused-preserved "rc=$rc $out"
rm -f "$DIST/.git/hooks/pre-push"
out="$(rel --dry-run --allow-stale 2>&1)"; rc=$?
echo "$out" | grep -q 'RELEASE_WARN hook=pre-push state=absent' && [ "$rc" -eq 0 ] && [ ! -e "$DIST/.git/hooks/pre-push" ] && ok R8a-dry-run-warns-absent-hook-writes-nothing || no R8a-dry-run-warns-absent-hook "rc=$rc $out"

# R1: dry-run writes nothing
dist_before="$(cd "$DIST" && run git status --porcelain | wc -l)"; head_before="$(run git -C "$DIST" rev-parse HEAD)"
out="$(rel --dry-run --allow-stale 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && echo "$out" | grep -q "^RELEASE version=$first_release " && echo "$out" | grep -q '^RELEASE_DRY_RUN PASS writes=0' && echo "$out" | grep -q '^RELEASE_PLAN' \
   && [ "$(cd "$DIST" && run git status --porcelain | wc -l)" = "$dist_before" ] && [ "$(run git -C "$DIST" rev-parse HEAD)" = "$head_before" ] && [ -z "$(run git -C "$DIST" tag -l)" ]; then
  ok R1-dry-run-plan-zero-writes; else no R1-dry-run-plan-zero-writes "rc=$rc $out"; fi

# R7: stale refusal without --allow-stale; proceeds when installed == export
out="$(rel --confirm 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -qi 'stale\|not-installed\|up-to-date' && [ "$(run git -C "$DIST" rev-list --count HEAD)" = 1 ] && ok R7-stale-source-refused || no R7-stale-source-refused "rc=$rc $out"
mkdir -p "$WORK/fake-install"; ln -s "$INST" "$WORK/fake-install/current"
out="$(run MERCURY_DIST_DIR="$DIST" MERCURY_CURRENT_LINK="$WORK/fake-install/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --dry-run 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && ! echo "$out" | grep -qi 'stale' && ok R7-up-to-date-source-accepted || no R7-up-to-date-source-accepted "rc=$rc $out"

# R2: first real release into the legacy dist repo
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
commit="$(run git -C "$DIST" rev-parse HEAD)"; tag="$(run git -C "$DIST" tag -l | head -1)"
ih="$(sha "$DIST/RELEASE-MANIFEST.tsv")"
if [ "$rc" -eq 0 ] && [ "$(run git -C "$DIST" rev-list --count HEAD)" = 2 ] && [ "$tag" = "$first_release" ] && [ "$(run git -C "$DIST" cat-file -t "$tag")" = tag ] \
   && grep -q "^inventory_hash: $ih$" "$DIST/PROVENANCE.txt" && grep -q '^provenance_format: 2$' "$DIST/PROVENANCE.txt" && grep -q "^version: $first_release$" "$DIST/PROVENANCE.txt" \
   && grep -q '^state_schema: 1$' "$DIST/PROVENANCE.txt" && grep -q '^trust: ' "$DIST/PROVENANCE.txt" && ! grep -q "$commit" "$DIST/PROVENANCE.txt" \
   && run git -C "$DIST" log -1 --format=%B | grep -q "^Inventory-Hash: $ih$" && [ -z "$(cd "$DIST" && run git status --porcelain)" ] \
   && cmp -s "$DIST/dist/bin/mercury" "$SRC/bin/mercury" && [ ! -e "$DIST/dist/notes" ] && [ ! -e "$DIST/dist/packaging/frozen-repo" ] \
   && cmp -s "$DIST/install.sh" "$ROOT/packaging/frozen-repo/install.sh" && cmp -s "$DIST/git-hooks/pre-push" "$ROOT/packaging/frozen-repo/pre-push" \
   && echo "$out" | grep -q '^RELEASE PASS' && echo "$out" | grep -q 'push origin main --follow-tags' \
   && grep -q '^furniture_hash: [0-9a-f]\{64\}$' "$DIST/PROVENANCE.txt" && [ -L "$DIST/.git/hooks/pre-push" ] && echo "$out" | grep -q '^RELEASE_HOOK installed='; then
  ok R2-first-release-commit-tag-provenance-furniture; else no R2-first-release "rc=$rc tag=$tag $(echo "$out" | tail -4)"; fi
run "$ROOT/bin/mercury-package" inventory "$DIST/dist" > "$WORK/recomputed.tsv" 2>/dev/null
cmp -s "$WORK/recomputed.tsv" "$DIST/RELEASE-MANIFEST.tsv" && ok R2-manifest-matches-dist-tree || no R2-manifest-matches-dist-tree "$(diff "$WORK/recomputed.tsv" "$DIST/RELEASE-MANIFEST.tsv" | head -5)"
[ "$(src_digest)" = "$before_src" ] && ok R2-source-home-untouched || no R2-source-home-untouched

# R3: idempotence (no new commit, tag, or metadata drift)
prov_before="$(sha "$DIST/PROVENANCE.txt")"
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q "^RELEASE result=no-op already_released=$first_release" && [ "$(run git -C "$DIST" rev-list --count HEAD)" = 2 ] && [ "$(run git -C "$DIST" tag -l | wc -l)" = 1 ] && [ "$(sha "$DIST/PROVENANCE.txt")" = "$prov_before" ] \
  && ok R3-identical-release-is-no-op || no R3-identical-release-is-no-op "rc=$rc $out"

# R17: a committed release whose tag went missing is repaired on the next run, never re-released
run git -C "$DIST" tag -d "$first_release" >/dev/null 2>&1
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q "^RELEASE_REPAIR tag=$first_release " && [ "$(run git -C "$DIST" rev-list --count HEAD)" = 2 ] && [ "$(run git -C "$DIST" rev-parse "$first_release^{commit}")" = "$(run git -C "$DIST" rev-parse HEAD)" ] \
  && ok R17-missing-tag-repaired-without-new-release || no R17-missing-tag-repaired "rc=$rc $out"

# R4: mode-only change -> new release with .1 suffix; dist file 755
chmod +x "$SRC/tests/plain.test.sh"
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ "$(run git -C "$DIST" rev-list --count HEAD)" = 3 ] && run git -C "$DIST" tag -l | grep -qx "v2.1" && [ -x "$DIST/dist/tests/plain.test.sh" ] \
  && grep -q $'^f\t755\t[0-9a-f]*\ttests/plain.test.sh$' "$DIST/RELEASE-MANIFEST.tsv" && ok R4-mode-only-change-releases-with-suffix || no R4-mode-only-change "rc=$rc $(run git -C "$DIST" tag -l | tr '\n' ' ') $out"

# R5: deleted source file -> removed from dist and manifest
rm "$SRC/tests/empty file"
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && [ ! -e "$DIST/dist/tests/empty file" ] && ! grep -q 'empty file' "$DIST/RELEASE-MANIFEST.tsv" && run git -C "$DIST" tag -l | grep -qx "v2.2" && ok R5-deleted-file-removed || no R5-deleted-file-removed "rc=$rc $out"

# R14: a change ONLY in the wrapper, then ONLY in the hook, each releases exactly once with the same
# inventory_hash and a new furniture_hash; an unchanged rerun is a no-op again.
ih_before="$(sha "$DIST/RELEASE-MANIFEST.tsv")"; fh_before="$(sed -n 's/^furniture_hash: //p' "$DIST/PROVENANCE.txt")"
printf '# wrapper fix\n' >> "$SRC/packaging/frozen-repo/install.sh"
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
fh_after="$(sed -n 's/^furniture_hash: //p' "$DIST/PROVENANCE.txt")"
[ "$rc" -eq 0 ] && run git -C "$DIST" tag -l | grep -qx "v2.3" && [ "$(sha "$DIST/RELEASE-MANIFEST.tsv")" = "$ih_before" ] && [ "$fh_after" != "$fh_before" ] \
  && tail -1 "$DIST/install.sh" | grep -q 'wrapper fix' && ok R14-wrapper-only-change-releases || no R14-wrapper-only-change "rc=$rc $out"
printf '# hook fix\n' >> "$SRC/packaging/frozen-repo/pre-push"
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && run git -C "$DIST" tag -l | grep -qx "v2.4" && tail -1 "$DIST/git-hooks/pre-push" | grep -q 'hook fix' && ok R14-hook-only-change-releases || no R14-hook-only-change "rc=$rc $out"
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q "^RELEASE result=no-op already_released=v2.4" && ok R14-unchanged-after-furniture-is-no-op || no R14-unchanged-no-op "rc=$rc $out"

# R23 (B4): the source wrapper's own mode is irrelevant (contract mode 755): chmod 644 in the source is
# a no-op release, and the stamped furniture is executable.
fh_now="$(sed -n 's/^furniture_hash: //p' "$DIST/PROVENANCE.txt")"; chmod 644 "$SRC/packaging/frozen-repo/install.sh"
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q '^RELEASE result=no-op' && [ "$(sed -n 's/^furniture_hash: //p' "$DIST/PROVENANCE.txt")" = "$fh_now" ] && [ -x "$DIST/install.sh" ] \
  && ok R23-source-furniture-mode-does-not-churn || no R23-source-furniture-mode "rc=$rc $out"
chmod 755 "$SRC/packaging/frozen-repo/install.sh"

# R6: same version label with different bytes -> refused, nothing written
printf 'changed\n' >> "$SRC/tests/plain.test.sh"; head_before="$(run git -C "$DIST" rev-parse HEAD)"
out="$(rel --confirm --allow-stale --version "v2.2" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ "$(run git -C "$DIST" rev-parse HEAD)" = "$head_before" ] && [ -z "$(cd "$DIST" && run git status --porcelain)" ] && ok R6-reused-version-different-bytes-refused || no R6-reused-version "rc=$rc $out"
out="$(rel --confirm --allow-stale --version "v2.9" 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && run git -C "$DIST" tag -l | grep -qx "v2.9" && ok R6-explicit-new-version-accepted || no R6-explicit-new-version "rc=$rc $out"

# Numeric carry, not calendar/date-tag sorting; dry-run must leave the current release untouched.
cp -p "$SRC/tests/plain.test.sh" "$WORK/version-plain.keep"
printf "next version\n" >> "$SRC/tests/plain.test.sh"
run git -C "$DIST" tag v2099.12.31.9
out="$(rel --dry-run --allow-stale 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q '^RELEASE version=v3.0 ' && ok V-carry-v2.9-to-v3.0 || no V-carry-v2.9-to-v3.0 "rc=$rc $out"
run git -C "$DIST" tag v9.9; run git -C "$DIST" tag v10.0
out="$(rel --dry-run --allow-stale 2>&1)"; rc=$?
[ "$rc" -eq 0 ] && echo "$out" | grep -q '^RELEASE version=v10.1 ' && ok V-numeric-order-across-major-digits || no V-numeric-order-across-major-digits "rc=$rc $out"
run git -C "$DIST" tag -d v2099.12.31.9 v9.9 v10.0 >/dev/null
cp -p "$WORK/version-plain.keep" "$SRC/tests/plain.test.sh"

# R8b: dirty dist tree refused (unrelated file preserved); wrong branch refused
printf 'unrelated\n' > "$DIST/scratch.txt"; head_before="$(run git -C "$DIST" rev-parse HEAD)"; printf 'more\n' >> "$SRC/tests/plain.test.sh"
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && [ -f "$DIST/scratch.txt" ] && [ "$(run git -C "$DIST" rev-parse HEAD)" = "$head_before" ] && ok R8b-dirty-dist-refused-preserved || no R8b-dirty-dist "rc=$rc $out"
rm "$DIST/scratch.txt"; ( cd "$DIST" && run git checkout -q -b side )
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -qi 'branch' && ok R8b-wrong-branch-refused || no R8b-wrong-branch "rc=$rc $out"
( cd "$DIST" && run git checkout -q main )

# R8c: a foreign root entry in the dist tree is refused (nothing unintended gets published)
printf 'secret\n' > "$DIST/notes.txt"; ( cd "$DIST" && run git add notes.txt && run git commit -q -m 'stray' )
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -qi 'allow' && ok R8c-foreign-root-entry-refused || no R8c-foreign-root-entry "rc=$rc $out"
( cd "$DIST" && run git reset -q --hard HEAD~1 )

# R10: pre-push hook verifies pushed OIDs from stdin
HOOK="$DIST/git-hooks/pre-push"; good="$(run git -C "$DIST" rev-parse HEAD)"; legacy="$(run git -C "$DIST" rev-parse "HEAD~$(( $(run git -C "$DIST" rev-list --count HEAD) - 1 ))")"
hook() { ( cd "$DIST" && printf '%s\n' "$1" | run MERCURY_DIST_REMOTE_ALLOWLIST="$ORIGIN" MERCURY_VERIFIER="$ROOT/bin/mercury-package" "$TEST_SHELL" "$HOOK" origin "$ORIGIN" ); }
hook "refs/heads/main $good refs/heads/main $legacy" >/dev/null 2>&1 && ok R10-hook-accepts-release-commit || no R10-hook-accepts-release-commit
hook "refs/heads/main $legacy refs/heads/main 0000000000000000000000000000000000000000" >/dev/null 2>&1; [ $? -ne 0 ] && ok R10-hook-refuses-pre-release-commit || no R10-hook-refuses-pre-release-commit
tagsha="$(run git -C "$DIST" rev-parse "v2.9")"
hook "refs/tags/v2.9 $tagsha refs/tags/v2.9 0000000000000000000000000000000000000000" >/dev/null 2>&1 && ok R10-hook-peels-annotated-tag || no R10-hook-peels-annotated-tag
printf 'tamper\n' >> "$DIST/dist/bin/mercury"; ( cd "$DIST" && run git commit -q -am 'tamper' ); bad="$(run git -C "$DIST" rev-parse HEAD)"
hook "refs/heads/main $bad refs/heads/main $good" >/dev/null 2>&1; [ $? -ne 0 ] && ok R10-hook-refuses-tampered-payload || no R10-hook-refuses-tampered-payload
hook "refs/heads/main $good refs/heads/main $legacy" >/dev/null 2>&1 && ok R10-hook-verifies-oid-not-worktree || no R10-hook-verifies-oid-not-worktree
( cd "$DIST" && run git reset -q --hard "$good" )
hook "refs/heads/main 0000000000000000000000000000000000000000 refs/heads/main $good" >/dev/null 2>&1 && ok R10-hook-allows-deletion-update || no R10-hook-allows-deletion-update
( cd "$DIST" && printf 'refs/heads/main %s refs/heads/main %s\n' "$good" "$legacy" | run "$TEST_SHELL" "$HOOK" origin "https://example.invalid/x.git" ) >/dev/null 2>&1; [ $? -ne 0 ] && ok R10-hook-still-refuses-wrong-remote || no R10-hook-still-refuses-wrong-remote
# R16: a commit that ships a FORGING verifier (prints the committed manifest, touches a sentinel) with a
# tampered payload must be refused by the TRUSTED verifier, and the forging code must never run.
printf '#!/usr/bin/env bash\ntouch "%s"\ncat "$(dirname "$0")/../../RELEASE-MANIFEST.tsv" 2>/dev/null || true\n' "$WORK/forged-sentinel" > "$DIST/dist/bin/mercury-package"
printf 'tamper\n' >> "$DIST/dist/bin/mercury"
( cd "$DIST" && run git commit -q -am 'forging verifier' ); forged="$(run git -C "$DIST" rev-parse HEAD)"
hook "refs/heads/main $forged refs/heads/main $good" >/dev/null 2>&1; frc=$?
[ "$frc" -ne 0 ] && [ ! -e "$WORK/forged-sentinel" ] && ok R16-hook-refuses-forging-verifier-without-running-it || no R16-hook-forging-verifier "rc=$frc sentinel=$( [ -e "$WORK/forged-sentinel" ] && echo RAN )"
( cd "$DIST" && run git reset -q --hard "$good" )
# R22 (B3): exact tree verification — wrapper-only tamper, an unlisted git-hooks file, and a tracked
# dist/ file hidden from `git archive` by export-ignore are all refused; a real local push exercises the
# installed hook for the release commit (accepted), the tampered commit (refused) and an annotated tag.
printf '\n# unaccounted wrapper alteration\n' >> "$DIST/install.sh"; ( cd "$DIST" && run git commit -q -am 'wrapper tamper' ); t1="$(run git -C "$DIST" rev-parse HEAD)"
hook "refs/heads/main $t1 refs/heads/main $good" >/dev/null 2>&1; [ $? -ne 0 ] && ok R22-hook-refuses-furniture-hash-mismatch || no R22-hook-refuses-furniture-hash-mismatch
( cd "$DIST" && run git reset -q --hard "$good" )
printf 'private\n' > "$DIST/git-hooks/private.txt"; ( cd "$DIST" && run git add git-hooks/private.txt && run git commit -q -m 'unlisted hook file' ); t2="$(run git -C "$DIST" rev-parse HEAD)"
hook "refs/heads/main $t2 refs/heads/main $good" >/dev/null 2>&1; [ $? -ne 0 ] && ok R22-hook-refuses-unlisted-git-hooks-file || no R22-hook-refuses-unlisted-git-hooks-file
( cd "$DIST" && run git reset -q --hard "$good" )
printf 'secret.txt export-ignore\n' > "$DIST/dist/.gitattributes"; printf 'SYNTHETIC_UNINVENTORIED\n' > "$DIST/dist/secret.txt"
( cd "$DIST" && run git add -A dist && run git commit -q -m 'hidden tracked file' ); t3="$(run git -C "$DIST" rev-parse HEAD)"
hook "refs/heads/main $t3 refs/heads/main $good" >/dev/null 2>&1; [ $? -ne 0 ] && ok R22-hook-refuses-export-ignore-hidden-tracked-file || no R22-hook-refuses-export-ignore-hidden-tracked-file
( cd "$DIST" && run git reset -q --hard "$good" )
push() { ( cd "$DIST" && run MERCURY_DIST_REMOTE_ALLOWLIST="$ORIGIN" git push -q origin "$@" ); }
push "$good:refs/heads/pushed-release" >/dev/null 2>&1 && [ "$(run git -C "$ORIGIN" rev-parse refs/heads/pushed-release)" = "$good" ] && ok R22-real-push-accepts-release-commit || no R22-real-push-accepts-release-commit
push "v2.9" >/dev/null 2>&1 && [ "$(run git -C "$ORIGIN" rev-parse "v2.9^{commit}")" = "$(run git -C "$DIST" rev-parse "v2.9^{commit}")" ] && ok R22-real-push-accepts-annotated-tag || no R22-real-push-accepts-annotated-tag
push "$t1:refs/heads/pushed-tamper" >/dev/null 2>&1; prc=$?
[ "$prc" -ne 0 ] && ! run git -C "$ORIGIN" rev-parse --verify -q refs/heads/pushed-tamper >/dev/null 2>&1 && ok R22-real-push-refuses-tampered-commit || no R22-real-push-refuses-tampered-commit "rc=$prc"

# R11: wrapper — integrity first, version label, overrides forwarded, legacy dev retained
CLONE="$WORK/consumer clone"; run git clone -q "$DIST" "$CLONE" 2>/dev/null
H2="$WORK/home2"; mkdir -p "$H2/.local/share/mercury/versions/dev"; printf 'protocol_version: 1\nversion: dev\n' > "$H2/.local/share/mercury/versions/dev/.mercury-install-root"; printf 'active\n' > "$H2/.local/share/mercury/versions/dev/sentinel"; ln -s "$H2/.local/share/mercury/versions/dev" "$H2/.local/share/mercury/current"
sha_short="$(run git -C "$CLONE" rev-parse --short HEAD)"
out="$(cd "$CLONE" && env -i PATH="$PATH" HOME="$H2" TMPDIR="$WORK" MERCURY_TELEMETRY_DISABLE=1 "$TEST_SHELL" ./install.sh --dry-run --bin-dir "$WORK/bin2" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && echo "$out" | grep -q "INSTALL_DRY_RUN version=v2.9-$sha_short " && echo "$out" | grep -q "^PLAN bin_dir=$WORK/bin2$" && echo "$out" | grep -q '^WRAPPER integrity=verified'; then
  ok R11-wrapper-dry-run-version-and-forwarded-override; else no R11-wrapper-dry-run "rc=$rc $(echo "$out" | head -4)"; fi
out="$(cd "$CLONE" && env -i PATH="$PATH" HOME="$H2" TMPDIR="$WORK" MERCURY_TELEMETRY_DISABLE=1 "$TEST_SHELL" ./install.sh --bin-dir "$WORK/bin2" --project "$WORK" 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ -d "$H2/.local/share/mercury/versions/v2.9-$sha_short" ] && [ "$(cat "$H2/.local/share/mercury/versions/dev/sentinel")" = active ] \
   && [ "$(readlink "$H2/.local/share/mercury/current")" = "$H2/.local/share/mercury/versions/v2.9-$sha_short" ]; then
  ok R11-wrapper-legacy-dev-retained-fresh-version; else no R11-wrapper-legacy "rc=$rc $(echo "$out" | tail -4)"; fi
out="$(cd "$CLONE" && env -i PATH="$PATH" HOME="$H2" TMPDIR="$WORK" MERCURY_TELEMETRY_DISABLE=1 "$TEST_SHELL" ./install.sh --bin-dir "$WORK/bin2" --project "$WORK" 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -qi 'immutable\|already exists' && ok R11-wrapper-repeat-install-refused-not-overwritten || no R11-wrapper-repeat "rc=$rc $out"
printf 'tamper\n' >> "$CLONE/dist/bin/mercury"
out="$(cd "$CLONE" && env -i PATH="$PATH" HOME="$H2" TMPDIR="$WORK" MERCURY_TELEMETRY_DISABLE=1 "$TEST_SHELL" ./install.sh --dry-run 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && echo "$out" | grep -qi 'integrity' && ok R11-wrapper-refuses-tampered-payload || no R11-wrapper-tampered "rc=$rc $out"
( cd "$CLONE" && run git checkout -q -- dist )
printf 'garbage\n' > "$CLONE/PROVENANCE.txt"
out="$(cd "$CLONE" && env -i PATH="$PATH" HOME="$H2" TMPDIR="$WORK" MERCURY_TELEMETRY_DISABLE=1 "$TEST_SHELL" ./install.sh --dry-run 2>&1)"; rc=$?
[ "$rc" -ne 0 ] && ok R11-wrapper-refuses-malformed-provenance || no R11-wrapper-malformed "rc=$rc $out"
( cd "$CLONE" && run git checkout -q -- PROVENANCE.txt )

# R12: push never invoked
[ "$(run git -C "$ORIGIN" rev-parse main)" = "$origin_main_before" ] && ok R12-origin-never-pushed || no R12-origin-never-pushed

# R15: a failure at publication (git update-ref refused by a shim) must leave HEAD, index, tracked paths
# and untracked additions exactly as before — on a legacy repo (release paths absent from HEAD) and on a
# repo that already carries a release.
# The tools prepend $HOME/.local/bin to PATH, so a fault-injection shim must live there (test HOME).
mkdir -p "$TEST_HOME/.local/bin"; real_git="$(command -v git)"
printf '#!/usr/bin/env bash\nfor a in "$@"; do [ "$a" = update-ref ] && { echo "shim: update-ref refused" >&2; exit 1; }; done\nexec "%s" "$@"\n' "$real_git" > "$TEST_HOME/.local/bin/git"; chmod +x "$TEST_HOME/.local/bin/git"
ORIGIN3="$WORK/origin3.git"; DIST3="$WORK/dist3"; run git init -q --bare "$ORIGIN3"; run git clone -q "$ORIGIN3" "$DIST3" 2>/dev/null
mkdir -p "$DIST3/dist"; printf 'x\n' > "$DIST3/dist/old"; printf 'MIT\n' > "$DIST3/LICENSE"; printf 'legacy\n' > "$DIST3/install.sh"
( cd "$DIST3" && run git add -A && run git commit -q -m legacy && run git branch -q -M main )
head3="$(run git -C "$DIST3" rev-parse HEAD)"
out="$(env -i PATH="$PATH" HOME="$TEST_HOME" TMPDIR="$WORK" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_DIST_DIR="$DIST3" MERCURY_CURRENT_LINK="$WORK/no-install/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --confirm --allow-stale 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ "$(run git -C "$DIST3" rev-parse HEAD)" = "$head3" ] && [ -z "$(cd "$DIST3" && run git status --porcelain --untracked-files=all)" ] \
   && [ "$(cat "$DIST3/dist/old")" = x ] && [ "$(cat "$DIST3/install.sh")" = legacy ] && [ ! -e "$DIST3/RELEASE-MANIFEST.tsv" ] && [ -z "$(run git -C "$DIST3" tag -l)" ]; then
  ok R15-publication-failure-restores-legacy-repo; else no R15-publication-failure-legacy "rc=$rc status=[$(cd "$DIST3" && run git status --porcelain)] $(echo "$out" | tail -3)"; fi
head_r="$(run git -C "$DIST" rev-parse HEAD)"; printf 'yet another change\n' >> "$SRC/tests/plain.test.sh"
out="$(env -i PATH="$PATH" HOME="$TEST_HOME" TMPDIR="$WORK" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_DIST_DIR="$DIST" MERCURY_CURRENT_LINK="$WORK/no-install/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --confirm --allow-stale 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && [ "$(run git -C "$DIST" rev-parse HEAD)" = "$head_r" ] && [ -z "$(cd "$DIST" && run git status --porcelain --untracked-files=all)" ] \
   && run "$ROOT/bin/mercury-package" inventory "$DIST/dist" 2>/dev/null | cmp -s - "$DIST/RELEASE-MANIFEST.tsv"; then
  ok R15-publication-failure-restores-released-repo; else no R15-publication-failure-released "rc=$rc status=[$(cd "$DIST" && run git status --porcelain)] $(echo "$out" | tail -3)"; fi
rm -f "$TEST_HOME/.local/bin/git"

# R18 (B1): SIGTERM immediately AFTER a real, successful update-ref: the published tree is kept and
# finalized (tag), never restored over; a retry is a no-op. SIGKILL at write-tree (after sync, before
# publication): the retry recovers the interrupted transaction and releases. A branch moved by someone
# else while a transaction is pending is preserved and reported, never rolled back.
mkdir -p "$TEST_HOME/.local/bin"; real_git="$(command -v git)"
printf '#!/usr/bin/env bash\n"%s" "$@"; rc=$?\nfor a in "$@"; do [ "$a" = update-ref ] && [ "$rc" -eq 0 ] && kill -TERM "$PPID"; done\nexit $rc\n' "$real_git" > "$TEST_HOME/.local/bin/git"; chmod +x "$TEST_HOME/.local/bin/git"
printf 'crash payload\n' >> "$SRC/tests/plain.test.sh"; head_c="$(run git -C "$DIST" rev-parse HEAD)"
out="$(env -i PATH="$PATH" HOME="$TEST_HOME" TMPDIR="$WORK" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_DIST_DIR="$DIST" MERCURY_CURRENT_LINK="$WORK/no-install/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --confirm --allow-stale 2>&1)"; rc=$?
rm -f "$TEST_HOME/.local/bin/git"
head_after="$(run git -C "$DIST" rev-parse HEAD)"; newtag="$(run git -C "$DIST" tag --points-at HEAD | head -1)"
out2="$(rel --confirm --allow-stale 2>&1)"; rc2=$?
if [ "$head_after" != "$head_c" ] && [ -z "$(cd "$DIST" && run git status --porcelain --untracked-files=all)" ] && [ "$(run git -C "$DIST" rev-parse "$newtag^{commit}" 2>/dev/null)" = "$head_after" ] \
   && [ ! -e "$DIST/.git/mercury-release.journal" ] && [ "$rc2" -eq 0 ] && echo "$out2" | grep -q '^RELEASE result=no-op' && [ "$(run git -C "$DIST" rev-parse HEAD)" = "$head_after" ]; then
  ok R18-term-after-publication-keeps-committed-tree; else no R18-term-after-publication "rc=$rc rc2=$rc2 head_moved=$([ "$head_after" != "$head_c" ] && echo yes) status=[$(cd "$DIST" && run git status --porcelain)] tag=$newtag journal=$( [ -e "$DIST/.git/mercury-release.journal" ] && echo present) $(echo "$out" | tail -2)"; fi
printf '#!/usr/bin/env bash\n# kill the tool main process: the highest ancestor in the CONTIGUOUS chain of processes running it\n# (forked subshells share its command line; the chain ends at the test script)\nfor a in "$@"; do if [ "$a" = write-tree ]; then p=$PPID; top=""; while [ "$p" -gt 1 ]; do if ps -o args= -p "$p" | grep -q "bin/mercury-release"; then top=$p; p=$(ps -o ppid= -p "$p" | tr -d " "); else break; fi; done; [ -n "$top" ] && { kill -KILL "$top"; sleep 1; }; fi; done\nexec "%s" "$@"\n' "$real_git" > "$TEST_HOME/.local/bin/git"; chmod +x "$TEST_HOME/.local/bin/git"
printf 'second crash payload\n' >> "$SRC/tests/plain.test.sh"; head_k="$(run git -C "$DIST" rev-parse HEAD)"
out="$(env -i PATH="$PATH" HOME="$TEST_HOME" TMPDIR="$WORK" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_DIST_DIR="$DIST" MERCURY_CURRENT_LINK="$WORK/no-install/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --confirm --allow-stale 2>&1)"; rc=$?
rm -f "$TEST_HOME/.local/bin/git"; sleep 2   # let the killed tool's subshells (lock holders) exit
dirty="$(cd "$DIST" && run git status --porcelain --untracked-files=all | wc -l | tr -d ' ')"; jpresent=0; [ -e "$DIST/.git/mercury-release.journal" ] && jpresent=1
out2="$(rel --dry-run --allow-stale 2>&1)"; drc=$?
out3="$(rel --confirm --allow-stale 2>&1)"; rc3=$?
if [ "$rc" -ne 0 ] && [ "$jpresent" -eq 1 ] && { [ "$drc" -ne 0 ] || echo "$out2" | grep -q 'RELEASE_WARN transaction=pending'; } && [ ! -e "$DIST/.git/mercury-release.journal.dryrun-touched" ] && [ "$rc3" -eq 0 ] && echo "$out3" | grep -q '^RELEASE_RECOVERED' && echo "$out3" | grep -q '^RELEASE PASS' \
   && [ "$(run git -C "$DIST" rev-parse HEAD~1)" = "$head_k" ] && [ -z "$(cd "$DIST" && run git status --porcelain --untracked-files=all)" ] && [ ! -e "$DIST/.git/mercury-release.journal" ]; then
  ok R19-kill-before-publication-retry-recovers-and-releases; else no R19-kill-before-publication "rc=$rc journal=$jpresent dirty=$dirty dry=$drc rc3=$rc3 $(echo "$out3" | grep -E 'RELEASE|mercury-release' | head -3)"; fi
# R19b: SIGKILL AFTER the worktree sync (at the index reset): the retry rolls the owned files back and releases.
mkshim() { # $1 = git verb to kill at
  printf '#!/usr/bin/env bash\nfor a in "$@"; do if [ "$a" = %s ]; then p=$PPID; top=""; while [ "$p" -gt 1 ]; do if ps -o args= -p "$p" | grep -q "bin/mercury-release"; then top=$p; p=$(ps -o ppid= -p "$p" | tr -d " "); else break; fi; done; [ -n "$top" ] && { kill -KILL "$top"; sleep 1; }; fi; done\nexec "%s" "$@"\n' "$1" "$real_git" > "$TEST_HOME/.local/bin/git"; chmod +x "$TEST_HOME/.local/bin/git"; }
killed_release() { env -i PATH="$PATH" HOME="$TEST_HOME" TMPDIR="$WORK" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_DIST_DIR="$DIST" MERCURY_CURRENT_LINK="$WORK/no-install/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --confirm --allow-stale; local rc=$?; rm -f "$TEST_HOME/.local/bin/git"; sleep 2; return $rc; }
mkshim reset; printf 'post-sync crash payload\n' >> "$SRC/tests/plain.test.sh"; head_s="$(run git -C "$DIST" rev-parse HEAD)"
killed_release >/dev/null 2>&1; krc=$?
jp=0; [ -e "$DIST/.git/mercury-release.journal" ] && jp=1; dirty="$(cd "$DIST" && run git status --porcelain --untracked-files=all | wc -l | tr -d ' ')"
out3="$(rel --confirm --allow-stale 2>&1)"; rc3=$?
if [ "$krc" -ne 0 ] && [ "$jp" -eq 1 ] && [ "$dirty" -gt 0 ] && [ "$rc3" -eq 0 ] && echo "$out3" | grep -q '^RELEASE_RECOVERED rolled_back_to=' && echo "$out3" | grep -q '^RELEASE PASS' \
   && [ "$(run git -C "$DIST" rev-parse HEAD~1)" = "$head_s" ] && [ -z "$(cd "$DIST" && run git status --porcelain --untracked-files=all)" ] && [ ! -e "$DIST/.git/mercury-release.journal" ]; then
  ok R19b-kill-after-sync-retry-rolls-back-and-releases; else no R19b-kill-after-sync "krc=$krc journal=$jp dirty=$dirty rc3=$rc3 $(echo "$out3" | grep -E 'RELEASE|mercury-release' | head -3)"; fi
mkshim reset
printf 'third crash payload\n' >> "$SRC/tests/plain.test.sh"
env -i PATH="$PATH" HOME="$TEST_HOME" TMPDIR="$WORK" MERCURY_DISABLE_LOCAL_PROFILE=1 MERCURY_TELEMETRY_DISABLE=1 MERCURY_DIST_DIR="$DIST" MERCURY_CURRENT_LINK="$WORK/no-install/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --confirm --allow-stale >/dev/null 2>&1
rm -f "$TEST_HOME/.local/bin/git"; sleep 2
# Move the branch WITHOUT touching the dirty index/worktree (a plain commit would sweep the staged release in).
moved="$(cd "$DIST" && run git commit-tree "HEAD^{tree}" -p HEAD -m 'someone moved the branch')"; ( cd "$DIST" && run git update-ref refs/heads/main "$moved" )
out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
if [ "$rc" -ne 0 ] && echo "$out" | grep -qi 'branch now points' && [ -e "$DIST/.git/mercury-release.journal" ] && [ "$(run git -C "$DIST" rev-parse HEAD)" = "$moved" ] && [ -n "$(cd "$DIST" && run git status --porcelain)" ]; then
  ok R20-branch-moved-during-interrupted-release-preserved-and-reported; else no R20-branch-moved "rc=$rc $(echo "$out" | tail -2)"; fi
rm -f "$DIST/.git/mercury-release.journal"; ( cd "$DIST" && run git reset -q --hard HEAD )

# R26 (RB1): post-crash Operator edits are never overwritten or deleted. After a SIGKILL (a) before any
# mutation, (b) after the worktree sync, (c) after publication, the Operator edits a tracked release file
# and adds a new one (variant: staged). The retry refuses with the exact paths, keeps both edits, keeps
# the journal when a transaction is pending, and only after the Operator reverts does it recover.
conflict_case() { # $1 kill verb, $2 stage(0/1), $3 label
  local verb="$1" stage="$2" label="$3" head_x rc out krc jp
  printf '%s crash payload\n' "$label" >> "$SRC/tests/plain.test.sh"; head_x="$(run git -C "$DIST" rev-parse HEAD)"
  mkshim "$verb"; killed_release >/dev/null 2>&1; krc=$?
  printf 'OPERATOR EDIT AFTER CRASH\n' > "$DIST/dist/tests/plain.test.sh"; printf 'OPERATOR NEW FILE AFTER CRASH\n' > "$DIST/dist/operator-note.txt"
  [ "$stage" -eq 1 ] && ( cd "$DIST" && run git add -A -- dist )
  out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
  jp=0; [ -e "$DIST/.git/mercury-release.journal" ] && jp=1
  if [ "$krc" -ne 0 ] && [ "$rc" -ne 0 ] && [ "$(cat "$DIST/dist/tests/plain.test.sh")" = 'OPERATOR EDIT AFTER CRASH' ] && [ "$(cat "$DIST/dist/operator-note.txt" 2>/dev/null)" = 'OPERATOR NEW FILE AFTER CRASH' ] \
     && echo "$out" | grep -q 'dist/tests/plain.test.sh' && echo "$out" | grep -q 'dist/operator-note.txt'; then
    ok "R26-$label-postcrash-edits-preserved-and-reported (journal=$jp)"; else no "R26-$label-postcrash-edits" "krc=$krc rc=$rc journal=$jp $(echo "$out" | grep -E 'RELEASE|mercury-release' | head -4)"; fi
  # Operator resolves: revert the edit and remove the note -> the next run recovers cleanly.
  ( cd "$DIST" && run git reset -q -- dist >/dev/null 2>&1; run git checkout -q -- dist/tests/plain.test.sh 2>/dev/null || true ); rm -f "$DIST/dist/operator-note.txt"
  out="$(rel --confirm --allow-stale 2>&1)"; rc=$?
  [ "$rc" -eq 0 ] && [ -z "$(cd "$DIST" && run git status --porcelain --untracked-files=all)" ] && [ ! -e "$DIST/.git/mercury-release.journal" ] \
    && ok "R26-$label-recovers-after-operator-resolves" || no "R26-$label-recovers-after-resolve" "rc=$rc status=[$(cd "$DIST" && run git status --porcelain)] $(echo "$out" | grep -E 'RELEASE|mercury-release' | head -3)"
}
conflict_case write-tree 0 before-mutation
conflict_case reset 0 after-sync
conflict_case reset 1 after-sync-staged
conflict_case update-ref 0 after-publish
# after a post-publication conflict the tag must have been finalized (refs are not files) and the published commit kept
[ -n "$(run git -C "$DIST" tag --points-at HEAD)" ] && ok R26-after-publish-tag-finalized-despite-conflict || no R26-after-publish-tag-finalized "$(run git -C "$DIST" tag --points-at HEAD)"

# R25 (RB2): the hook applies the canonical link rules to git objects: an absolute or escaping link target
# with a MATCHING manifest row and inventory_hash is refused (stdin and real push); a link row whose mode
# column is not '-' is refused; the valid release still pushes.
craft_link() { # $1 target
  local man="$DIST/RELEASE-MANIFEST.tsv" h
  rm -f "$DIST/dist/templates/workspace/generic/PV-link"; ln -s "$1" "$DIST/dist/templates/workspace/generic/PV-link"
  awk -F '\t' -v t="$1" 'BEGIN{OFS="\t"} $4=="templates/workspace/generic/PV-link"{print "l","-",t,$4; next} {print}' "$man" > "$man.new" && mv "$man.new" "$man"
  h="$(sha "$man")"; sed -i "s/^inventory_hash: .*/inventory_hash: $h/" "$DIST/PROVENANCE.txt"
  ( cd "$DIST" && run git add -A && run git commit -q -m "crafted link $1" ); run git -C "$DIST" rev-parse HEAD
}
good="$(run git -C "$DIST" rev-parse HEAD)"
bad1="$(craft_link /outside/synthetic-target)"
run "$ROOT/bin/mercury-package" inventory "$DIST/dist" >/dev/null 2>&1; irc=$?
hook "refs/heads/main $bad1 refs/heads/main $good" >/dev/null 2>&1; hrc=$?
[ "$irc" -ne 0 ] && [ "$hrc" -ne 0 ] && ok R25-hook-refuses-absolute-link-with-matching-inventory || no R25-hook-absolute-link "inventory=$irc hook=$hrc"
push "$bad1:refs/heads/pushed-bad-link" >/dev/null 2>&1; prc=$?
[ "$prc" -ne 0 ] && ! run git -C "$ORIGIN" rev-parse --verify -q refs/heads/pushed-bad-link >/dev/null 2>&1 && ok R25-real-push-refuses-absolute-link || no R25-real-push-absolute-link "rc=$prc"
( cd "$DIST" && run git reset -q --hard "$good" )
bad2="$(craft_link ../../../../outside-relative)"
hook "refs/heads/main $bad2 refs/heads/main $good" >/dev/null 2>&1; hrc=$?
[ "$hrc" -ne 0 ] && ok R25-hook-refuses-relative-escaping-link || no R25-hook-relative-escape "hook=$hrc"
( cd "$DIST" && run git reset -q --hard "$good" )
# link row typed wrongly (mode column 755 instead of '-'), bytes otherwise consistent
man="$DIST/RELEASE-MANIFEST.tsv"; awk -F '\t' 'BEGIN{OFS="\t"} $1=="l"{print $1,"755",$3,$4; next} {print}' "$man" > "$man.new" && mv "$man.new" "$man"; h="$(sha "$man")"; sed -i "s/^inventory_hash: .*/inventory_hash: $h/" "$DIST/PROVENANCE.txt"
( cd "$DIST" && run git add -A && run git commit -q -m 'mistyped link row' ); bad3="$(run git -C "$DIST" rev-parse HEAD)"
hook "refs/heads/main $bad3 refs/heads/main $good" >/dev/null 2>&1; hrc=$?
[ "$hrc" -ne 0 ] && ok R25-hook-refuses-mistyped-link-row || no R25-hook-mistyped-link-row "hook=$hrc"
( cd "$DIST" && run git reset -q --hard "$good" )
push "$good:refs/heads/pushed-still-valid" >/dev/null 2>&1 && ok R25-valid-release-still-pushes || no R25-valid-release-still-pushes

# codex — 2026-09-09T21:40:34-05:00 — protocol_version: 1
# R27: a clean checkout can still contain ignored files or tracked output symlinks.
# Refuse before touching either; external targets are disposable fixture files only.
printf 'destination guard payload\n' >> "$SRC/tests/plain.test.sh"
for guard_case in ignored install.sh PROVENANCE.txt RELEASE-MANIFEST.tsv git-hooks/pre-push dist git-hooks; do
  GD="$WORK/guard-${guard_case//\//-}"
  run git clone -q --no-hardlinks "$DIST" "$GD" 2>/dev/null
  if [ "$guard_case" = ignored ]; then
    printf 'OPERATOR UNSAVED BUFFER\n' > "$GD/dist/editor.swp"
  else
    external="$WORK/external-${guard_case//\//-}"
    if [ -d "$GD/$guard_case" ]; then
      mv "$GD/$guard_case" "$external"
      run "$ROOT/bin/mercury-package" inventory "$external" > "$WORK/guard-tree-before.tsv"
    else
      [ -f "$GD/$guard_case" ] && cp "$GD/$guard_case" "$external" || printf 'legacy\n' > "$external"
      chmod 644 "$external"; rm -f "$GD/$guard_case"
    fi
    ln -s "$external" "$GD/$guard_case"
    run git -C "$GD" add -A
    run git -C "$GD" commit -qm 'codex: destination symlink fixture'
    if [ -f "$external" ]; then external_hash="$(sha "$external")"; fi
  fi
  gh="$(run git -C "$GD" rev-parse HEAD)"; gi="$(run git -C "$GD" write-tree)"
  out="$(run "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --dist "$GD" --confirm --allow-stale 2>&1)"; rc=$?
  kept=1
  if [ "$guard_case" = ignored ]; then
    [ "$(cat "$GD/dist/editor.swp" 2>/dev/null)" = 'OPERATOR UNSAVED BUFFER' ] || kept=0
  else
    [ -L "$GD/$guard_case" ] && [ "$(readlink "$GD/$guard_case")" = "$external" ] || kept=0
    if [ -f "$external" ]; then
      [ "$(sha "$external")" = "$external_hash" ] && [ ! -x "$external" ] || kept=0
    else
      run "$ROOT/bin/mercury-package" inventory "$external" > "$WORK/guard-tree-after.tsv"
      cmp -s "$WORK/guard-tree-before.tsv" "$WORK/guard-tree-after.tsv" || kept=0
    fi
  fi
  if [ "$rc" -ne 0 ] && [ "$kept" -eq 1 ] && echo "$out" | grep -q 'RELEASE_DESTINATION' \
     && [ "$(run git -C "$GD" rev-parse HEAD)" = "$gh" ] && [ "$(run git -C "$GD" write-tree)" = "$gi" ] \
     && [ ! -e "$GD/.git/mercury-release.journal" ]; then
    ok "R27-destination-$guard_case-refused-preserved"
  else no "R27-destination-$guard_case-refused-preserved" "rc=$rc kept=$kept $(echo "$out" | tail -3)"; fi
done
# R28: lock acquisition re-execs this process. No scratch allocation may be abandoned by exec.
GD="$WORK/guard-scratch"; run git clone -q --no-hardlinks "$DIST" "$GD" 2>/dev/null
scratch_before="$(find "$WORK" -maxdepth 1 -type d -name 'mercury-release.*' | LC_ALL=C sort)"
out="$(run "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --dist "$GD" --confirm --allow-stale 2>&1)"; rc=$?
gh="$(run git -C "$GD" rev-parse HEAD)"
out2="$(run "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$SRC" --dist "$GD" --confirm --allow-stale 2>&1)"; rc2=$?
scratch_after="$(find "$WORK" -maxdepth 1 -type d -name 'mercury-release.*' | LC_ALL=C sort)"
[ "$rc" -eq 0 ] && [ "$rc2" -eq 0 ] && echo "$out2" | grep -q '^RELEASE result=no-op' \
  && [ "$(run git -C "$GD" rev-parse HEAD)" = "$gh" ] && [ "$scratch_after" = "$scratch_before" ] \
  && ok R28-confirm-and-no-op-leave-no-scratch || no R28-confirm-and-no-op-leave-no-scratch "rc=$rc rc2=$rc2"

# R13: ONE real release from THIS source tree (real package build) into a fresh legacy-shaped dist repo
ORIGIN2="$WORK/origin2.git"; DIST2="$WORK/dist2"; run git init -q --bare "$ORIGIN2"; run git clone -q "$ORIGIN2" "$DIST2" 2>/dev/null
mkdir -p "$DIST2/git-hooks" "$DIST2/dist"; printf 'x\n' > "$DIST2/dist/old"; printf 'MIT\n' > "$DIST2/LICENSE"; printf 'legacy\n' > "$DIST2/git-hooks/pre-push"; printf 'legacy\n' > "$DIST2/install.sh"
( cd "$DIST2" && run git add -A && run git commit -q -m legacy && run git branch -q -M main ); ln -s ../../git-hooks/pre-push "$DIST2/.git/hooks/pre-push"
out="$(run MERCURY_DIST_DIR="$DIST2" MERCURY_CURRENT_LINK="$WORK/no-install/current" "$TEST_SHELL" "$ROOT/bin/mercury-release" --source "$ROOT" --confirm --allow-stale 2>&1)"; rc=$?
if [ "$rc" -eq 0 ] && [ -x "$DIST2/dist/bin/mercury" ] && [ -f "$DIST2/dist/tests/mercury-release.test.sh" ] && [ ! -e "$DIST2/dist/HANDOFF.md" ] && [ ! -e "$DIST2/dist/notes" ] && [ ! -e "$DIST2/dist/packaging/frozen-repo" ] \
   && run "$ROOT/bin/mercury-package" inventory "$DIST2/dist" 2>/dev/null | cmp -s - "$DIST2/RELEASE-MANIFEST.tsv" && [ ! -e "$DIST2/dist/old" ] \
   && echo "$out" | grep -q 'GENERIC_SMOKE PASS' && echo "$out" | grep -q '^RELEASE PASS'; then
  ok R13-real-release-from-source-tree; else no R13-real-release "rc=$rc $(echo "$out" | tail -6)"; fi

printf '\n== %d passed, %d failed ==\n' "$pass" "$fail"
[ "$fail" -eq 0 ]
