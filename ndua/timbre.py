"""Local separation backend and time-preserving timbre isolation."""

from pathlib import Path
import json
import os
import tempfile
import subprocess
import wave
import numpy as np
from scipy import signal, ndimage
from . import stems, storage

ROOT = Path(__file__).resolve().parents[1]
WEIGHT = ROOT / '.local/htdemucs_6s.th'
SR = 16000
SIX = ('vocals', 'drums', 'bass', 'guitar', 'piano', 'other')


def available():
    return (
        WEIGHT.is_file()
        and stems.PYTHON.is_file()
        and (ROOT / '.local/target-stems/demucs/htdemucs.py').exists()
    )


def ensure(src, out):
    dest = out / 'six'
    signature = list(stems.signature(src)[:2]) + [WEIGHT.stat().st_size if WEIGHT.exists() else 0]
    index = storage.read(dest / 'index.json', {})
    if index.get('input') == signature and all((dest / (s + '.wav')).exists() for s in SIX):
        return index
    if not available():
        return None
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        env = {
            k: v
            for k, v in os.environ.items()
            if not any(
                t in k.upper()
                for t in ('SECRET', 'TOKEN', 'PASSWORD', 'API_KEY', 'PYTHONPATH', 'PYTHONHOME')
            )
        }
        env['PATH'] = os.pathsep.join(
            [
                str(stems.PYTHON.parent),
                str(stems.PYTHON.parent / 'Library/bin'),
                env.get('PATH', ''),
            ]
        )
        p = subprocess.run(
            [
                str(stems.PYTHON),
                '-B',
                str(ROOT / 'ndua/target_worker.py'),
                str((src / 'track.mp3').resolve()),
                str(Path(tmp).resolve()),
            ],
            cwd=tmp,
            env=env,
            timeout=1200,
            capture_output=True,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
        )
        if p.returncode:
            raise RuntimeError(p.stderr.decode('utf8', 'replace')[-480:])
        rec = json.loads(p.stdout.splitlines()[-1])
        rec.update(input=signature)
        dest.mkdir(parents=True, exist_ok=True)
        for s in SIX:
            path = Path(tmp) / (s + '.wav')
            with wave.open(str(path)) as f:
                assert (
                    f.getframerate() == 44100
                    and f.getnframes() == rec['samples']
                    and f.getnchannels() == 1
                )
            path.replace(dest / path.name)
        storage.write(dest / 'index.json', rec)
        return rec


def read_audio(path):
    with wave.open(str(path)) as w:
        sr = w.getframerate()
        if w.getsampwidth() != 2:
            raise ValueError('分轨须为有符号16位 PCM')
        x = (
            np.frombuffer(w.readframes(w.getnframes()), '<i2')
            .reshape(-1, w.getnchannels())
            .mean(axis=1, dtype='f4')
            / 32768.0
        )
    return signal.resample_poly(x, SR, sr).astype('f4') if sr != SR else x


def write_audio(path, x):
    path.parent.mkdir(exist_ok=True, parents=True)
    if not np.isfinite(x).all():
        raise ValueError('invalid samples')
    with wave.open(str(path), 'wb') as f:
        f.setparams((1, 2, SR, 0, 'NONE', ''))
        f.writeframes(np.rint(np.clip(x, -0.999, 0.999) * 32767).astype('<i2').tobytes())


def rms(x):
    return float(np.sqrt(np.mean(np.square(x, dtype='float64')))) if len(x) else 0.0


def normal(x, goal=0.112):
    return x * min(
        12, goal / max(rms(x), 1e-5), 0.975 / max(0.001, float(np.max(abs(x), initial=0.0)))
    )


def spectral_focus(x, example, background, hint):
    """A soft reference mask, not an onset picker. Invert with the original phase."""
    if len(x) < 1024 or len(example) < 1024:
        return x

    def st(y):
        return signal.stft(y, fs=SR, nperseg=768, noverlap=608, nfft=1024, boundary='zeros')[2]

    z = st(x)
    mag = abs(z)
    basis = abs(st(example))

    # Match smoothed spectral envelopes, allowing pitch variation between notes.
    def envelope(a):
        v = ndimage.gaussian_filter1d(np.sqrt(a + 1e-9), 3, axis=0)
        return v / (np.sqrt((v * v).sum(axis=0, keepdims=True)) + 1e-7)

    pos = envelope(basis)
    e = envelope(mag)
    bg = envelope(abs(st(background))) if len(background) >= 1024 else None

    def affinity(q):
        atoms = q[:, :: max(1, q.shape[1] // 40)]
        return np.max(np.einsum('ij,ik->jk', atoms, e, optimize=False), axis=0)

    simil = affinity(pos)
    neg = affinity(bg) if bg is not None else 0.6
    confidence = 0.4 + 0.6 / (1 + np.exp(np.clip(14 * (neg - simil), -30, 30)))
    profile = ndimage.gaussian_filter1d(np.mean(pos, axis=1), 6)
    bg_profile = ndimage.gaussian_filter1d(np.mean(bg, axis=1), 6) if bg is not None else 0.02
    color = 0.24 + 0.76 * profile**2 / (profile**2 + 0.65 * bg_profile**2 + 1e-7)
    freq = np.maximum(20, np.fft.rfftfreq(1024, 1 / SR))
    lo = max(20, hint['low'])
    hi = max(lo + 1, hint['high'])
    band = 1 / np.sqrt((1 + (lo / freq) ** 5) * (1 + (freq / hi) ** 5))
    steady = ndimage.median_filter(mag, (1, 11))
    transient = ndimage.median_filter(mag, (13, 1))
    harm = steady**2 / (steady**2 + transient**2 + 1e-12)
    kind = hint['character']
    texture = 0.28 + 0.72 * (harm if kind == 'tonal' else 1 - harm) if kind != 'both' else 1.0
    mask = (0.035 + 0.965 * band[:, None]) * color[:, None] * texture * confidence[None, :]
    mask = ndimage.gaussian_filter(mask.astype('f4'), (0.8, 0.65))
    y = signal.istft(z * mask, fs=SR, nperseg=768, noverlap=608, nfft=1024, boundary=True)[1][
        : len(x)
    ]
    return y.astype('f4')


def options(src, dest, spans, grid):
    """Build candidates on demand from an instrument request, preserving the track clock."""
    cache = {}
    try:
        six = (
            ensure(src, dest)
            if any(s['source'] in ('guitar', 'piano', 'other') or s.get('focus') for s in spans)
            else None
        )
        err = ''
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as e:
        six = None
        err = str(e)[-240:]

    def load(n, deep=False):
        key = (n, deep)
        if key not in cache:
            path = (dest / 'six' if deep else src / 'stems') / (n + '.wav')
            cache[key] = read_audio(path)
        return cache[key]

    total = len(load('vocals'))
    if six and abs(round(six['samples'] * SR / six['rate']) - total) > 1:
        raise ValueError('六轨和四轨时间轴不符')
    output = []

    def locate(v):
        return max(0, min(total, round(v * SR)))

    for i, s in enumerate(spans):
        target = s['source']
        first = s['stem']
        lo, hi = locate(s['start']), locate(s['end'])
        if hi <= lo:
            raise ValueError('采音声部超出录音')
        x = load(first)
        a = x[lo:hi]
        desc = 'HDemucs / ' + first
        tracks = [(desc, a)]
        if six:
            chosen = load(target, True)
            tracks.append(('HTDemucs / ' + target, chosen[lo:hi]))
        else:
            chosen = x
        hint = s.get('focus')
        if hint or not six and target in ('piano', 'guitar'):
            hint = hint or dict(example=s['bar'], low=70, high=7400, character='tonal')
            seed = grid[hint['example'] - 1]
            b = locate(seed['start'])
            c = locate(seed['start'] + seed['seconds'])
            # Lead synth is sometimes split between "other" and "vocals".
            if target == 'other':
                chosen = x + load('vocals')
                title = 'other + vocals'
            elif six and rms(chosen[b:c]) >= max(0.0015, 0.11 * rms(x[b:c])):
                title = 'HT / ' + target
            else:
                chosen = x
                title = 'HD / ' + first
            neighbors = [r for r in spans if r['name'] != s['name'] and r['stem'] == first]
            clips = [
                chosen[locate(r['start']) : locate(min(r['end'], r['start'] + 0.65))]
                for r in neighbors[:6]
            ]
            background = np.concatenate(clips) if clips else chosen[max(0, b - SR) : b]
            left = max(0, lo - SR // 5)
            right = min(total, hi + SR // 5)
            y = spectral_focus(chosen[left:right], chosen[b:c], background, hint)[
                lo - left : hi - left
            ]
            tracks.append(('音色掩膜 / ' + title, y))
        info = []
        for j, (label, sig) in enumerate(tracks):
            filename = f'candidates/{i+1:03}-{j}.wav'
            write_audio(dest / filename, normal(sig))
            info.append(dict(method=label, path=filename, rms=round(rms(sig), 7)))
        output.append(dict(startSample=lo, endSample=hi, choices=info))
    meta = dict(six=six or None, fallback=err, samples=total, rate=SR, tracks=output)
    storage.write(dest / 'separation.json', meta)
    return meta


def assemble(dest, meta, spans, choices):
    out = np.zeros(meta['samples'], dtype='f4')
    for row, index in zip(meta['tracks'], choices, strict=True):
        a, b = row['startSample'], row['endSample']
        y = read_audio(dest / row['choices'][index]['path'])
        assert len(y) == b - a
        fade = min(40, len(y) // 2)
        if fade:
            y[:fade] *= np.linspace(0, 1, fade)
            y[-fade:] *= np.linspace(1, 0, fade)
        out[a:b] = y
    return out


def original(src, spans):
    # Use the same sample clock, gain and 16-bit rounding as the control arm.
    cache = {}
    y = None
    for item in spans:
        name = item['stem']
        if name not in stems.STEMS:
            raise ValueError('未知原分轨')
        if name not in cache:
            cache[name] = read_audio(src / 'stems' / (name + '.wav'))
        if y is None:
            y = np.zeros_like(cache[name])
        a = max(0, round(item['start'] * SR))
        b = min(len(y), round(item['end'] * SR))
        if b <= a:
            raise ValueError('采音区间超出录音')
        z = normal(cache[name][a:b])
        cut = np.rint(np.clip(z, -0.999, 0.999) * 32767).astype('f4') / 32768
        fade = min(len(cut) // 2, 40)
        if fade:
            cut[:fade] *= np.linspace(0, 1, fade)
            cut[-fade:] *= np.linspace(1, 0, fade)
        y[a:b] = cut
    return y
