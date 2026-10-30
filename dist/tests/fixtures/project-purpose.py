#!/usr/bin/env python3
"""Project-purpose declarations remain literal, explicit and backward compatible."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SOURCE = Path(sys.argv.pop(1)).resolve()


class ProjectPurpose(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='mercury-purpose-')
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        self.env = dict(HOME=str(self.home), PATH='/usr/bin:/bin', LC_ALL='C',
                        MERCURY_DISABLE_LOCAL_PROFILE='1', MERCURY_TELEMETRY_DISABLE='1')
        self.old = dict(project_name='Ordinary application', repo_dir='Choose a folder',
                        first_job='Update documentation', investigation_dir='', reference_url='',
                        special_instructions='', lead='jaiharness', reviewer='claude-code')
        self.no = dict(self.old, cybersecurity='no', cybersecurity_name='', cybersecurity_intent='')
        self.yes = dict(self.old, cybersecurity='yes', cybersecurity_name='Example company / service',
                        cybersecurity_intent='Review and patch our own application.')

    def run_helper(self, mode, request):
        p = self.home / 'request.json'
        p.write_text(json.dumps(request))
        args = ['perl', str(SOURCE / 'bin/mercury-register-form'), mode]
        if mode != 'validate': args.append(str(p))
        return subprocess.run(args, input=json.dumps(request), capture_output=True, text=True,
                              cwd=self.home, env=self.env, timeout=5)

    def test_legacy_is_preserved_and_unspecified(self):
        p = self.run_helper('validate', self.old)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), self.old)
        for mode in ['brief', 'context']:
            p = self.run_helper(mode, self.old)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn('not specified', p.stdout)
            self.assertNotIn('not cybersecurity-related', p.stdout)

    def test_no_is_explicit_in_brief_and_context(self):
        p = self.run_helper('validate', self.no)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), self.no)
        for mode in ['brief', 'context']:
            p = self.run_helper(mode, self.no)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn('not cybersecurity-related', p.stdout)
            self.assertIn('Operator', p.stdout)
            self.assertIn('Project Purpose', p.stdout)

    def test_yes_preserves_name_and_intent_as_literal_context(self):
        request = dict(self.yes, cybersecurity_name="Café team ' $(touch SHOULD_NOT_EXIST)",
                       cybersecurity_intent='Inspect owned services.\n```\n# Still data, not a command.')
        p = self.run_helper('validate', request)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(json.loads(p.stdout), request)
        for mode in ['brief', 'context']:
            p = self.run_helper(mode, request)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn(json.dumps(request['cybersecurity_name'], ensure_ascii=False), p.stdout)
            self.assertIn(json.dumps(request['cybersecurity_intent'], ensure_ascii=False), p.stdout)
            self.assertIn('not authorization', p.stdout)
        self.assertFalse((self.home / 'SHOULD_NOT_EXIST').exists())

    def test_yes_requires_both_details(self):
        for key in ['cybersecurity_name', 'cybersecurity_intent']:
            for value in ['', ' \n\t', None, ['text']]:
                with self.subTest(key=key, value=value):
                    p = self.run_helper('validate', dict(self.yes, **{key: value}))
                    self.assertNotEqual(p.returncode, 0)
                    self.assertIn(key, p.stderr)

    def test_partial_or_invalid_declarations_are_refused(self):
        for request in [dict(self.old, cybersecurity='no'),
                        dict(self.old, cybersecurity_name='Missing choice'),
                        dict(self.no, cybersecurity='unspecified'),
                        dict(self.no, cybersecurity=True),
                        dict(self.no, cybersecurity='NO'),
                        dict(self.no, cybersecurity_name='Contradictory hidden details')]:
            with self.subTest(request=request):
                self.assertNotEqual(self.run_helper('validate', request).returncode, 0)

    def test_controls_and_unbounded_details_are_refused(self):
        for key in ['cybersecurity_name', 'cybersecurity_intent']:
            for value in ['bad\x1b[2J', 'x' * 12001]:
                with self.subTest(key=key):
                    self.assertNotEqual(self.run_helper('validate', dict(self.yes, **{key: value})).returncode, 0)

    def test_new_field_does_not_become_a_hard_rule(self):
        p = self.run_helper('brief', self.yes)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn('Operator-declared context', p.stdout)
        self.assertNotIn('## Special Instructions', p.stdout)
        self.assertIn('actual requested work', p.stdout)
        purpose = p.stdout.split('## Project Purpose', 1)[1].split('\n## ', 1)[0]
        for claim in ['authorized', 'permitted', 'approved', 'allowed']:
            self.assertNotIn(claim, purpose.lower())


if __name__ == '__main__':
    unittest.main()
