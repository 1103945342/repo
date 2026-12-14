import gzip
import hashlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build
import releases as r


class Tests(unittest.TestCase):
    def setUp(self):
        self.repo = 'sample/cli'
        self.page = 'https://github.com/' + self.repo + '/releases/'
        self.index = {'draft': False, 'prerelease': False, 'tag_name': 'v1.0-4.8',
                      'published_at': '2026-01-01', 'html_url': self.page + 'tag/v1.0-4.8', 'assets': []}
        self.data = {}
        checks = []
        for arch in r.ARCHES:
            key = 'test_1.0-4.8_' + arch + '.deb'
            # Mock the control extractor, not the integrity checks or the index writer.
            text = ('Package: test\nVersion: 1.0-4.8\nName: Tool <test>\nArchitecture: ' + arch +
                    '\nMaintainer: Dev\nSection: Utilities\nDescription: CLI\n Details')
            checksum = self.add(key, text.encode())
            checks.append(checksum + '  ' + key)
        self.add('SHA256SUMS', '\n'.join(checks).encode())
        self.add('extra.tar.xz', b'source')
        self.selected = list(r.select(self.repo, [self.index], 3))

    def add(self, name, data):
        url = self.page + 'download/v1.0-4.8/' + name
        digest = hashlib.sha256(data).hexdigest()
        self.data[url] = data
        self.index['assets'].append(dict(name=name, state='uploaded', browser_download_url=url,
                                         id=len(self.data), size=len(data), digest='sha256:' + digest))
        return digest

    def test_filter(self):
        releases = [dict(self.index, tag_name='v2.0-rc2'), dict(self.index, draft=True),
                    dict(self.index, prerelease=True), self.index, dict(self.index, tag_name='v0.1', published_at='2025')]
        self.assertEqual(list(r.select(self.repo, releases, 1)), self.selected)
        with self.assertRaises(ValueError):
            list(r.select(self.repo, [dict(self.index, assets=self.index['assets'][1:])], 1))

    def test_bad_stream(self):
        data = b'x' * 5242881
        digest = hashlib.sha256(data).hexdigest()
        self.assertEqual(len(r.verify_stream(io.BytesIO(data), len(data), digest)), 4194304)
        for bad in [data[:-1], data + b'1', data[:-1] + b'1']:
            with self.assertRaises(ValueError):
                r.verify_stream(io.BytesIO(bad), len(data), digest)

    def test_control(self):
        with self.assertRaises(ValueError):
            r.fields('Filename: fake')
        with self.assertRaises(ValueError):
            r.fields('Package: x\nPackage: y')

    def test_site(self):
        def fetch(req, **kwargs):
            return io.BytesIO(self.data[req if isinstance(req, str) else req.full_url])
        with tempfile.TemporaryDirectory(dir='.') as temp, patch.object(r, 'urlopen', fetch), \
                patch.object(r, 'extract', side_effect=bytes.decode) as extract:
            site = Path(temp) / 'site'
            cache = Path(temp) / 'cache'
            args = ('https://example.org/apt/', self.selected, 'Fxt', 'ok', site, cache)
            build.build(*args)
            build.build(*args)
            self.assertEqual(extract.call_count, 2)
            text = (site / 'index.html').read_text()
            self.assertIn('sileo://source/https://example.org/apt/', text)
            self.assertEqual(text.count('Tool &lt;test&gt;'), 1)
            data = (site / 'Packages').read_bytes()
            self.assertEqual(data.count(b'Filename: https://github.com/'), 2)
            self.assertNotIn(b'extra.tar.xz', data)
            self.assertEqual(gzip.decompress((site / 'Packages.gz').read_bytes()), data)
            self.assertEqual(subprocess.check_output(['xz', '-dc', str(site / 'Packages.xz')]), data)
            for name in ('Packages', 'Packages.gz', 'Packages.xz'):
                raw = (site / name).read_bytes()
                self.assertIn(f'{hashlib.sha256(raw).hexdigest()} {len(raw)} {name}', (site / 'Release').read_text())
            with self.assertRaises(ValueError):
                r.collect(self.selected * 2, cache)
            self.data[self.selected[0]['sums']['url']] = b'corrupt'
            with self.assertRaises(ValueError):
                build.build(*args)
            self.assertEqual((site / 'Packages').read_bytes(), data)
