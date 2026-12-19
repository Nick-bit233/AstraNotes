"""Project-local stem rendering and time-aligned observations, independent of scores."""

from pathlib import Path
import tempfile
import base64
import io
import os
import threading
import sys
import json
import subprocess
import wave
import numpy as np

from . import media, perception, storage, turns

STEMS = ('vocals', 'drums', 'bass', 'other')
ROOT = Path(__file__).resolve().parents[1]
WEIGHTS = Path(os.getenv('NDUA_DEMUCS_WEIGHTS', ROOT / '.local/hdemucs_high_trained.pt'))
DEFAULT = Path('C:/ProgramData/anaconda3/envs/RLPlayground/python.exe')
PYTHON = Path(os.getenv('NDUA_STEM_PYTHON', DEFAULT if DEFAULT.is_file() else sys.executable))
gate = threading.Lock()


def available():
    return PYTHON.is_file() and WEIGHTS.is_file()


def signature(folder):
    p = (folder / 'track.mp3').stat()
    return [p.st_size, p.st_mtime_ns, 'hdemucs-v1']


def ready(folder):
    d = folder / 'stems'
    index = storage.read(d / 'index.json', {})
    return bool(
        index
        and index.get('source') == signature(folder)
        and all((d / (s + '.wav')).is_file() for s in STEMS)
        and (d / 'features.npz').is_file()
    )


def ensure(folder):
    folder = folder.resolve()
    with gate:
        turns.check()
        d = folder / 'stems'
        if ready(folder):
            return storage.read(d / 'index.json')
        if not available():
            raise ValueError('未安装分轨环境或权重，请检查 NDUA_STEM_PYTHON 和 NDUA_DEMUCS_WEIGHTS')
        before = signature(folder)
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            work = Path(tmp)
            env = {
                k: v
                for k, v in os.environ.items()
                if not any(
                    w in k.upper()
                    for w in ('TOKEN', 'PASSWORD', 'API_KEY', 'SECRET', 'PYTHONPATH', 'PYTHONHOME')
                )
            }
            env['PATH'] = os.pathsep.join(
                [str(PYTHON.parent), str(PYTHON.parent / 'Library/bin'), env.get('PATH', '')]
            )
            proc = turns.run(
                [
                    str(PYTHON),
                    '-B',
                    ROOT / 'ndua/stem_worker.py',
                    folder / 'track.mp3',
                    WEIGHTS.resolve(),
                    work,
                ],
                cwd=work,
                env=env,
                capture_output=True,
                timeout=1200,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            if proc.returncode:
                raise ValueError(
                    'HDemucs 分轨失败 ' + proc.stderr.decode('utf8', 'replace').strip()[-400:]
                )
            index = json.loads(proc.stdout.splitlines()[-1])
            index['source'] = before
            features = {}
            for name in STEMS:
                turns.check()
                path = work / (name + '.wav')
                with wave.open(str(path), 'rb') as f:
                    if f.getnframes() != index['samples'] or f.getframerate() != index['rate']:
                        raise ValueError('分轨不齐')
                    stereo = np.frombuffer(f.readframes(f.getnframes()), dtype='<i2').reshape(-1, 2)
                y = media.signal.resample_poly(
                    stereo.mean(axis=1, dtype=np.float32) / 32768, 160, 441
                )
                try:
                    flux, env = media.features(y)
                except ValueError:
                    flux = env = np.zeros(len(y) // (media.SR // media.FPS) + 1)
                features[name] = np.stack([flux, env]).astype('f4')
            np.savez(work / 'features.npz', **features)
            if signature(folder) != before:
                raise ValueError('分轨期间音源已变更')
            d.mkdir(exist_ok=True)
            for path in work.iterdir():
                path.replace(d / path.name)
            storage.write(d / 'index.json', index)
            return index


def track(folder, name):
    if name not in STEMS or not ready(folder):
        raise ValueError('未找到所选分轨')
    return folder / 'stems' / (name + '.wav')


def profile(folder, start, end, step):
    """Each column is measured independently. Do not quantize the score or recommend notes."""
    with np.load(folder / 'stems/features.npz', allow_pickle=False) as z:
        res = {}
        instants = np.arange(start, end, step)
        for name in STEMS:
            onset, level = z[name]
            points = []
            for t in instants:
                i, j = int(t * media.FPS), int(min(end, t + step) * media.FPS)
                v = level[i:j]
                points.append(str(min(9, round(float(v.mean()) * 9))) if len(v) else '0')
            res[name] = ''.join(points)
        return dict(
            start=round(start, 5),
            secondsPerCell=round(step, 6),
            energyByStem=res,
            guide='0..9 relative RMS per stem per cell. Other includes instruments and separation bleed. No score inferred.',
        )


def excerpt(folder, name, start, end, audio):
    path = track(folder, name)
    if not audio:
        return (
            dict(
                profile(folder, start, end, max(0.05, (end - start) / 128)),
                stem=name,
                window=[start, end],
            ),
            [],
            None,
        )
    # These are known stereo PCM exports. Generic probing can misidentify bass PCM as AAC.
    with wave.open(str(path), 'rb') as f:
        i = min(f.getnframes() - 1, round(start * f.getframerate()))
        f.setpos(i)
        data = f.readframes(max(1, round(end * f.getframerate()) - i))
    mono = np.frombuffer(data, dtype='<i2').reshape(-1, 2).mean(axis=1, dtype=np.float32)
    resampled = media.signal.resample_poly(mono, 160, 441).clip(-32768, 32767).astype('<i2')
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as out:
        out.setparams((1, 2, 16000, 0, 'NONE', 'NONE'))
        out.writeframes(resampled.tobytes())
    pcm = 'data:audio/wav;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')
    detail = profile(folder, start, end, max(0.05, (end - start) / 128))
    detail.update(stem=name, window=[start, end])
    return (
        detail,
        [perception.spectrum(pcm, start, 'HDemucs ' + name)] if audio else [],
        pcm if audio else None,
    )
