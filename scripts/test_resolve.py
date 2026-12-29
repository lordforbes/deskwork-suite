import runpy
from pathlib import Path
import unittest
from unittest.mock import Mock

_mod = runpy.run_path(str(Path(__file__).with_name('1-resolve.py')))
latest = _mod['latest']
resolve_tool = _mod['resolve_tool']


def release(tag, draft=False, prerelease=False):
    return dict(tag_name=tag, draft=draft, prerelease=prerelease)


class Selection(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        latest.__globals__['gh_json'] = self.api

    def test_mixed_pages(self):
        self.api.side_effect = [[release('v2026.12.18.1')] * 100, [
            release('v1.0.0', draft=True), release('v2.0.0', prerelease=True),
            release('v3.0.0-test.1'), release('v0.100.0'), release('v0.99.0')]]
        self.assertEqual(latest(dict(id='mailcraft', repo='example/suite')), release('v0.100.0'))

    def test_no_old_drive(self):
        self.api.return_value = [release('v0.21.0')]
        with self.assertRaises(SystemExit):
            latest(dict(id='drivecraft', repo='example/drive'))

    def test_drive(self):
        self.api.return_value = [release('v0.22.0')]
        self.assertEqual(latest(dict(id='drivecraft', repo='example/drive')), release('v0.22.0'))

    def test_other_apps(self):
        self.api.return_value = release('2026.12')
        self.assertEqual(latest(dict(id='other', repo='example/app')), release('2026.12'))
        self.api.assert_called_once_with('repos/example/app/releases/latest')


class Tools(unittest.TestCase):
    def setUp(self):
        self.api = Mock()
        resolve_tool.__globals__['gh_json'] = self.api

    def test_fixed(self):
        f = dict(url='https://example/zt.msi', file='zt.msi', size=1, sha256='ab')
        t = resolve_tool(dict(id='zerotier', name='ZeroTier', description='d', version='1.2.3', fixed=dict(x64=f)))
        self.assertEqual((t['kind'], t['version'], t['windows']['x64']), ('download', '1.2.3', f))
        self.api.assert_not_called()

    def test_repo_picks_each_arch(self):
        self.api.return_value = dict(tag_name='1.5.5', assets=[
            dict(name='rustdesk-1.5.5-x86_64.msi', browser_download_url='u1', size=2, digest='sha256:11'),
            dict(name='rustdesk-1.5.5-aarch64.msi', browser_download_url='u2', size=3, digest='sha256:22'),
            dict(name='rustdesk-1.5.5-x86_64.exe', browser_download_url='u3', size=4, digest='sha256:33')])
        t = resolve_tool(dict(id='rustdesk', name='RustDesk', description='d', repo='rustdesk/rustdesk',
                              windows=dict(x64=r'^rustdesk-[0-9.]+-x86_64\.msi$', arm64=r'^rustdesk-[0-9.]+-aarch64\.msi$')))
        self.assertEqual((t['version'], t['windows']['x64']['url'], t['windows']['arm64']['sha256']), ('1.5.5', 'u1', '22'))

    def test_repo_missing_file_stops(self):
        self.api.return_value = dict(tag_name='1.0', assets=[])
        with self.assertRaises(SystemExit):
            resolve_tool(dict(id='x', name='X', description='d', repo='a/b', windows=dict(x64='^x$')))

    def test_optional_is_kept(self):
        self.api.return_value = dict(tag_name='v0.3.127', assets=[dict(name='Yogurt-windows-x64-setup.exe', browser_download_url='u', size=5, digest='sha256:aa')])
        t = resolve_tool(dict(id='yogurt', name='Yogurt', description='d', repo='FrigadeHQ/yogurt', optional=True, windows=dict(x64=r'^Yogurt-windows-x64-setup\.exe$')))
        self.assertEqual((t['optional'], t['version'], t['kind']), (True, '0.3.127', 'download'))
        self.assertFalse(resolve_tool(dict(id='m', name='M', description='d', site_file=True))['optional'])

    def test_site_file_and_shortcut_have_no_download(self):
        self.assertEqual(resolve_tool(dict(id='m', name='M', description='d', site_file=True))['kind'], 'site_file')
        self.assertEqual(resolve_tool(dict(id='c', name='C', description='d', shortcut=True))['kind'], 'shortcut')


if __name__ == '__main__':
    unittest.main()
