"""Offline integration checks for the OpenAI plugin and standalone skill."""
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from tools import openai as package


class OpenAIPlugin(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Windows sandbox TEMP itself can consume half of MAX_PATH. Build alongside
        # the release, then run the installed skill from an unrelated workspace.
        release = package.ROOT / '.release'
        release.mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=release, prefix='lemo ')
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.zip, cls.market = package.build(cls.root / 'output')
        cls.skill = cls.market / 'plugin' / package.SKILL

    def setUp(self):
        work = tempfile.TemporaryDirectory(prefix='工作 区 ')
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)

    def setup_call(self, *args, skill=None, code=0, **env):
        proc = subprocess.run([sys.executable, '-X', 'utf8', (skill or self.skill) / 'scripts/setup.py', *args],
                              env={**os.environ, 'LEMO_OPUSCAR_HOME': '', 'LEMO_OPUSCAR_REPO': '', **env},
                              cwd=self.work, capture_output=True, encoding='utf8', timeout=45)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc.stdout.strip()

    def test_catalog_and_archive(self):
        catalog = json.loads((self.market / '.agents/plugins/marketplace.json').read_bytes())
        entry, = catalog['plugins']
        self.assertEqual(self.market / entry['source']['path'] / package.SKILL, self.skill)
        with ZipFile(self.zip) as z:
            names = set(z.namelist())
            self.assertEqual(json.loads(z.read('plugin.json'))['name'], entry['name'])
            self.assertIn(f'name: {entry["name"]}\n', z.read(package.SKILL + '/SKILL.md').decode())
            self.assertIn(b'$lemo-opuscar', z.read(package.SKILL + '/agents/openai.yaml'))
            self.assertFalse(any(any(p in name.split('/') for p in (
                '..', 'films', '.git', '_template', '.venv', 'node_modules', '__pycache__')) for name in names))
            for rel in ('AGENTS.md', 'LICENSE', 'core/image/gen_image.py', 'core/render/mux.py',
                        'tools/fetch.py', 'styles/caption-news/demo/tools/footage.py',
                        'styles/countdown/demo/tools/grab.py', 'styles/caption-news/demo/tools/commons_thumb.py',
                        'styles/caption-news/demo/tools/commons-tools/seg.py'):
                self.assertIn(f'{package.LIB}/{rel}', names)
            styles = [p for p in names if p.endswith('/style.json')]
            self.assertEqual(len(styles), 99)
            self.assertEqual(sum('image-generation' in json.loads(z.read(p)).get('needs', []) for p in styles), 3)
            for p in styles:
                for name in ['STYLE.md', 'DEMO.md']:
                    self.assertIn(p.removesuffix('style.json') + name, names)
        old = self.zip.read_bytes()
        rebuilt, market = package.build(self.root / 'other')
        self.assertEqual(old, rebuilt.read_bytes())
        self.assertEqual(market.name, self.market.name)

    def test_redirected_windows_cache(self):
        detect = runpy.run_path(str(self.skill / 'scripts/setup.py'))['use_cached_chrome']
        manifest = self.work / 'browsers.json'
        manifest.write_text(json.dumps({'browsers': [{'name': 'chromium-headless-shell', 'revision': '123'}]}))
        exe = self.work / 'ms-playwright/chromium_headless_shell-123/chrome-headless-shell-win64/chrome-headless-shell.exe'
        exe.parent.mkdir(parents=True)
        with patch.dict(os.environ, {'LOCALAPPDATA': str(self.work / 'sandbox')}, clear=True):
            detect(self.work, manifest)
            self.assertNotIn('PLAYWRIGHT_CHROME', os.environ)
            exe.touch()
            os.environ['PLAYWRIGHT_BROWSERS_PATH'] = '0'
            detect(self.work, manifest)
            self.assertNotIn('PLAYWRIGHT_CHROME', os.environ)
            del os.environ['PLAYWRIGHT_BROWSERS_PATH']
            os.environ['PLAYWRIGHT_CHROME'] = 'custom'
            detect(self.work, manifest)
            self.assertEqual(os.environ.pop('PLAYWRIGHT_CHROME'), 'custom')
            detect(self.work, manifest)
            self.assertEqual(os.environ['PLAYWRIGHT_CHROME'], str(exe))

    def test_cached_copy_and_native_run(self):
        output = self.setup_call(PLAYWRIGHT_CHROME=str(self.work / 'missing-chrome'))
        self.assertIn('PLAYWRIGHT_CHROME is not a file', output)
        self.assertIn('ffprobe:', output)
        self.assertIn('packages: core pending', output)
        lib = Path(output.splitlines()[-1].removeprefix('LIB='))
        self.assertTrue(lib.is_relative_to(self.work))
        self.assertEqual(len(list(lib.glob('styles/*/STYLE.md'))), 99)
        self.assertEqual((lib / '.gitignore').read_text().strip(), '*')
        self.assertIn('Demo notes:', self.setup_call('demo', 'blueprint'))
        self.setup_call('demo', '../blueprint', code=1)
        self.setup_call('deps', 'bad', code=2)
        self.assertFalse((lib / '.lemo-deps.lock').exists())
        self.assertIn('usage:', self.setup_call('run', 'python', 'tools/fetch.py', '--help'))
        self.assertFalse((self.skill / 'references/library/.venv').exists())

    def test_packaged_render(self):
        # Exercise the bundled renderer, native PATH resolution and Unicode project paths.
        driver = Path(os.environ.get('LEMO_TEST_PLAYWRIGHT_CORE', package.ROOT / 'node_modules/playwright-core'))
        if not (driver / 'cli.js').is_file():
            self.skipTest('Run setup.py deps for the browser integration test.')
        lib = self.root / 'render'
        opts = {'LEMO_OPUSCAR_HOME': str(lib)}
        self.setup_call(**opts)
        shutil.copytree(driver, lib / 'node_modules/playwright-core')
        (self.work / 'index.html').write_text("""
            <canvas width="320" height="180"></canvas>
            <script>
            window.DUR = 2
            const ctx = document.querySelector('canvas').getContext('2d')
            window.render = t => {
                ctx.fillStyle = '#102038'
                ctx.fillRect(0, 0, 320, 180)
                ctx.fillStyle = '#ffb20a'
                ctx.fillRect(40 + 100 * t, 60, 48, 48)
            }
            window.READY = true
            </script>""", encoding='utf8')
        self.setup_call('run', 'node', 'core/render/video.mjs', self.work, '--size', '320x180',
                        '--workers', '1', '--fps', '24', **opts)
        mix, film = self.work / 'mix.wav', self.work / 'film.mp4'
        self.setup_call('run', 'ffmpeg', '-loglevel', 'error', '-f', 'lavfi', '-i', 'sine=duration=2', mix, **opts)
        self.setup_call('run', 'python', 'core/render/mux.py', self.work / 'out/video.mp4', mix, film, '24', '0', **opts)
        result = self.setup_call('run', 'ffprobe', '-v', 'error', '-show_entries',
                                 'stream=codec_name,duration,nb_frames', '-of', 'json', film, **opts)
        video, audio = json.loads(result)['streams']
        self.assertEqual((video['codec_name'], audio['codec_name'], int(video['nb_frames'])), ('h264', 'aac', 48))
        for stream in (video, audio):
            self.assertAlmostEqual(float(stream['duration']), 2, delta=.05)
        frames = self.setup_call('run', 'ffmpeg', '-loglevel', 'error', '-i', film, '-an', '-f', 'framemd5', '-', **opts)
        fingerprints = [row.split(',')[-1] for row in frames.splitlines() if not row.startswith('#')]
        self.assertEqual(len(set(fingerprints)), 48)

    def test_preserve_existing_folder(self):
        data = self.work / 'notes.txt'
        data.write_bytes(b'keep me')
        self.setup_call('init', LEMO_OPUSCAR_HOME=str(self.work), code=1)
        self.assertEqual(data.read_bytes(), b'keep me')

    def test_lightweight_install_from_local_git(self):
        # A tiny main branch exercises the actual sparse installer without a network.
        source = self.work / 'fixture'
        source.mkdir()
        def git(*args):
            subprocess.run(['git', *args], cwd=source, capture_output=True, check=True)
        git('init', '-b', 'main')
        for file in ['AGENTS.md', 'package.json', 'package-lock.json', 'requirements.txt',
                     'requirements-music.txt', 'requirements-voice.txt', 'core/render/video.mjs',
                     'styles/README.md', 'tools/fetch.py', 'core/render/mux.py', 'core/image/gen_image.py',
                     'styles/test-style/STYLE.md', 'styles/test-style/demo/example.js']:
            dest = source / file
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_text('sample')
        git('add', '.')
        git('-c', 'user.name=Fixture', '-c', 'user.email=test@example.invalid', '-c', 'commit.gpgsign=false',
            'commit', '-m', 'fixture')
        # A bundle exercises Git's native transport even where the Git for Windows
        # local-directory transport cannot launch its sh-based upload-pack.
        bundle = self.work / 'fixture.bundle'
        git('bundle', 'create', str(bundle), '--all')
        standalone = self.work / 'standalone'
        shutil.copytree(self.skill / 'scripts', standalone / 'scripts')
        self.setup_call(skill=standalone, code=1)
        kwargs = dict(skill=standalone, LEMO_OPUSCAR_REPO=str(bundle))
        self.setup_call('init', **kwargs)
        copy = self.work / '.lemo-opuscar'
        sample = copy / 'styles/test-style/demo/example.js'
        self.assertFalse(sample.exists())
        (copy / 'AGENTS.md').write_text('local change')
        self.setup_call('demo', 'test-style', **kwargs)
        self.assertTrue(sample.exists())
        self.assertEqual((copy / 'AGENTS.md').read_text(), 'local change')


if __name__ == '__main__':
    unittest.main()
