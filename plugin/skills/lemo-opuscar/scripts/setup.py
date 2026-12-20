#!/usr/bin/env python3
"""Resolve a checkout or packaged library, probe tools and install requested tiers."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager

SKILL = Path(__file__).resolve().parents[1]
BUNDLE = SKILL / 'references/library'
REPO = 'https://github.com/Liccsu/lemo-opuscar.git'
WIN = os.name == 'nt'
PYTHON = Path('.venv/Scripts/python.exe' if WIN else '.venv/bin/python')
TIERS = {'core': 'requirements.txt', 'voice': 'requirements-voice.txt', 'music': 'requirements-music.txt'}


def is_library(folder):
    return all((folder / f).is_file() for f in (
        'AGENTS.md', 'core/render/video.mjs', 'core/render/mux.py', 'tools/fetch.py',
        'core/image/gen_image.py', 'styles/README.md', 'package.json', 'package-lock.json', *TIERS.values()))


def library(init=False):
    override = os.environ.get('LEMO_OPUSCAR_HOME')
    if override:
        dest = Path(override).expanduser().resolve()
    else:
        for root in (Path.cwd(), *Path.cwd().parents):
            if is_library(root):
                return root
        checkout = SKILL.parent.parent.parent
        if not is_library(BUNDLE) and is_library(checkout):
            return checkout
        dest = Path.cwd() / '.lemo-opuscar'
    bundled = is_library(BUNDLE)
    if bundled:
        stamp = (BUNDLE / '.edition').read_text(encoding='utf8').strip()
        if not re.fullmatch(r'[0-9a-f]{16}', stamp):
            sys.exit('Invalid bundled library stamp.')
        if not override:
            dest /= stamp
    if is_library(dest):
        if bundled and (dest / '.edition').is_file() and (dest / '.edition').read_text().strip() != stamp:
            sys.exit('Different library edition at this path. Choose a fresh LEMO_OPUSCAR_HOME.')
        return dest
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
        sys.exit(f'{dest} is not an empty directory or Lemo-Opuscar library. Set LEMO_OPUSCAR_HOME.')
    if not bundled and not init:
        sys.exit('Library unavailable. Set LEMO_OPUSCAR_HOME to a checkout or run setup.py init to clone the fork.')
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Never replace a checkout. Only publish a complete copy, leaving failed installs out of the way.
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix='.lemo-init-') as stage:
        source = Path(stage) / 'library'
        if bundled:
            shutil.copytree(BUNDLE, source)
            (source / '.gitignore').write_text('*\n', encoding='utf8')
        else:
            repo = os.environ.get('LEMO_OPUSCAR_REPO') or REPO
            subprocess.run(['git', 'clone', '--depth=1', '--filter=blob:none', '--sparse',
                            '--branch', 'main', '--', repo, source], check=True)
            subprocess.run(['git', 'sparse-checkout', 'set', '--no-cone', '/*', '!/styleboard/',
                            '!/docs/', '!/styles/*/demo/', '!/styles/*/poster.jpg'], cwd=source, check=True)
            subprocess.run(['git', 'config', 'lemo.sparse', 'true'], cwd=source, check=True)
        if not is_library(source):
            sys.exit('The selected source is missing the library guides or renderer.')
        if dest.exists():
            dest.rmdir()  # empty only
        # Windows may briefly hold handles on files that were just copied.
        for delay in (0.1, 0.3, 0.6, None):
            try:
                source.rename(dest)
                break
            except PermissionError:
                if delay is None:
                    raise
                time.sleep(delay)
    return dest


def demo(lib, slug):
    if not re.fullmatch(r'[a-z0-9][a-z0-9-]*', slug) or not (lib / 'styles' / slug / 'STYLE.md').is_file():
        sys.exit('Unknown style. See styles/README.md for slugs.')
    folder = lib / 'styles' / slug
    if (lib / '.git').exists() and not (folder / 'demo').is_dir():
        managed = subprocess.run(['git', 'config', '--get', 'lemo.sparse'], cwd=lib, capture_output=True)
        if managed.stdout.strip() == b'true':
            subprocess.run(['git', 'sparse-checkout', 'add', f'/styles/{slug}/demo/',
                            f'/styles/{slug}/poster.jpg'], cwd=lib, check=True)
    if (folder / 'DEMO.md').is_file():
        print('Demo notes:', folder / 'DEMO.md')
    if (lib / '.edition').exists() or not (folder / 'demo').is_dir():
        print('Full demo source and poster require a full checkout.')
    else:
        print('Demo source:', folder / 'demo')


def version(command, flag='--version'):
    try:
        result = subprocess.run([command, flag], capture_output=True, encoding='utf8',
                                errors='replace', timeout=10)
        if result.returncode == 0 and result.stdout.strip():
            return result.stdout.splitlines()[0].strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ''


def use_cached_chrome(local, manifest=Path('node_modules/playwright-core/browsers.json')):
    # A sandbox can redirect LOCALAPPDATA to a temporary directory on every run.
    # Reuse only the shell pinned by the installed Playwright, without writing to its cache.
    if os.environ.get('PLAYWRIGHT_CHROME') or os.environ.get('PLAYWRIGHT_BROWSERS_PATH'):
        return
    if not manifest.is_file() or Path(os.environ.get('LOCALAPPDATA', local)) == local:
        return
    for browser in json.loads(manifest.read_bytes())['browsers']:
        if browser['name'] == 'chromium-headless-shell' and re.fullmatch(r'[0-9]+', browser['revision']):
            folder = local / 'ms-playwright' / ('chromium_headless_shell-' + browser['revision'])
            exe = folder / 'chrome-headless-shell-win64/chrome-headless-shell.exe'
            if exe.is_file():
                os.environ['PLAYWRIGHT_CHROME'] = str(exe)
            return


def prepare_path():
    # A broken NVM shim may precede a usable runtime on Windows. Keep changes in this process.
    if WIN:
        local = Path.home() / 'AppData/Local'
        nvm = local / 'Author Software/nvm/installs'
        if not re.match(r'^v\d+\.', version('node')):
            candidates = sorted(nvm.glob('v*/node.exe'), key=lambda p: p.stat().st_mtime, reverse=True)
            node = next((p for p in candidates if re.match(r'^v(2\d|[3-9]\d)\.', version(p))), None)
            if node:
                os.environ['PATH'] = str(node.parent) + os.pathsep + os.environ.get('PATH', '')
        if not shutil.which('ffmpeg'):
            folders = (local / 'Microsoft/WinGet/Packages').glob('Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe')
            ff = next((f for f in folders if f.with_name('ffprobe.exe').is_file()), None)
            if ff:
                os.environ['PATH'] = str(ff.parent) + os.pathsep + os.environ.get('PATH', '')


def tools():
    missing = []
    for name, minimum in [('node', 20), ('npm', 0), ('ffmpeg', 7), ('ffprobe', 7)]:
        path = shutil.which(name)
        value = version(path, '-version' if name.startswith('ff') else '--version') if path else ''
        if name.startswith('ff'):
            value = value.split(' version ')[-1].split(' ')[0]
        match = re.match(r'^[nv]?(\d+)\.', value)
        if not value or (match and int(match[1]) < minimum) or (not match and not name.startswith('ff')):
            missing.append(name + (f' {minimum}+' if minimum else ''))
        print(f'{name}: {value or "unavailable"} ({path or "not on PATH"})')
    if missing:
        print('! missing or incompatible:', ', '.join(missing))
    return missing


def signature(*files):
    h = hashlib.sha256()
    for path in files:
        h.update(Path(path).read_bytes())
    return h.hexdigest()


def installed(marker, sig):
    return marker.is_file() and marker.read_text(encoding='utf8').strip() == sig


@contextmanager
def lock():
    folder = Path('.lemo-deps.lock')
    try:
        folder.mkdir()
    except FileExistsError:
        sys.exit(f'{folder.resolve()} exists. Wait for the other install or check for an interrupted run.')
    try:
        (folder / 'pid').write_text(str(os.getpid()))
        yield
    finally:
        (folder / 'pid').unlink(missing_ok=True)
        folder.rmdir()


def dependencies(tiers, install):
    node_mark = Path('node_modules/.lemo-node')
    node_sig = signature('package.json', 'package-lock.json')
    cli = Path('node_modules/playwright-core/cli.js')
    ready = cli.is_file() and Path('node_modules/three/package.json').is_file() and installed(node_mark, node_sig)
    chrome = os.environ.get('PLAYWRIGHT_CHROME')
    if chrome and not Path(chrome).is_file():
        message = f'PLAYWRIGHT_CHROME is not a file: {chrome}'
        if install:
            sys.exit(message)
        print('!', message)
        ready = False
    if install:
        if not ready:
            subprocess.run([shutil.which('npm'), 'ci', '--ignore-scripts', '--no-audit', '--no-fund'], check=True)
            node_mark.write_text(node_sig)
            ready = True
        if WIN and not chrome:
            use_cached_chrome(Path.home() / 'AppData/Local')
            chrome = os.environ.get('PLAYWRIGHT_CHROME')
        if not chrome:
            subprocess.run(['node', cli, 'install', 'chromium-headless-shell'], check=True)
        if not Path('.venv').exists():
            if shutil.which('uv'):
                subprocess.run(['uv', 'venv', '--python', '3.12', '.venv'], check=True)
            else:
                subprocess.run([sys.executable, '-m', 'venv', '.venv'], check=True)
        if WIN and PYTHON.is_file():
            # Support build.sh files that expect a POSIX venv layout in Git Bash.
            shim = Path('.venv/bin/python')
            if not shim.exists():
                shim.parent.mkdir(exist_ok=True)
                shim.write_text('#!/bin/sh\nexec "$(dirname "$0")/../Scripts/python.exe" -X utf8 "$@"\n',
                                encoding='utf8', newline='\n')
                shim.chmod(0o755)

    elif not shutil.which('node'):
        ready = False
    elif ready and not chrome:
        # The browser cache may be removed independently of node_modules.
        result = subprocess.run(['node', cli, 'install', '--dry-run', 'chromium-headless-shell'],
                                capture_output=True, encoding='utf8', errors='replace')
        locations = re.findall(r'Install location:\s*([^\r\n]+)', result.stdout, re.I)
        if result.returncode or not any(Path(loc.strip()).is_dir() for loc in locations if 'headless' in loc):
            print('! Headless browser not confirmed. Run deps or set PLAYWRIGHT_CHROME.')
            ready = False

    py = version(PYTHON) if PYTHON.is_file() else ''
    if install and (not py or not re.match(r'Python 3\.(1[1-9]|[2-9]\d)\.', py)):
        sys.exit('The existing .venv needs Python 3.11+. Repair it or use a clean checkout.')
    print('PYTHON=' + str(PYTHON.absolute() if py else sys.executable))
    state = {}
    for tier, req in TIERS.items():
        mark = Path(f'.venv/.lemo-python-{tier}')
        sig = signature(req) + '-' + py
        ok = bool(py) and installed(mark, sig)
        if install and tier in tiers and not ok:
            if tier == 'voice' and not re.match(r'Python 3\.1[123]\.', py):
                sys.exit('The voice tier requires a Python 3.11–3.13 virtual environment.')
            pip = ['uv', 'pip', 'install', '--python', PYTHON] if shutil.which('uv') else [
                PYTHON, '-m', 'pip', 'install', '--disable-pip-version-check']
            subprocess.run([*pip, '-r', req], check=True)
            mark.write_text(sig)
            ok = True
        if tier == 'voice':
            models = all(Path('core/tts', f).is_file() for f in ('kokoro-v1.0.onnx', 'voices-v1.0.bin'))
            if install and tier in tiers and not models:
                subprocess.run([PYTHON, 'tools/fetch.py', 'voice'], check=True)
                models = True
            ok = ok and models
        state[tier] = ok and (tier != 'core' or ready)
    print('packages:', ', '.join(k + (' ready' if v else ' pending') for k, v in state.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='action')
    commands.add_parser('init', help='clone the fork only if the library is absent')
    commands.add_parser('deps', help='install core and optional tiers').add_argument('tiers', nargs='*')
    commands.add_parser('demo').add_argument('slug')
    run = commands.add_parser('run', help='run a library tool with the detected PATH')
    run.add_argument('tool', choices=('node', 'python', 'ffmpeg', 'ffprobe'))
    run.add_argument('args', nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.action == 'deps' and set(args.tiers) - {'voice', 'music'}:
        parser.error('usage: setup.py deps [voice] [music]')
    os.environ['PYTHONUTF8'] = '1'
    lib = library(args.action == 'init')
    os.chdir(lib)
    prepare_path()
    if WIN and args.action != 'deps':
        use_cached_chrome(Path.home() / 'AppData/Local')
    if args.action == 'demo':
        demo(lib, args.slug)
    elif args.action == 'run':
        exe = args.tool
        if exe == 'python':
            exe = PYTHON if PYTHON.is_file() else sys.executable
        sys.exit(subprocess.call([exe, *args.args]))
    else:
        missing = tools()
        if args.action == 'deps':
            if any(s.startswith(('node', 'npm')) for s in missing):
                sys.exit('Install Node 20+ and npm before running deps.')
            with lock():
                dependencies(['core', *args.tiers], True)
        else:
            dependencies([], False)
    print('LIB=' + lib.as_posix())


if __name__ == '__main__':
    if WIN:
        sys.stdout.reconfigure(encoding='utf8')
        sys.stderr.reconfigure(encoding='utf8')
    if sys.version_info < (3, 11):
        sys.exit('Run with Python 3.11+ or uv run --no-project --python 3.12.')
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(f'{exc.cmd[0]} failed (exit {exc.returncode}). See the error above.')
    except OSError as exc:
        sys.exit(f'Setup failed: {exc}')
