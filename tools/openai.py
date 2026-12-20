#!/usr/bin/env python3
"""Build the ChatGPT plugin ZIP and an unpacked Codex marketplace from this checkout."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
NAME = 'lemo-opuscar'
SKILL = f'skills/{NAME}'
LIB = f'{SKILL}/references/library'
OUT = ROOT / '.release/openai'
GUIDES = ['AGENTS.md', 'DIRECTOR.md', 'TECHNIQUE.md', 'MY-STYLES.md', 'LICENSE', 'REUSE.toml',
          'package.json', 'package-lock.json', 'requirements.txt', 'requirements-voice.txt',
          'requirements-music.txt', 'tools/fetch.sh', 'tools/fetch.py', 'tools/assets.json', 'styles/README.md']
ENTRY = ['plugin.json', f'{SKILL}/SKILL.md', f'{SKILL}/agents/openai.yaml',
         f'{SKILL}/scripts/setup.py', f'{SKILL}/scripts/setup.sh']


def contents(path):
    src = ROOT / path
    if not src.resolve().is_relative_to(ROOT) or src.is_symlink():
        raise ValueError(f'Invalid package source: {path}')
    data = src.read_bytes()
    if src.suffix in {'.md', '.txt', '.py', '.sh', '.json', '.js', '.mjs', '.css', '.yaml', '.toml', ''}:
        data = data.replace(b'\r\n', b'\n')
    return data


def files():
    # Only tracked resources, plus the specific new entry points. Never glob local models,
    # untracked user material, renders, .env, or a developer's node_modules into a release.
    tracked = subprocess.check_output(['git', 'ls-files', '-z', '--', 'core', 'LICENSES', 'styles/*/style.json',
                                       'styles/*/demo/tools/footage.py', 'styles/countdown/demo/tools/grab.py',
                                       'styles/caption-news/demo/tools/commons-tools/*.py',
                                       'styles/caption-news/demo/tools/commons_thumb.py',
                                       'styles/telestrator/demo/tools/fetch_sources.sh'], cwd=ROOT).decode().split('\0')
    paths = set(GUIDES) | {'core/render/mux.py'}
    styles = set()
    for name in filter(None, tracked):
        path = Path(name)
        if name.startswith('styles/_template/'):
            continue
        if name.startswith('core/'):
            if path.name.startswith('test_') or (name.startswith('core/assets/') and len(path.parts) > 4):
                continue
        if name.endswith('/style.json'):
            slug = path.parent.name
            if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', slug) or json.loads(contents(name))['slug'] != slug:
                raise ValueError(f'Invalid style slug: {slug}')
            styles.add(slug)
            paths.update({f'styles/{slug}/STYLE.md', f'styles/{slug}/DEMO.md'})
        paths.add(name)
    listed = re.findall(r'\]\(([a-z0-9-]+)/STYLE\.md\)', contents('styles/README.md').decode())
    if not listed or len(listed) != len(styles) or set(listed) != styles:
        raise ValueError('Style index and style.json files disagree.')
    archive = {file: contents(f'plugin/{file}') for file in ENTRY}
    digest = hashlib.sha256()
    for file in sorted(paths):
        data = contents(file)
        archive[f'{LIB}/{file}'] = data
        digest.update(file.encode() + b'\0' + hashlib.sha256(data).digest())
    archive[f'{LIB}/.edition'] = digest.hexdigest()[:16].encode() + b'\n'
    return archive, len(styles)


def build(out=OUT):
    archive, count = files()
    manifest = json.loads(archive['plugin.json'])
    if manifest['name'] != NAME or manifest['version'] != json.loads(archive[f'{LIB}/package.json'])['version']:
        raise ValueError('Check plugin.json name and version against package.json.')
    catalog = {
        'name': 'liccsu-lemo', 'interface': {'displayName': 'Lemo-Opuscar · Liccsu'},
        'plugins': [{'name': NAME, 'source': {'source': 'local', 'path': './plugin'},
                     'policy': {'installation': 'AVAILABLE', 'authentication': 'ON_INSTALL'},
                     'category': 'Productivity'}],
    }
    out.mkdir(parents=True, exist_ok=True)
    target = out / f'{NAME}.zip'
    with tempfile.TemporaryDirectory(dir=out) as stage:
        tmp = Path(stage) / target.name
        with ZipFile(tmp, 'w') as z:
            for name, data in sorted(archive.items()):
                info = ZipInfo(name)
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                z.writestr(info, data, compress_type=ZIP_DEFLATED)
        with ZipFile(tmp) as z:
            if z.testzip() or set(z.namelist()) != archive.keys():
                raise ValueError('Archive check failed.')
        tmp.replace(target)
    # Give each immutable marketplace its own path. An update cannot retain removed files
    # or overwrite a user's other plugins. The ZIP always has plugin.json at its root.
    market = out / hashlib.sha256(target.read_bytes() + json.dumps(catalog).encode()).hexdigest()[:16]
    if not market.exists():
        with tempfile.TemporaryDirectory(dir=out) as stage:
            root = Path(stage) / 'marketplace'
            index = root / '.agents/plugins/marketplace.json'
            index.parent.mkdir(parents=True)
            index.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + '\n', encoding='utf8')
            with ZipFile(target) as z:
                z.extractall(root / 'plugin')
            for delay in (0.1, 0.3, 0.6, None):
                try:
                    root.rename(market)
                    break
                except PermissionError:
                    if delay is None:
                        raise
                    time.sleep(delay)
    print(f'{count} styles, {len(archive)} files, {target.stat().st_size / 2**20:.2f} MiB')
    print('ChatGPT:', target)
    print('Codex marketplace:', market)
    print('Standalone skill:', market / 'plugin' / SKILL)
    return target, market


if __name__ == '__main__':
    build()
