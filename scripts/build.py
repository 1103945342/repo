"""Build a flat Sileo source and a Pages landing page from the repository root."""
import argparse
import gzip
import hashlib
import json
import subprocess
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from email.utils import formatdate
from html import escape
from pathlib import Path
from string import Template
from urllib.parse import urlsplit

from releases import collect, discover, read_url, require


def indexes(name, packages):
    blobs = {'Packages': packages, 'Packages.gz': gzip.compress(packages, mtime=0),
             'Packages.xz': subprocess.check_output(['xz', '-1c'], input=packages)}
    lines = [f'Origin: {name}', f'Label: {name}', 'Suite: stable', 'Codename: stable',
             'Version: 1.0', 'Architectures: iphoneos-arm64 iphoneos-arm64e', 'Components: main',
             f'Description: {name} · Rootless & RootHide', 'Date: ' + formatdate(usegmt=True)]
    for key, hashfn in [('MD5Sum', hashlib.md5), ('SHA256', hashlib.sha256), ('SHA512', hashlib.sha512)]:
        lines.append(key + ':')
        for path, data in blobs.items():
            lines.append(f' {hashfn(data).hexdigest()} {len(data)} {path}')
    blobs['Release'] = ('\n'.join(lines) + '\n').encode()
    return blobs


def homepage(name, url, latest):
    cards = []
    for pkg, (f, page) in latest.items():
        title = escape(f.get('name') or pkg)
        desc = escape(f['description'].splitlines()[0])
        icon = f.get('icon', '')
        image = f'<span class="badge">{title[:1].upper()}</span>'
        if icon.startswith('https://'):
            image = f'<img class="badge" src="{escape(icon)}" alt="" width="44" height="44">'
        require(page.startswith('https://github.com/'), 'Unexpected release URL')
        cards.append(f'<li><a href="{escape(page)}">{image}<div><strong>{title}</strong> '
                     f'<code>{escape(f["version"])}</code><p>{desc}</p></div>'
                     '<span aria-hidden="true">↗</span></a></li>')
    return Template(Path('site/index.html').read_text()).substitute(
        name=escape(name), url=escape(url), count=len(cards), cards='\n'.join(cards)).encode()


def build(url, releases, name, revision, output=Path('_site'), cache=Path('.cache/controls')):
    packages, latest = collect(releases, cache)
    blobs = indexes(name, packages)
    blobs['index.html'] = homepage(name, url, latest)
    blobs['CydiaIcon.png'] = Path('site/CydiaIcon.png').read_bytes()
    blobs['revision.txt'] = revision.encode()
    output.mkdir(exist_ok=True)
    for path, data in blobs.items():
        (output / path).write_bytes(data)
    print(f'{len(latest)} packages, {len(releases) * 2} deb entries')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--url', required=True, help='Public Pages base URL')
    args = parser.parse_args()
    url = args.url.rstrip('/') + '/'
    parts = urlsplit(url)
    require(parts.scheme == 'https' and parts.hostname and not parts.query and not parts.fragment, 'Invalid Pages URL')
    config = json.loads(Path('manifest.json').read_text())
    name, keep, repos = config['name'], config['keep'], config['repositories']
    require(re.fullmatch(r'[^\r\n]{1,70}', name) and 1 <= keep <= 10 and repos, 'Invalid manifest')
    with ThreadPoolExecutor(max_workers=4) as pool:
        groups = pool.map(lambda repo: discover(repo, keep), repos)
        releases = [r for group in groups for r in group]
    state = [os.getenv('GITHUB_SHA'), url, config, releases]
    revision = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
    if os.getenv('GITHUB_EVENT_NAME') == 'schedule':
        try:
            if read_url(url + 'revision.txt', 1024).decode() == revision:
                print('No new releases.')
                return
        except (OSError, ValueError):
            pass  # First deployment or Pages unavailable: rebuild, never assume success.
    build(url, releases, name, revision)
    if os.getenv('GITHUB_OUTPUT'):
        with open(os.environ['GITHUB_OUTPUT'], 'a') as out:
            print('deploy=true', file=out)
            print('revision=' + revision, file=out)


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        msg = str(e).replace('%', '%25').replace('\n', '%0A').replace('\r', '%0D')
        print('::error title=Repository sync::' + msg, file=sys.stderr)
        raise
