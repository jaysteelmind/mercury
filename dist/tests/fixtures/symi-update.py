"""mercury symi check|update|prune|model against a fake local checkout, fake build tools and install tree.

The checkout is a real git repository with symi's package.json version field. The build tools are
stand-ins with the real interfaces mercury-symi relies on: `pnpm install`, `node
scripts/jai-distribution/product.mjs build` (prints the product build's two JSON result lines and
writes a receipt and an archive), and node running the product's artifact installer, which unpacks
into the destination and refuses an archive whose checksum differs from the receipt. The installed
wrapper runs `<dir>/node/bin/node <dir>/product/symi.mjs`, which the fake node answers with the
installed version. No network is used and nothing real is built.
"""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(sys.argv.pop(1)).resolve()

FAKE_NODE = r'''#!/usr/bin/env bash
# Stand-in for Node 22.23.2 with the three entry points mercury-symi uses.
printf 'node %s\n' "$*" >> "$FAKE_LOG"
case "${1:-}" in
  --version) echo v22.23.2; exit 0 ;;
  scripts/jai-distribution/product.mjs)
    [ -z "${FAKE_BUILD_FAIL:-}" ] || { echo 'build-lib failed' >&2; exit 1; }
    version="$(sed -n 's/.*"version": *"\([^"]*\)".*/\1/p' package.json | head -n 1)"
    out="$(mktemp -d "$FAKE_TMP/symi-product-output-XXXXXX")"
    printf 'product %s\n' "$version" > "$out/archive.tar.gz"
    sum="$(sha256sum "$out/archive.tar.gz" | cut -d' ' -f1)"
    [ -z "${FAKE_BAD_SUM:-}" ] || sum="$(printf '%064d' 0)"
    printf '{"archive":"%s","archiveSha256":"%s","version":"%s"}\n' "$out/archive.tar.gz" "$sum" "$version" > "$out/receipt.json"
    echo 'Jai distribution: native'
    printf '{"archive":"%s","receipt":"%s"}\n' "$out/archive.tar.gz" "$out/receipt.json"
    printf '{"product":"%s/dist/jai","entry":"%s/symi.mjs","output":"%s"}\n' "$PWD" "$PWD" "$out"
    exit 0 ;;
  --input-type=module)
    # node --input-type=module -e CODE ARTIFACT_URL ARCHIVE RECEIPT DEST
    archive="$5" receipt="$6" dest="$7"
    want="$(sed -n 's/.*"archiveSha256":"\([^"]*\)".*/\1/p' "$receipt")"
    [ "$(sha256sum "$archive" | cut -d' ' -f1)" = "$want" ] || { echo 'Carrier archive checksum mismatch' >&2; exit 1; }
    mkdir "$dest" || exit 1
    sed -n 's/.*"version":"\([^"]*\)".*/\1/p' "$receipt" > "$dest/VERSION"
    : > "$dest/symi.mjs"
    exit 0 ;;
  */product/symi.mjs)
    [ "${2:-}" = --version ] && cat "$(dirname "$1")/VERSION"; exit 0 ;;
esac
exit 3
'''

FAKE_PNPM = r'''#!/usr/bin/env bash
printf 'pnpm %s %s\n' "$(basename "$(dirname "$(dirname "$0")")")" "$*" >> "$FAKE_LOG"
exit 0
'''


class SymiUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mercury-symi-update-')
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.prefix = self.home / '.local/share/symi'
        self.bin = self.home / '.local/bin'
        self.bin.mkdir(parents=True)
        self.log = self.home / 'build.log'
        self.src = self.home / 'projects/symi'
        tools = self.home / '.local/opt'
        node = tools / 'node-v22.23.2-linux-x64/bin/node'
        for path, body in ((node, FAKE_NODE), (tools / 'pnpm-10.23.0/bin/pnpm', FAKE_PNPM),
                           (tools / 'pnpm-11.7.0/bin/pnpm', FAKE_PNPM)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body)
            path.chmod(0o755)
        (self.home / 'tmp').mkdir()
        self.env = dict(HOME=str(self.home), PATH=f'{self.bin}:/usr/bin:/bin', LANG='C.UTF-8',
                        FAKE_LOG=str(self.log), FAKE_TMP=str(self.home / 'tmp'),
                        GIT_CONFIG_GLOBAL='/dev/null', GIT_CONFIG_NOSYSTEM='1')
        # Process table stub: the command only reads `ps -o args=` for this account.
        (self.home / 'procs').write_text('')
        ps = self.bin / 'ps'
        ps.write_text(f'#!/bin/sh\ncat {self.home}/procs\n')
        ps.chmod(0o755)
        self.git('init', '-q', str(self.src))
        self.commit('2026.12.86')
        self.old_commit = self.head()
        for i, name in enumerate(['2026.12.84-aaaaaaaaa', '2026.12.85-bbbbbbbbb']):
            self.version(name, None, age=10 - i)
        self.version('2026.12.86-' + self.old_commit[:9], self.old_commit, age=5)
        self.activate('2026.12.86-' + self.old_commit[:9])
        (self.bin / 'symi').symlink_to(self.prefix / 'current/symi')

    def git(self, *args):
        subprocess.run(['git', *args], env=self.env, check=True, capture_output=True, text=True)

    def commit(self, version):
        (self.src / 'package.json').write_text(json.dumps({'name': '@symerian/symi', 'version': version}, indent=2) + '\n')
        self.git('-C', str(self.src), 'add', 'package.json')
        self.git('-C', str(self.src), '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 'commit', '-q', '-m', f'version {version}')

    def head(self):
        return subprocess.run(['git', '-C', str(self.src), 'rev-parse', 'HEAD'], env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def version(self, name, commit, age=0):
        d = self.prefix / f'versions/{name}'
        d.mkdir(parents=True, exist_ok=True)
        (d / 'symi').write_text(f'#!/bin/sh\n[ "$1" = --version ] && echo {name.split("-")[0]}\n')
        (d / 'symi').chmod(0o755)
        if commit:
            (d / 'source.json').write_text(json.dumps({'version': name.split('-')[0], 'commit': commit}) + '\n')
        t = time.time() - age * 3600
        os.utime(d, (t, t))
        return d

    def activate(self, name):
        link = self.prefix / 'current'
        if link.is_symlink():
            link.unlink()
        link.symlink_to(self.prefix / f'versions/{name}')

    def run_cmd(self, *args, **env):
        return subprocess.run(['bash', str(ROOT / 'bin/mercury-symi'), *args], env={**self.env, **env},
                              capture_output=True, text=True, timeout=60)

    def versions(self):
        return sorted(p.name for p in (self.prefix / 'versions').iterdir())

    def built(self):
        return self.log.exists() and 'product.mjs build' in self.log.read_text()

    def test_check_compares_head_with_installed_commit(self):
        p = self.run_cmd('check')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn('result=up-to-date', p.stdout)
        self.commit('2026.12.87')
        p = self.run_cmd('check')
        self.assertEqual(p.returncode, 10, p.stdout + p.stderr)
        self.assertIn(f'installed=2026.12.86 installed_commit={self.old_commit} source_commit={self.head()} '
                      'source_version=2026.12.87 dirty=0 result=available', p.stdout)
        self.assertFalse(self.log.exists(), 'check never builds')

    def test_check_fails_closed(self):
        self.assertEqual(self.run_cmd('check', MERCURY_SYMI_SOURCE=str(self.home / 'absent')).returncode, 11)
        self.commit('1.0; rm -rf ~')
        self.assertEqual(self.run_cmd('check').returncode, 11, 'a non-numeric version is never trusted')
        self.commit('2026.12.87')
        (self.bin / 'symi').unlink()
        self.assertEqual(self.run_cmd('check').returncode, 12)

    def test_check_reports_a_dirty_checkout(self):
        (self.src / 'package.json').write_text((self.src / 'package.json').read_text() + ' ')
        p = self.run_cmd('check')
        self.assertIn('dirty=1', p.stdout)

    def test_update_builds_installs_verifies_and_prunes(self):
        self.commit('2026.12.87')
        new = '2026.12.87-' + self.head()[:9]
        p = self.run_cmd('update')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn(f'installed=2026.12.87 commit={self.head()} previous=2026.12.86 result=updated', p.stdout)
        log = self.log.read_text()
        self.assertIn('pnpm pnpm-10.23.0 install --frozen-lockfile', log, 'the checkout tools use its own pnpm')
        self.assertIn('node scripts/jai-distribution/product.mjs build', log)
        self.assertLess(log.index('pnpm pnpm-10.23.0 install'), log.index('product.mjs build'))
        self.assertEqual(os.readlink(self.prefix / 'current'), str(self.prefix / 'versions' / new))
        rec = json.loads((self.prefix / 'versions' / new / 'source.json').read_text())
        self.assertEqual((rec['version'], rec['commit'], rec['dirty']), ('2026.12.87', self.head(), False))
        self.assertTrue((self.prefix / 'versions' / new / 'node/bin/node').is_file(), 'the build node ships with it')
        self.assertTrue((self.prefix / 'versions' / new / 'receipt.json').is_file())
        self.assertEqual(subprocess.run([str(self.bin / 'symi'), '--version'], env=self.env, capture_output=True,
                                        text=True).stdout.strip(), '2026.12.87')
        self.assertEqual(self.versions(), ['2026.12.86-' + self.old_commit[:9], new], 'current + newest previous')
        self.assertEqual(list((self.home / 'tmp').iterdir()), [], 'the build output is removed')
        p = self.run_cmd('update')
        self.assertEqual(p.returncode, 0)
        self.assertIn('result=up-to-date', p.stdout)
        self.assertEqual(self.log.read_text().count('product.mjs build'), 1, 'up-to-date never rebuilds')

    def test_update_defers_while_cli_runs(self):
        self.commit('2026.12.87')
        cur = self.prefix / f'versions/2026.12.86-{self.old_commit[:9]}'
        (self.home / 'procs').write_text(f'{cur}/node/bin/node {cur}/product/symi.mjs cli --cwd /p\n')
        p = self.run_cmd('update')
        self.assertEqual(p.returncode, 13, p.stdout + p.stderr)
        self.assertIn('result=deferred', p.stdout)
        self.assertFalse(self.built())
        p = self.run_cmd('update', '--force')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn('result=updated', p.stdout)
        self.assertIn(cur.name, self.versions(), 'a version a process still runs is never pruned')

    def test_a_host_alone_does_not_defer(self):
        self.commit('2026.12.87')
        cur = self.prefix / f'versions/2026.12.86-{self.old_commit[:9]}'
        (self.home / 'procs').write_text(f'{cur}/node/bin/node {cur}/product/symi.mjs web --host 127.0.0.1 --port 0\n')
        self.assertEqual(self.run_cmd('update').returncode, 0)

    def test_failed_build_or_verification_leaves_current(self):
        before = os.readlink(self.prefix / 'current')
        self.commit('2026.12.87')
        for env in ({'FAKE_BUILD_FAIL': '1'}, {'FAKE_BAD_SUM': '1'}):
            with self.subTest(env):
                p = self.run_cmd('update', **env)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn('result=failed', p.stdout)
                self.assertEqual(os.readlink(self.prefix / 'current'), before)
                self.assertNotIn('2026.12.87-' + self.head()[:9], self.versions(), 'a partial install is removed')

    def test_missing_build_tools_fail_before_building(self):
        self.commit('2026.12.87')
        p = self.run_cmd('update', MERCURY_SYMI_NODE_DIR=str(self.home / 'no-node'))
        self.assertEqual(p.returncode, 1)
        self.assertIn('build tools missing', p.stderr)
        self.assertFalse(self.built())

    def test_prune_keeps_current_previous_and_running(self):
        self.version('2026.12.80-ccccccccc', None, age=20)
        (self.home / 'procs').write_text(f'{self.prefix}/versions/2026.12.80-ccccccccc/node/bin/node x/symi.mjs web --port 0\n')
        p = self.run_cmd('prune', '--dry-run')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(self.versions()), 4)
        self.assertIn('would-remove=' + str(self.prefix / 'versions/2026.12.84-aaaaaaaaa'), p.stdout)
        p = self.run_cmd('prune')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.versions(), ['2026.12.80-ccccccccc', '2026.12.85-bbbbbbbbb', '2026.12.86-' + self.old_commit[:9]])

    def test_prune_never_follows_links(self):
        outside = self.home / 'outside'
        outside.mkdir()
        (self.prefix / 'versions/evil').symlink_to(outside)
        os.utime(self.prefix / 'versions/evil', follow_symlinks=False, times=(0, 0))
        p = self.run_cmd('prune', '--keep', '1')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(outside.is_dir())
        self.assertIn('2026.12.86-' + self.old_commit[:9], self.versions())

    def test_model_uses_a_private_scratch_home(self):
        base = self.home / '.symi-jai'
        base.mkdir()
        (base / 'settings.yaml').write_text('agent-default-model: {}\n')
        seen = self.home / 'seen'
        (self.bin / 'symi').unlink()
        (self.bin / 'symi').write_text('#!/bin/sh\n'
                                       f'printf "%s|%s|%s|%s\\n" "$SYMI_HOME" "$JAI_HOME" "$(readlink "$SYMI_HOME/settings.yaml")" "$*" > {seen}\n'
                                       'echo "(node:1) ExperimentalWarning: SQLite"\necho pong\n')
        (self.bin / 'symi').chmod(0o755)
        p = self.run_cmd('model')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn('MODEL result=ok', p.stdout)
        home, jai, link, args = seen.read_text().strip().split('|')
        self.assertEqual(home, jai)
        self.assertNotEqual(home, str(base), 'the default home and its Host are never used')
        self.assertEqual(link, str(base / 'settings.yaml'))
        self.assertIn('--profile headless --adopt-home', args)
        self.assertFalse(Path(home).exists(), 'the scratch home is removed')

    def doctor(self):
        p = subprocess.run(['bash', str(ROOT / 'bin/mercury-doctor'), '--profile', 'generic'], env=self.env,
                           capture_output=True, text=True, timeout=120)
        return [l for l in p.stdout.splitlines() if len(l.split()) > 1 and 'symi' in l.split()[1]]

    def test_doctor_reports_cli_and_model(self):
        server = self.home / 'server/v1'
        server.mkdir(parents=True)
        (server / 'models').write_text('{"object":"list","data":[{"id":"local-model"}]}')
        home = self.home / '.symi-jai'
        home.mkdir()
        settings = f"""llm-pi-ai:
  providers:
    local:
      api: openai-completions
      baseURL: file://{server}
      models:
        - id: local-model
          contextWindow: 1000000
          maxTokens: 65536
      auth: none
agent-default-model:
  provider: local
  model: local-model
"""
        (home / 'settings.yaml').write_text(settings)
        lines = self.doctor()
        self.assertIn('PASS deps.symi', '\n'.join(lines))
        self.assertTrue(any(l.startswith('PASS symi.model') and 'model=local-model listed' in l for l in lines), lines)
        # symi refuses a hand-declared model with no output capacity: every send fails with NO_ADAPTER.
        (home / 'settings.yaml').write_text(settings.replace('          maxTokens: 65536\n', ''))
        self.assertTrue(any(l.startswith('WARN symi.model') and 'declares no maxTokens' in l for l in self.doctor()))
        (home / 'settings.yaml').write_text(settings.replace('          maxTokens: 65536\n', '').replace(
            '      auth: none\n', '      auth: none\n      defaultMaxTokens: 8192\n'))
        self.assertTrue(any(l.startswith('PASS symi.model') for l in self.doctor()), 'a route default sizes the model')
        (home / 'settings.yaml').write_text(settings.replace('model: local-model', 'model: other').replace(
            '- id: local-model', '- id: other'))
        self.assertTrue(any(l.startswith('WARN symi.model') and 'does not list model=other' in l for l in self.doctor()))
        (home / 'settings.yaml').write_text(settings)
        (server / 'models').unlink()
        self.assertTrue(any(l.startswith('WARN symi.model') and 'unreachable' in l for l in self.doctor()))
        (self.bin / 'symi').unlink()
        self.assertTrue(any(l.startswith('WARN deps.symi') for l in self.doctor()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
