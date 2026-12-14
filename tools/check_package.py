"""Check the release files using only the Python standard library."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parents[1]
CC = ROOT / 'custom_components'
COMP = CC / 'wiz_segments'


def require(check: bool, message: str) -> None:
    if not check:
        raise SystemExit(f'Error: {message}')


def check(tag: str | None) -> None:
    dirs = [p.name for p in CC.iterdir() if p.is_dir() and p.name != '__pycache__']
    require(dirs == [COMP.name], 'Expected one integration under custom_components.')
    for p in sorted(ROOT.rglob('*.json')):
        rel = p.relative_to(ROOT)
        if any(i.startswith('.') for i in rel.parts):
            continue
        json.loads(p.read_text(encoding='utf-8'))
    manifest = json.loads((COMP / 'manifest.json').read_text(encoding='utf-8'))
    require(manifest['domain'] == COMP.name, 'The domain must match the directory name.')
    require(bool(manifest['codeowners']) and manifest['codeowners'][0].startswith('@'), 'Missing GitHub code owner.')
    repo = manifest['documentation']
    require(bool(re.fullmatch(r'https://github\.com/[a-zA-Z0-9-]+/[\w.-]+', repo)), 'Check the repository URL.')
    require(manifest['issue_tracker'] == repo + '/issues', 'The issue tracker URL does not match the repository.')
    require(manifest['codeowners'][0] == '@' + repo.split('/')[-2], 'Check the GitHub account in the manifest.')
    require((ROOT / 'LICENSE').is_file(), 'Missing project license in the repository root.')
    require((ROOT / 'README.md').is_file(), 'README file not found.')
    version = manifest['version']
    require(bool(re.fullmatch(r'\d+\.\d+\.\d+(?:[-.]?[a-zA-Z]+[\d.]*)?', version)), 'Check the version number.')
    if tag:
        require(tag == 'v' + version, 'The tag does not match the manifest version.')
    hacs = json.loads((ROOT / 'hacs.json').read_text(encoding='utf-8'))
    require(hacs['name'] == manifest['name'], 'The display name does not match hacs.json.')
    for file, size in [('icon.png', 256), ('icon@2x.png', 512)]:
        header = (COMP / 'brand' / file).read_bytes()[:24]
        require(header[:8] == b'\x89PNG\r\n\x1a\n' and struct.unpack('>II',header[16:24]) == (size,size),
                f'{file}: unexpected format or image size.')
    profiles = list((COMP / '_vendor').glob('pywizlight_*/profile.json'))
    require(bool(profiles), 'Bundled library profile not found.')
    for p in profiles:
        meta = json.loads(p.read_text(encoding='utf-8'))
        require(meta['slot'] == 256, f'{p.name}: expected slot 256.')
        for module, digest in meta['sha256'].items():
            require(Path(module).name == module, 'Invalid profile path.')
            raw = (p.parent / module).read_bytes()
            require(sha256(raw).hexdigest() == digest, f'{module}: file contents or line endings changed.')
    print(f'WiZ Fairy Lights – 8-Segment Shifting Color Loop {version}: package structure, metadata, and profiles passed verification.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', help='Optional release tag, e.g. v1.2.0')
    check(parser.parse_args().tag)
