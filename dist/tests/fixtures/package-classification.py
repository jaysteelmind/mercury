#!/usr/bin/env python3
"""Package checks must scale with retained history and preserve classification."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(sys.argv.pop(1)).resolve()
SHELL = os.environ.get('MERCURY_TEST_OLDBASH', 'bash')


class PackageClassification(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mercury-package-class-')
        self.addCleanup(self.tmp.cleanup)
        self.work = Path(self.tmp.name)
        self.home = self.work / 'home'
        self.source = self.work / 'source'
        self.installed = self.work / 'installed'
        for path in [self.home, self.source, self.installed]:
            path.mkdir()
        self.env = dict(HOME=str(self.home), TMPDIR=str(self.work), PATH='/usr/bin:/bin',
                        LC_ALL='C', USER='mercury-package-test', MERCURY_AUDIT='0',
                        MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1',
                        MERCURY_HOME=str(self.home / '.mercury'),
                        MERCURY_COLLAB=str(self.home / '.mercury'),
                        MERCURY_REPO=str(self.work))
        (self.source / 'packaging').mkdir()
        self.manifest = self.source / 'packaging/manifest.tsv'
        shutil.copy2(SOURCE / 'packaging/manifest.tsv', self.manifest)

    # Allow for 100k-file enumeration on macOS and contended test hosts. This
    # remains below the updater's 180-second deadline and catches per-file forks.
    def package(self, verb, *args, deadline=30):
        return subprocess.run(['perl', str(SOURCE / 'bin/mercury-update-session'),
                               'step', str(deadline), 'compare', SHELL,
                               str(SOURCE / 'bin/mercury-package'), verb,
                               '--source', str(self.source), *map(str, args)],
                              env=self.env, cwd=self.work, capture_output=True, text=True,
                              timeout=deadline + 10)

    def write(self, path, text='retained\n'):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def history(self):
        history = self.source / 'projects/example/artifacts/history'
        history.mkdir(parents=True)
        for number in range(100000):
            (history / ('record-%05d' % number)).touch()
        return history

    def test_large_history_status_finishes_within_comparison_budget(self):
        for name in ['bin/helper', 'packaging/manifest.tsv']:
            if name == 'bin/helper':
                self.write(self.source / name, 'product\n')
            self.write(self.installed / name, (self.source / name).read_text())
        history = self.history()
        before = (history / 'record-00000').stat()
        result = self.package('status', '--installed', self.installed)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('STATUS result=up-to-date ship_files=2', result.stdout)
        self.assertEqual(before.st_ino, (history / 'record-00000').stat().st_ino)
        self.assertEqual(len(list(history.iterdir())), 100000)
        # An unknown file stays a blocker even when the home contains much history.
        self.write(self.source / 'unknown-private')
        result = self.package('status', '--installed', self.installed)
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn('UNCLASSIFIED\tunknown-private', result.stdout)

    def test_large_history_preparation_finishes_without_exporting_history(self):
        self.write(self.source / 'bin/helper', 'product\n')
        history = self.history()
        output = self.work / 'prepared'
        result = self.package('prepare', '--output', output)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('PREPARE PASS', result.stdout)
        self.assertEqual(result.stdout.count('EXCLUDE\tlocal-state\tprojects/'), 100000)
        self.assertEqual((output / 'bin/helper').read_text(), 'product\n')
        self.assertFalse((output / 'projects').exists())
        self.assertEqual(len(list(history.iterdir())), 100000)

    def test_prepare_pipeline_preserves_copy_and_report_failures(self):
        self.write(self.source / 'bin/helper', 'product\n')
        for program in ['cp', 'tee']:
            shim = self.home / '.local/bin' / program
            self.write(shim, '#!/bin/sh\nexit 74\n')
            shim.chmod(0o755)
            output = self.work / ('failed-' + program)
            result = self.package('prepare', '--output', output)
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse(output.exists())
            shim.unlink()

    def test_cached_components_keep_prefix_order_and_global_globs(self):
        self.manifest.write_text('ship\texact\tpackaging/manifest.tsv\tmanifest\n'
                                 'local-profile\tprefix\tpackaging/frozen-repo/\tprivate tools\n'
                                 'ship\tprefix\tpackaging/\tpackage files\n'
                                 'ship\texact\tprojects/exposed\tfirst exception\n'
                                 'local-state\tglob\t*/__pycache__/*\tbytecode\n'
                                 'local-state\tprefix\tpro\tpartial component\n'
                                 'ship\tprefix\tbin/\ttools\n')
        for name in ['packaging/frozen-repo/tool', 'packaging/visible', 'projects/exposed',
                     'projects/hidden', 'prototype/file', 'bin/__pycache__/cache', 'bin/tool']:
            self.write(self.source / name)
        result = self.package('classify')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for expected in ['local-profile\tpackaging/frozen-repo/tool\tprivate tools',
                         'ship\tpackaging/visible\tpackage files',
                         'ship\tprojects/exposed\tfirst exception',
                         'local-state\tprototype/file\tpartial component',
                         'local-state\tbin/__pycache__/cache\tbytecode']:
            self.assertIn(expected, result.stdout)

    def test_lifecycle_source_profile_rules_precede_generic_exports(self):
        self.manifest.write_bytes((SOURCE / 'packaging/manifest.tsv').read_bytes())
        paths = ['packaging/authority-identity.py', 'packaging/authority-lifecycle.py',
                 'packaging/authority-lifecycle-store.py', 'packaging/native/pair/wire.py',
                 'packaging/native/lifecycle/adapter.py', 'packaging/native/lifecycle/README.md',
                 'tests/mercury-native-lifecycle.test.sh', 'tests/mercury-authority-lifecycle.test.sh',
                 'tests/mercury-authority-identity.test.sh', 'tests/fixtures/authority-identity.py',
                 'tests/fixtures/authority-lifecycle.py', 'tests/fixtures/native-lifecycle.py',
                 'tests/fixtures/authority-lifecycle-trace.py', 'tests/fixtures/authority-lifecycle-native.py']
        for name in paths:
            self.write(self.source / name)
        result = self.package('classify')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        classes = {row.split('\t')[1]: row.split('\t')[0]
                   for row in result.stdout.splitlines() if '\t' in row}
        self.assertEqual({name: classes.get(name) for name in paths},
                         {name: 'local-profile' for name in paths})

    def test_first_matching_rule_and_literal_paths(self):
        self.manifest.write_text('ship\texact\tpackaging/manifest.tsv\tmanifest\n'
                                 'local-state\texact\tbin/private\texact override\n'
                                 'local-profile\tglob\tbin/[ab]?*\tglob override\n'
                                 'ship\tprefix\tbin/\tremaining product\n'
                                 'local-state\tprefix\tprojects/\tprivate history\n')
        for name in ['bin/private', 'bin/apple', 'bin/b?', 'bin/q[ab]',
                     'bin/$(echo injected)', "bin/quote'file", 'projects/line\nbreak']:
            self.write(self.source / name)
        result = self.package('classify')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for expected in ['local-state\tbin/private\texact override',
                         'local-profile\tbin/apple\tglob override',
                         'ship\tbin/q[ab]\tremaining product',
                         'ship\tbin/$(echo injected)\tremaining product',
                         'local-state\tprojects/line?break\tprivate history']:
            self.assertIn(expected, result.stdout)
        self.assertFalse((self.work / 'injected').exists())

    def test_unknown_and_control_byte_product_paths_refuse(self):
        self.write(self.source / 'bin/line\nbreak')
        self.write(self.source / 'unknown')
        result = self.package('classify')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('UNCLASSIFIED\tbin/line?break', result.stdout)
        self.assertIn('UNCLASSIFIED\tunknown', result.stdout)

    def test_invalid_manifest_rule_refuses_even_after_a_matching_rule(self):
        self.manifest.write_text('ship\tprefix\tpackaging/\tproduct\n'
                                 'invalid\texact\tunused\tbad policy\n')
        result = self.package('classify')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('invalid manifest class', result.stdout + result.stderr)

    def test_git_ignored_files_preserve_source_selection(self):
        subprocess.run(['git', 'init', '-q', str(self.source)], env=self.env, check=True)
        self.write(self.source / '.gitignore', 'bin/ignored\nunknown\n')
        self.write(self.source / 'bin/ignored')
        self.write(self.source / 'unknown')
        self.write(self.source / 'bin/visible')
        result = self.package('classify')
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn('ship\tbin/visible', result.stdout)
        self.assertNotIn('\tbin/ignored\t', result.stdout)
        self.assertNotIn('\tunknown\t', result.stdout)


if __name__ == '__main__':
    unittest.main()
