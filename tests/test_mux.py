"""End-to-end tests for the shell-free muxer, with generated inputs only."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

MUX = Path(__file__).resolve().parents[1] / 'core/render/mux.py'


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'FFmpeg tools unavailable')
class TestMux(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        version = re.match(rb'ffmpeg version n?(\d+)\.', subprocess.check_output(['ffmpeg', '-version']))
        if version and int(version[1]) < 7:
            raise unittest.SkipTest('requires FFmpeg 7+')
        tmp = tempfile.TemporaryDirectory(prefix='mux 测试 ')
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = Path(tmp.name)
        cls.video = cls.folder / 'video.mp4'
        cls.source('color=s=160x90:r=24:d=2', cls.video)

    @staticmethod
    def source(spec, out):
        subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', '-f', 'lavfi', '-i', spec, out], check=True)

    def setUp(self):
        self.mix = self.folder / 'mix.wav'
        self.out = self.folder / 'finished.mp4'

    def mux(self, *args, color='', status=0):
        result = subprocess.run([sys.executable, MUX, self.video, self.mix, self.out, *args],
                                env=dict(os.environ, LEMO_COLOR=color), capture_output=True, encoding='utf-8')
        self.assertEqual(result.returncode, status, result.stderr)
        self.assertFalse(list(self.folder.glob('.mux-*')))
        return result

    def test_tone_with_padding(self):
        self.source('sine=duration=1', self.mix)
        result = self.mux('24', '0', color='bt709')
        self.assertIn('padding', result.stderr)
        self.assertAlmostEqual(float(re.search(r'I: ([-\d.]+)', result.stdout)[1]), -14, delta=1)
        data = json.loads(subprocess.check_output(['ffprobe', '-v', 'error', '-of', 'json',
                        '-show_entries', 'stream=codec_name,duration,color_space', self.out]))
        video, audio = data['streams']
        self.assertEqual((video['codec_name'], audio['codec_name']), ('h264', 'aac'))
        self.assertEqual(video['color_space'], 'bt709')
        for stream in (video, audio):
            self.assertAlmostEqual(float(stream['duration']), 2, delta=.05)

    def test_silent_mix(self):
        self.source('anullsrc=d=2', self.mix)
        self.assertIn('silent', self.mux().stderr)
        self.assertGreater(self.out.stat().st_size, 0)

    def test_validation_preserves_previous_film(self):
        self.out.write_bytes(b'previous')
        self.source('sine=duration=1', self.mix)
        self.mix.write_bytes(self.mix.read_bytes()[:-1024])
        self.assertIn('cut off', self.mux(status=1).stderr)
        self.assertIn('LEMO_COLOR', self.mux(status=1, color='bad').stderr)
        self.assertIn('fps', self.mux('0', status=1).stderr)
        self.assertEqual(self.out.read_bytes(), b'previous')


if __name__ == '__main__':
    unittest.main()
