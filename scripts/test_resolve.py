import runpy
from pathlib import Path
import unittest
from unittest.mock import Mock

latest = runpy.run_path(str(Path(__file__).with_name('1-resolve.py')))['latest']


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


if __name__ == '__main__':
    unittest.main()
