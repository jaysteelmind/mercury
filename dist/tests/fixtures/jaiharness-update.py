"""mercury jaiharness check|update|prune against a fake release channel and install tree.

The channel is a local installer script with the same pinned-variable shape as
the published jaiharness installer; the fake installer adds a version directory
and moves the current link the way the real one does. No network is used.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

ROOT = Path(sys.argv.pop(1)).resolve()
HASH = 'a' * 64

INSTALLER = '''#!/usr/bin/env bash
main() {{
  set -euo pipefail
  local archive_url='https://example.invalid/jaiharness-{version}.tgz'
  local archive_hash='{hash}'
  local release_version='{version}'
  printf '%s\\n' "$*" >> "$FAKE_LOG"
  prefix="${{JAI_INSTALL_DIR:-$HOME/.local/share/jaiharness}}"
  dir="$prefix/versions/$release_version.NEW"
  mkdir -p "$dir/bin"
  printf '#!/bin/sh\\n[ "$1" = --version ] && echo {version}\\n' > "$dir/bin/jaiharness"
  chmod +x "$dir/bin/jaiharness"
  ln -sfn "$dir" "$prefix/current"
}}
main "$@"
'''


class JaiharnessUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mercury-jaiharness-update-')
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.prefix = self.home / '.local/share/jaiharness'
        (self.home / '.local/bin').mkdir(parents=True)
        self.log = self.home / 'installer.log'
        self.channel = self.home / 'install.sh'
        self.env = dict(HOME=str(self.home), PATH=f'{self.home}/.local/bin:/usr/bin:/bin', LANG='C.UTF-8',
                        FAKE_LOG=str(self.log), MERCURY_JAIHARNESS_CHANNEL=f'file://{self.channel}')
        # Process table stub: the command only reads `ps -o args=` for this account.
        (self.home / 'procs').write_text('')
        ps = self.home / '.local/bin/ps'
        ps.write_text(f'#!/bin/sh\ncat {self.home}/procs\n')
        ps.chmod(0o755)
        for i, v in enumerate(['0.1.0-rc.9', '0.1.0-rc.10', '0.1.0-rc.11']):
            self.version(v, age=10 - i)
        self.activate('0.1.0-rc.11')
        cmd = self.home / '.local/bin/jaiharness'
        cmd.symlink_to(self.prefix / 'current/bin/jaiharness')

    def version(self, v, age=0):
        d = self.prefix / f'versions/{v}.X'
        (d / 'bin').mkdir(parents=True, exist_ok=True)
        (d / 'bin/jaiharness').write_text(f'#!/bin/sh\n[ "$1" = --version ] && echo {v}\n')
        os.chmod(d / 'bin/jaiharness', 0o755)
        t = time.time() - age * 3600
        os.utime(d, (t, t))
        return d

    def activate(self, v):
        link = self.prefix / 'current'
        if link.is_symlink():
            link.unlink()
        link.symlink_to(self.prefix / f'versions/{v}.X')

    def publish(self, version, hash_=HASH):
        self.channel.write_text(INSTALLER.format(version=version, hash=hash_))

    def run_cmd(self, *args):
        return subprocess.run(['bash', str(ROOT / 'bin/mercury-jaiharness'), *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def versions(self):
        return sorted(p.name for p in (self.prefix / 'versions').iterdir())

    def test_check_reports_current_and_available(self):
        self.publish('0.1.0-rc.11')
        p = self.run_cmd('check')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn('result=up-to-date', p.stdout)
        self.publish('0.1.0-rc.12')
        p = self.run_cmd('check')
        self.assertEqual(p.returncode, 10, p.stdout + p.stderr)
        self.assertIn('installed=0.1.0-rc.11 release=0.1.0-rc.12 result=available', p.stdout)
        self.assertFalse(self.log.exists(), 'check never installs')

    def test_check_fails_closed(self):
        p = self.run_cmd('check')
        self.assertEqual(p.returncode, 11, p.stdout + p.stderr)
        self.publish('0.1.0-rc.12', hash_='nothex')
        self.assertEqual(self.run_cmd('check').returncode, 3)
        self.publish('1.0; rm -rf ~')
        self.assertEqual(self.run_cmd('check').returncode, 3)
        self.publish('0.1.0-rc.12')
        (self.home / '.local/bin/jaiharness').unlink()
        self.assertEqual(self.run_cmd('check').returncode, 12)

    def test_update_installs_verifies_and_prunes(self):
        self.publish('0.1.0-rc.12')
        p = self.run_cmd('update')
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn('--skip-setup --no-modify-path', self.log.read_text())
        self.assertIn('result=updated', p.stdout)
        # current + the newest previous version remain
        self.assertEqual(self.versions(), ['0.1.0-rc.11.X', '0.1.0-rc.12.NEW'])
        p = self.run_cmd('update')
        self.assertEqual(p.returncode, 0)
        self.assertIn('result=up-to-date', p.stdout)
        self.assertEqual(len(self.log.read_text().splitlines()), 1, 'up-to-date never reinstalls')

    def test_update_defers_while_cli_runs(self):
        self.publish('0.1.0-rc.12')
        (self.home / 'procs').write_text(f'{self.prefix}/versions/0.1.0-rc.11.X/node/bin/node x/bin/jaiharness.js tui --cwd /p\n')
        p = self.run_cmd('update')
        self.assertEqual(p.returncode, 13, p.stdout + p.stderr)
        self.assertIn('result=deferred', p.stdout)
        self.assertFalse(self.log.exists())

    def test_update_failure_is_reported(self):
        self.publish('0.1.0-rc.12')
        self.channel.write_text(self.channel.read_text().replace("printf '%s\\n' \"$*\"", 'exit 7; printf'))
        p = self.run_cmd('update')
        self.assertNotEqual(p.returncode, 0)
        self.assertIn('result=failed', p.stdout)
        self.assertEqual(os.readlink(self.prefix / 'current'), str(self.prefix / 'versions/0.1.0-rc.11.X'))

    def test_prune_keeps_current_previous_and_running(self):
        self.version('0.1.0-rc.8', age=20)
        (self.home / 'procs').write_text(f'{self.prefix}/versions/0.1.0-rc.8.X/node/bin/node x/bin.js web --port 0\n')
        p = self.run_cmd('prune', '--dry-run')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(len(self.versions()), 4)
        self.assertIn('0.1.0-rc.9.X', p.stdout)
        p = self.run_cmd('prune')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(self.versions(), ['0.1.0-rc.10.X', '0.1.0-rc.11.X', '0.1.0-rc.8.X'])

    def test_prune_never_follows_links(self):
        outside = self.home / 'outside'
        outside.mkdir()
        (self.prefix / 'versions/evil').symlink_to(outside)
        os.utime(self.prefix / 'versions/evil', follow_symlinks=False, times=(0, 0))
        p = self.run_cmd('prune', '--keep', '1')
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(outside.is_dir())
        self.assertIn('0.1.0-rc.11.X', self.versions())

    def doctor(self):
        p = subprocess.run(['bash', str(ROOT / 'bin/mercury-doctor'), '--profile', 'generic'], env=self.env,
                           capture_output=True, text=True, timeout=120)
        return [l for l in p.stdout.splitlines() if len(l.split()) > 1 and 'jaiharness' in l.split()[1]]

    def test_doctor_reports_cli_and_model(self):
        server = self.home / 'server/v1'
        server.mkdir(parents=True)
        (server / 'models').write_text('{"object":"list","data":[{"id":"local-model"}]}')
        jai = self.home / '.jai'
        jai.mkdir()
        (jai / 'settings.yaml').write_text(f"""llm-pi-ai:
  providers:
    local:
      api: openai-completions
      baseURL: file://{server}
      models:
        - id: local-model
      auth: none
agent-default-model:
  provider: local
  model: local-model
""")
        lines = self.doctor()
        self.assertIn('PASS deps.jaiharness', '\n'.join(lines))
        self.assertTrue(any(l.startswith('PASS jaiharness.model') and 'model=local-model listed' in l for l in lines), lines)
        (jai / 'settings.yaml').write_text((jai / 'settings.yaml').read_text().replace('model: local-model', 'model: other'))
        self.assertTrue(any(l.startswith('WARN jaiharness.model') and 'does not list model=other' in l for l in self.doctor()))
        (server / 'models').unlink()
        self.assertTrue(any(l.startswith('WARN jaiharness.model') and 'unreachable' in l for l in self.doctor()))
        (self.home / '.local/bin/jaiharness').unlink()
        self.assertTrue(any(l.startswith('WARN deps.jaiharness') for l in self.doctor()))


if __name__ == '__main__':
    unittest.main(verbosity=2)
