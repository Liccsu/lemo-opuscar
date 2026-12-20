#!/usr/bin/env python3
"""Native equivalent of mux.sh for hosts without a POSIX shell. Requires FFmpeg 7+."""
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile

TARGET = 'loudnorm=I=-14:TP=-1.2:LRA=11'


def note(message):
    print(f'mux.py: {message}', file=sys.stderr)


def run(*args):
    p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                       encoding='utf-8', errors='replace')
    if p.returncode:
        raise ValueError(f'{args[0]} failed: {p.stderr.strip()[-1000:]}')
    return p


def duration(path, stream):
    if not path.is_file():
        raise ValueError(f'{stream} not found: {path}')
    data = json.loads(run('ffprobe', '-v', 'error', '-select_streams', stream[0] + ':0',
                          '-show_entries', 'stream=codec_type:format=duration', '-of', 'json', path).stdout)
    if not data.get('streams'):
        raise ValueError(f'no {stream} stream in {path}')
    return float(data.get('format', {}).get('duration', 0))


def check_wav(path):
    # A WAV cut on a sample boundary can decode cleanly despite missing data.
    size = path.stat().st_size
    with path.open('rb') as f:
        header = f.read(12)
        if header[:4] != b'RIFF' or header[8:] != b'WAVE':
            return
        while len(chunk := f.read(8)) == 8:
            length = int.from_bytes(chunk[4:], 'little')
            if chunk[:4] == b'data':
                if length not in (0, 0xffffffff) and f.tell() + length > size:
                    raise ValueError(f'the WAV file {path} is cut off')
                return
            f.seek(length + (length & 1), os.SEEK_CUR)


def check_decode(log, seconds):
    # FFmpeg sometimes reports decoder errors despite a successful exit.
    errors = [line for line in log.splitlines() if line.startswith('[') and re.search(
        'error|invalid|corrupt|header missing|overread|truncat|incomplete', line, re.I)]
    # Streamed WAV uses placeholder sizes. These specific notices are benign.
    for line in errors:
        if not re.search(r'Ignoring maximum wav data size|Packet corrupt \(stream = \d+, dts = NOPTS\)'
                         r'|corrupt input packet in stream \d+', line):
            raise ValueError(f'damaged audio: {line}')
    times = re.findall(r'^out_time_us=(\d+)', log, re.M)
    decoded = int(times[-1]) / 1e6 if times else 0
    if 'Estimating duration from bitrate' not in log and seconds - decoded > max(.15, .05 * seconds):
        raise ValueError(f'only {decoded} of {seconds} s decoded, audio damaged or cut off')
    if errors:
        note(f'WAV stream header/ending notice, all {decoded} s decoded')


def normalization(audio, seconds):
    check_wav(audio)
    pre = ''
    for attempt in range(2):
        log = run('ffmpeg', '-hide_banner', '-nostats', '-progress', 'pipe:2', '-i', audio,
                  '-map', '0:a:0', '-af', pre + TARGET + ':print_format=json', '-f', 'null', '-').stderr
        check_decode(log, seconds)
        report = re.search(r'^\{\s*"input_i"[^}]+\}', log, re.M)
        if not report:
            raise ValueError('missing loudnorm measurement')
        m = json.loads(report[0])
        values = [float(m[k]) for k in ('input_i', 'input_tp', 'input_lra', 'input_thresh', 'target_offset')]
        loudness, peak, lra, threshold, offset = values
        if not attempt and loudness == -math.inf:
            note('warning: silent or very quiet audio, skipping loudness normalisation')
            return None
        if not all(map(math.isfinite, values)):
            raise ValueError('invalid loudnorm measurement')
        if loudness <= 0:
            return (f'{pre}{TARGET}:measured_I={loudness}:measured_TP={peak}:measured_LRA={lra}'
                    f':measured_thresh={threshold}:offset={offset}:linear=true')
        pre = f'volume=-{loudness + 14:.2f}dB,'
        note(f'warning: mix is clipping at {loudness} LUFS, lowering it by {loudness + 14:.2f} dB')
    raise ValueError('mix still above 0 LUFS after attenuation')


def measure(path):
    log = run('ffmpeg', '-hide_banner', '-nostats', '-i', path, '-vn', '-af',
              'ebur128=peak=true', '-f', 'null', '-').stderr
    rows = re.findall(r'^[ \t]+(I|LRA|Peak):\s+(\S+) (\S+)', log, re.M)
    levels = {key: float(value) for key, value, unit in rows}
    return levels['I'], levels['Peak'], '\n'.join(f'  {k}: {v} {unit}' for k, v, unit in rows)


def mux(video, audio, output, fps='24', grain='2'):
    for key, value in [('fps', fps), ('grain', grain)]:
        if not re.fullmatch(r'(?:[0-9]+\.?[0-9]*|\.[0-9]+)', value) or (key == 'fps' and float(value) <= 0):
            raise ValueError(f'invalid {key}: {value!r}')
    if os.environ.get('LEMO_COLOR') not in (None, '', 'bt709'):
        raise ValueError('LEMO_COLOR must be bt709 or unset')
    version = re.match(r'ffmpeg version n?(\d+)\.', run('ffmpeg', '-version').stdout)
    if version and int(version[1]) < 7:
        raise ValueError('FFmpeg 7 or newer is required')
    vd, ad = duration(video, 'video'), duration(audio, 'audio')
    norm = normalization(audio, ad)
    pad = ''
    if 0 < ad < vd - .02:
        pad = f',apad=whole_dur={vd}'
        note(f'padding short audio ({ad} s) with silence to {vd} s')
    vf = f'fps={fps}' + (f',noise=c0s={grain}:allf=t' if float(grain) else '')
    codec = ['-c:v', 'libx264', '-preset', 'slow', '-crf', '19', '-r', fps]
    if os.environ.get('LEMO_COLOR') == 'bt709':
        vf += (',scale=in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p,'
               'setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709')
        codec += ['-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709']
    else:
        vf += ',format=yuv420p'

    # Publish only after all audio retries. Keep the old film intact on any failure.
    with tempfile.TemporaryDirectory(dir=output.parent, prefix='.mux-') as tmp:
        ceiling = -1.6
        for attempt in range(4):
            dest = Path(tmp) / f"pass-{attempt % 2}{output.suffix or '.mp4'}"
            af = 'anull'
            if norm:
                af = (f'{norm},aresample=192000,alimiter=limit={10 ** (ceiling / 20):.4f}'
                      ':attack=10:release=200:level=disabled:latency=1')
            graph = '' if attempt else f'[0:v:0]{vf}[v];'
            graph += f'[1:a:0]{af},aresample=48000{pad}[a]'
            run('ffmpeg', '-y', '-loglevel', 'error', '-i', video, '-i', audio, '-filter_complex', graph,
                '-map', '0:v:0' if attempt else '[v]', '-map', '[a]', *codec, '-c:a', 'aac',
                '-b:a', '256k', '-movflags', '+faststart', '-shortest', dest)
            if not dest.stat().st_size:
                raise ValueError('empty output')
            loudness, peak, report = measure(dest)
            if not norm or peak <= -1 or attempt == 3:
                break
            ceiling = round(ceiling - peak - 1.3, 2)
            note(f'true peak {peak} dB, re-encoding audio with limiter at {ceiling} dBFS')
            video, codec = dest, ['-c:v', 'copy']
        dest.replace(output)
    print(output, report, sep='\n')
    if norm and (not -15 <= loudness <= -13 or peak > -1):
        note(f'warning: missed -14 LUFS / peak <= -1 dB, measured {loudness} LUFS / {peak} dB')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')
    if not 4 <= len(sys.argv) <= 6 or not all(sys.argv[1:4]):
        sys.exit('usage: python core/render/mux.py video.mp4 mix.wav out.mp4 [fps=24] [grain=2]')
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    try:
        mux(*(Path(p).absolute() for p in sys.argv[1:4]), *sys.argv[4:])
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, KeyError) as e:
        sys.exit(f'mux.py: {e}')
