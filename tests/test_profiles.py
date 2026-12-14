"""Test profiles in a temporary directory with simulated GitHub API responses."""
import base64
import hashlib
from importlib import import_module, util
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from support import INTEGRATION, ROOT, const, profiles

spec = util.spec_from_file_location('prepare_profile', ROOT / 'tools' / 'prepare_profile.py')
prepare = util.module_from_spec(spec)
spec.loader.exec_module(prepare)
BUNDLED = INTEGRATION / '_vendor' / ('pywizlight_' + const.DEFAULT_SHA)
TEST_SHA = hashlib.sha1(b'local test revision').hexdigest()


class ProfileTests(unittest.TestCase):
    def test_bundled_pinned_and_isolated(self):
        sentinel = object()
        with patch.dict(sys.modules, {'pywizlight': sentinel}):
            lib = profiles.load_profile(const.DEFAULT_SHA)
            self.assertIs(sys.modules['pywizlight'], sentinel)
            self.assertIn(const.DEFAULT_SHA, lib.wizlight.__module__)
            self.assertIn('PR #220', lib.label)
            meta = json.loads((BUNDLED / 'profile.json').read_text(encoding='utf-8'))
            self.assertEqual(meta['git_blobs']['bulb.py'], [46127, '48bd7446838f4507b618be29be997b50eb95f4eb'])
            self.assertEqual(meta['git_blobs']['segments.py'][1], '4be963d3ee68a5913982f62f313fd2d097324223')
            self.assertIn(const.DEFAULT_SHA, profiles.list_profiles())
        self.assertEqual(json.loads((INTEGRATION / 'manifest.json').read_text())['requirements'], [])

    def test_bad_profile_id_no_dynamic_path(self):
        for name in ('main', '../', 'not_a_sha', 'f' * 41, '', None):
            with self.assertRaises(profiles.ProfileError):
                profiles.load_profile(name)

    def test_pr_branch_commit_selection(self):
        head = {'head': {'repo': {'full_name': 'test/pywizlight'}, 'ref': 'new/source', 'sha': TEST_SHA}}
        with patch.object(prepare, 'get_json', return_value=head) as request:
            meta = prepare.resolve('base/pywizlight', pr=7, branch=None, commit=None)
            request.assert_called_once_with('base/pywizlight/pulls/7')
            self.assertEqual(meta['repository'], 'test/pywizlight')
            self.assertEqual(meta['sha'], TEST_SHA)
        response = {'ref':'refs/heads/new/source', 'object':{'sha':TEST_SHA}}
        with patch.object(prepare, 'get_json', return_value=response):
            branch = prepare.resolve('test/pywizlight', pr=None, branch='new/source', commit=None)
            self.assertEqual(branch['sha'], TEST_SHA)
        with patch.object(prepare, 'get_json', side_effect=AssertionError):
            direct = prepare.resolve('test/pywizlight', pr=None, branch=None, commit=TEST_SHA)
            self.assertEqual(direct['sha'], TEST_SHA)

    def test_install_second_copy_load_and_detect_change(self):
        # Use a synthetic commit only for an isolated test profile, never in the shipped folder.
        files = {p.name: p.read_bytes() for p in BUNDLED.iterdir()
                 if p.suffix == '.py' or p.name == 'LICENSE'}
        tree = []
        api = {}
        for name, data in files.items():
            blob = prepare.git_blob(data)
            tree.append({'type':'blob','mode':'100644', 'sha':blob, 'size':len(data),
                         'path':name if name=='LICENSE' else 'pywizlight/'+name})
            api['test/pywizlight/git/blobs/'+blob] = {
                'encoding':'base64', 'content':base64.b64encode(data).decode(), 'sha':blob, 'size':len(data)}
        api[f'test/pywizlight/git/trees/{TEST_SHA}?recursive=1'] = {'tree':tree}
        revision = dict(repository='test/pywizlight', base='test/pywizlight', sha=TEST_SHA,
                        pr=None, ref='test/branch')
        with patch.object(prepare, 'get_json', side_effect=api.__getitem__):
            meta, original = prepare.download(revision)
        self.assertEqual(original, files)
        default = profiles.load_profile(const.DEFAULT_SHA)
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            bad = dict(original)
            bad['bulb.py'] += b'\n'
            with self.assertRaises(ValueError):
                prepare.install(path, meta, bad)
            directory = prepare.install(path, meta, original)
            with self.assertRaises(ValueError):
                prepare.install(path, meta, original)
            vendor = import_module('wiz_unit._vendor')
            with patch.object(profiles, '_VENDOR', path), patch.object(vendor, '__path__', [str(path)]):
                self.assertIn('test/branch', profiles.list_profiles()[TEST_SHA])
                other = profiles.load_profile(TEST_SHA)
                self.assertIsNot(other.PilotBuilder, default.PilotBuilder)
                self.assertIsNot(other.wizlight, default.wizlight)
                (directory / 'segments.py').write_bytes(b'')
                with self.assertRaises(profiles.ProfileError):
                    profiles.load_profile(TEST_SHA)

    def test_incompatible_api_and_global_import_rejected(self):
        with self.assertRaises(ValueError):
            prepare.adapt('segments.py', b'class NoSteps: pass\n')
        with self.assertRaises(ValueError):
            prepare.adapt('bulb.py', b'class NoBuilder: pass\n')
        with self.assertRaises(ValueError):
            prepare.adapt('x.py', b'import pywizlight\n')
        self.assertEqual(prepare.adapt('x.py', b'from pywizlight.vec import Vector\n'),
                         b'from .vec import Vector\n')
        self.assertEqual(prepare.adapt('x.py', b'from pywizlight import discovery\n'),
                         b'from . import discovery\n')
