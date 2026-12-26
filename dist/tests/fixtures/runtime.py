"""Runtime bootstrap integrity and offline reuse with synthetic archives/downloaders."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
SOURCE=Path(sys.argv.pop(1)).resolve()
class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.home=self.root/'home';self.home.mkdir();self.app=self.root/'cloud';self.app.mkdir()
        self.bin=self.root/'bin';self.bin.mkdir()
        self.script=self.app/'runtime.pl';shutil.copyfile(SOURCE/'packaging/cloud/runtime.pl',self.script)
        for name in ['tar','gzip','uname','getconf']:
            path=shutil.which(name)
            if path:(self.bin/name).symlink_to(path)
        self.archive=self.root/'archive.tar.gz'
        self.make_archive()
        self.downloader=self.bin/'curl'
        self.downloader.write_text('#!/bin/sh\nwhile [ "$#" -gt 0 ]; do if [ "$1" = --output ]; then shift; /bin/cp "$FIXTURE_ARCHIVE" "$1"; exit 0; fi; shift; done\nexit 1\n')
        self.downloader.chmod(0o755)
        self.env=dict(os.environ,HOME=str(self.home),XDG_DATA_HOME=str(self.home/'data'),PATH=str(self.bin),FIXTURE_ARCHIVE=str(self.archive))
    def tearDown(self):self.tmp.cleanup()
    def test_audit_status_uses_python_shim_under_its_probed_name(self):
        mise=self.bin/'mise'
        mise.write_text('#!/bin/sh\ncase "$0" in */python3) exec "$REAL_PYTHON" "$@";; esac\necho "mise: unexpected argument $1" >&2\nexit 2\n')
        mise.chmod(0o755)
        (self.bin/'python3').symlink_to('mise')
        config=self.home/'.config/mercury'
        config.mkdir(parents=True,mode=0o700)
        policy=config/'cloud-policy.json'
        policy.write_text(json.dumps(dict(schema='mercury-cloud-policy-v1',managed=True,
                lab_id='a'*32,endpoint='https://example.test',sources=[dict(kind='audit')])))
        policy.chmod(0o600)
        env=dict(self.env,REAL_PYTHON=sys.executable,XDG_CONFIG_HOME=str(config.parent),
                 PATH=str(self.bin)+':/usr/bin:/bin')
        result=subprocess.run([str(SOURCE/'bin/mercury-audit'),'status'],env=env,text=True,capture_output=True,timeout=15)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn('mercury-cloud-policy-v1',result.stdout)
        self.assertNotIn('mise:',result.stderr)
    def make_archive(self,unsafe=False):
        with tarfile.open(self.archive,'w:gz') as t:
            info=tarfile.TarInfo('../escape' if unsafe else 'python/bin/python3')
            data=b'#!/bin/sh\nexit 0\n';info.size=len(data);info.mode=0o755;t.addfile(info,io.BytesIO(data))
        self.sha=hashlib.sha256(self.archive.read_bytes()).hexdigest()
        platform='darwin-arm64' if sys.platform=='darwin' and os.uname().machine=='arm64' else 'darwin-x86_64' if sys.platform=='darwin' else 'linux-aarch64' if os.uname().machine=='aarch64' else 'linux-x86_64'
        (self.app/'runtime-pins.json').write_text(json.dumps({platform:{'url':'https://example.test/python.tar.gz','sha256':self.sha,'size':self.archive.stat().st_size}}))
    def run_runtime(self,mode='ensure'):
        return subprocess.run(['/usr/bin/perl',str(self.script),mode],env=self.env,text=True,capture_output=True,timeout=15)
    def test_download_verified_and_reused_offline(self):
        first=self.run_runtime();self.assertEqual(first.returncode,0,first.stderr)
        runtime=Path(first.stdout.strip());self.assertTrue(runtime.is_file())
        self.downloader.unlink();second=self.run_runtime('resolve')
        self.assertEqual(second.returncode,0,second.stderr);self.assertEqual(first.stdout,second.stdout)
    def test_empty_xdg_data_home_uses_standard_directory(self):
        self.env['XDG_DATA_HOME']=''
        result=self.run_runtime()
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(Path(result.stdout.strip()).is_relative_to(self.home/'.local/share/mercury/runtime'))
    def test_wrong_hash_never_publishes(self):
        self.archive.write_bytes(b'corrupt')
        result=self.run_runtime();self.assertNotEqual(result.returncode,0)
        self.assertFalse(list(self.home.rglob('python3')))
    def test_resolve_never_downloads_or_creates_directories(self):
        result=self.run_runtime('resolve');self.assertNotEqual(result.returncode,0)
        self.assertEqual(list(self.home.iterdir()),[])
    def test_download_failure_leaves_no_partial_runtime(self):
        self.downloader.write_text('#!/bin/sh\nexit 23\n')
        result=self.run_runtime();self.assertNotEqual(result.returncode,0)
        self.assertFalse(list(self.home.rglob('.fetch-*')))
    def test_traversal_archive_refused_even_with_matching_pin(self):
        self.make_archive(unsafe=True)
        result=self.run_runtime();self.assertNotEqual(result.returncode,0)
        self.assertFalse(list(self.home.rglob('escape')))
    @unittest.skipUnless(sys.platform.startswith('linux'),'Linux C library selection')
    def test_musl_is_refused_without_downloading(self):
        (self.bin/'getconf').unlink()
        (self.bin/'getconf').write_text('#!/bin/sh\nexit 1\n');(self.bin/'getconf').chmod(0o755)
        result=self.run_runtime();self.assertNotEqual(result.returncode,0)
        self.assertIn('glibc',result.stderr);self.assertFalse(list(self.home.rglob('python3')))
    def test_concurrent_installers_publish_one_complete_runtime(self):
        first=subprocess.Popen(['/usr/bin/perl',str(self.script),'ensure'],env=self.env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        second=self.run_runtime();out,err=first.communicate(timeout=15)
        self.assertEqual(first.returncode,0,err);self.assertEqual(second.returncode,0,second.stderr)
        self.assertEqual(out,second.stdout);self.assertFalse(list(self.home.rglob('.fetch-*')))
    def test_runtime_directory_symlink_refused(self):
        parent=self.home/'data/mercury';parent.mkdir(parents=True)
        other=self.root/'other';other.mkdir();(parent/'runtime').symlink_to(other)
        result=self.run_runtime();self.assertNotEqual(result.returncode,0)
        self.assertEqual(list(other.iterdir()),[])
if __name__=='__main__':unittest.main()
