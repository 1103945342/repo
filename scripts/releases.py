"""Read only public GitHub releases. Never save or install a deb."""
import hashlib
import json
import os
import re
import subprocess
import time
from pathlib import Path
from urllib.request import Request, urlopen

ARCHES = ('iphoneos-arm64', 'iphoneos-arm64e')
UNSTABLE = re.compile(r'(?:^|[._+-])(?:alpha|beta|rc|pre|preview|dev|nightly|snapshot)\d*(?:$|[._+-])', re.I)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_url(url, limit=8 << 20, **headers):
    with urlopen(Request(url, headers=headers), timeout=35) as response:
        data = response.read(limit + 1)
    require(len(data) <= limit, 'Response too large: ' + url)
    return data


def select(repo, releases, keep):
    stable = [r for r in releases if not r['draft'] and not r['prerelease']
              and not UNSTABLE.search(r['tag_name'])]
    stable.sort(key=lambda r: r['published_at'], reverse=True)
    require(stable, f'{repo}: no stable release')
    for r in stable[:keep]:
        label = repo + ' ' + r['tag_name']
        assets = {}
        for a in r['assets']:
            name = a['name']
            if name != 'SHA256SUMS' and not name.endswith('.deb'):
                continue
            url = a['browser_download_url']
            require(a['state'] == 'uploaded' and a['size'] > 0 and
                    url.startswith(f'https://github.com/{repo}/releases/download/') and
                    not any(c.isspace() for c in url), f'{label}: invalid asset {name}')
            assets[name] = dict(url=url, size=a['size'], digest=a.get('digest'), id=a['id'])
        require('SHA256SUMS' in assets, f'{label}: missing SHA256SUMS')
        debs = {}
        for arch in ARCHES:
            names = [n for n in assets if n.endswith('_' + arch + '.deb')]
            require(len(names) == 1, f'{label}: expected one {arch} deb, got {len(names)}')
            debs[arch] = dict(name=names[0], **assets[names[0]])
        yield dict(repo=repo, label=label, page=r['html_url'], sums=assets['SHA256SUMS'], debs=debs)


def discover(repo, keep):
    require(re.fullmatch(r'[\w-]+/[\w.-]+', repo, re.ASCII), 'Invalid repository: ' + repo)
    url = f'https://api.github.com/repos/{repo}/releases?per_page=50'
    headers = {}
    if os.getenv('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    return list(select(repo, json.loads(read_url(url, **headers)), keep))


def checksums(release):
    asset = release['sums']
    data = read_url(asset['url'], 1 << 20)
    if asset['digest']:
        require('sha256:' + hashlib.sha256(data).hexdigest() == asset['digest'],
                release['label'] + ': invalid SHA256SUMS digest')
    sums = {}
    for line in data.decode().splitlines():
        m = re.fullmatch(r'([a-fA-F0-9]{64})\s+\*?(?:\./)?(.+)', line)
        if m:
            require(m[2] not in sums, 'Duplicate checksum: ' + m[2])
            sums[m[2]] = m[1].lower()
    for a in release['debs'].values():
        name = a['name']
        require(name in sums, 'Missing checksum: ' + name)
        require(not a['digest'] or a['digest'] == 'sha256:' + sums[name], 'GitHub digest mismatch: ' + name)
    return sums


def verify_stream(stream, size, expected):
    # dpkg-deb -f needs only the leading control member. Verify all bytes first.
    digest = hashlib.sha256()
    total = 0
    head = bytearray()
    while True:
        block = stream.read(1 << 20)
        if not block:
            break
        total += len(block)
        require(total <= size, 'Oversized download')
        digest.update(block)
        if len(head) < 4 << 20:
            head.extend(block)
    require(total == size and digest.hexdigest() == expected, 'Size or SHA256 mismatch')
    return bytes(head)


def extract(head):
    p = subprocess.run(['dpkg-deb', '--field', '-'], input=head, stdout=subprocess.PIPE,
                       check=True, timeout=30)
    return p.stdout.decode().strip()


def control(asset, sha, cache):
    key = cache / (sha + '.txt')
    if key.exists():
        return key.read_text()
    print('Verify', asset['name'], flush=True)
    for attempt in range(3):
        try:
            with urlopen(asset['url'], timeout=90) as response:
                head = verify_stream(response, asset['size'], sha)
            break
        except OSError:
            if attempt == 2:
                raise
            time.sleep(3)
    text = extract(head)
    cache.mkdir(exist_ok=True, parents=True)
    key.write_text(text)
    return text


def fields(text):
    result = {}
    reserved = {'filename', 'size', 'md5sum', 'sha1', 'sha256', 'sha512'}
    for line in text.splitlines():
        if line.startswith((' ', '\t')) and result:
            result[key] += '\n' + line
            continue
        name, colon, value = line.partition(':')
        key = name.lower()
        require(colon and re.fullmatch('[a-z0-9-]+', key) and key not in reserved
                and key not in result, 'Invalid control field: ' + name)
        result[key] = value.strip()
    for k in ('package', 'version', 'architecture', 'description', 'section', 'maintainer'):
        require(result.get(k), 'Missing control field: ' + k)
    return result


def collect(releases, cache):
    rows, latest, identities = [], {}, set()
    for release in releases:
        print(release['label'], flush=True)
        sums = checksums(release)
        pair = set()
        for arch, asset in release['debs'].items():
            sha = sums[asset['name']]
            raw = control(asset, sha, cache)
            f = fields(raw)
            pkg, version = f['package'], f['version']
            require(f['architecture'] == arch, 'Architecture mismatch: ' + asset['name'])
            pair.add((pkg, version))
            identity = (pkg, version, arch)
            require(identity not in identities, f'Duplicate package: {identity}')
            identities.add(identity)
            if 'author' not in f:
                raw += '\nAuthor: ' + f['maintainer']
            rows.append(f"{raw}\nFilename: {asset['url']}\nSize: {asset['size']}\nSHA256: {sha}\n\n")
            latest.setdefault(pkg, (f, release['page']))
        require(len(pair) == 1, release['label'] + ': mismatched architectures')
    require(rows, 'Refusing to publish an empty index')
    return ''.join(rows).encode(), latest
