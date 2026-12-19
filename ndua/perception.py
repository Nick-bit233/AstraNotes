"""Observations in the song's clock. No choice of hits, positions or patterns."""

import base64
import io
import wave
import numpy as np
from PIL import Image, ImageDraw
from scipy import signal
from . import media


def data_png(im):
    buf = io.BytesIO()
    im.save(buf, 'PNG', compress_level=2)
    return 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def wav(folder, start, duration):
    return wav_file(folder / 'track.mp3', start, duration)


def wav_file(path, start, duration):
    pcm = media.ff(
        '-ss',
        f'{start:.6f}',
        '-i',
        path,
        '-t',
        f'{duration:.6f}',
        '-vn',
        '-ac',
        1,
        '-ar',
        '16000',
        '-f',
        's16le',
        'pipe:1',
    )
    with io.BytesIO() as buf:
        with wave.open(buf, 'wb') as track:
            track.setnchannels(1)
            track.setsampwidth(2)
            track.setframerate(16000)
            track.writeframes(pcm)
        return 'data:audio/wav;base64,' + base64.b64encode(buf.getvalue()).decode('ascii')


def sheet(pairs, width, height, cols):
    image = Image.new(
        'RGB', (width * cols, (height + 21) * ((len(pairs) + cols - 1) // cols)), '#12141b'
    )
    draw = ImageDraw.Draw(image)
    for i, (t, im) in enumerate(pairs):
        x = i % cols * width
        y = i // cols * (height + 21)
        image.paste(im.resize((width, height), Image.Resampling.LANCZOS), (x, y))
        draw.text((x + 5, y + height + 3), f'{t:.3f} s', fill='#e3fdbd')
    return data_png(image)


def bga(folder, start, duration, count=18):
    if not (folder / 'pv.mp4').is_file():
        return []
    step = duration / count
    data = media.ff(
        '-ss',
        f'{start:.6f}',
        '-i',
        folder / 'pv.mp4',
        '-an',
        '-t',
        f'{duration:.6f}',
        '-vf',
        f'fps={count}/{duration},scale=288:162:force_original_aspect_ratio=decrease,pad=288:162:(ow-iw)/2:(oh-ih)/2',
        '-frames:v',
        count,
        '-pix_fmt',
        'rgb24',
        '-f',
        'rawvideo',
        'pipe:1',
    )
    frames = np.frombuffer(data, dtype=np.uint8).reshape(-1, 162, 288, 3)
    if not len(frames):
        return []
    return [
        sheet(
            [(start + (i + 0.5) * step, Image.fromarray(frame)) for i, frame in enumerate(frames)],
            288,
            162,
            4 if count >= 16 else 3,
        )
    ]


def analyze(folder):
    """Supplement the existing onset series with band energy and coarse pitch classes."""
    dest = folder / 'bands.npz'
    if dest.exists():
        return
    pcm = np.frombuffer(
        media.ff(
            '-i', folder / 'track.mp3', '-vn', '-ar', media.SR, '-ac', 1, '-f', 'f32le', 'pipe:1'
        ),
        dtype='<f4',
    )
    chunks = np.lib.stride_tricks.sliding_window_view(np.pad(pcm, 1024), 2048)[::160]
    freqs = np.fft.rfftfreq(2048, 1 / media.SR)
    masks = [(freqs >= lo) & (freqs < hi) for lo, hi in [(32, 155), (155, 2400), (2400, 8000)]]
    notes = np.rint(69 + 12 * np.log2(np.maximum(freqs, 1) / 440)).astype(int) % 12
    masks.extend((freqs >= 110) & (freqs < 1400) & (notes == i) for i in range(12))
    bands = []
    for i in range(0, len(chunks), 1000):
        spec = np.abs(np.fft.rfft(chunks[i : i + 1000] * np.hanning(2048))) ** 2
        bands.append(np.column_stack([np.sqrt(spec[:, m].mean(axis=1)) for m in masks]))
    allbands = np.vstack(bands)
    allbands = np.clip(
        100 * allbands / np.maximum(1e-8, np.percentile(allbands, 99.5, axis=0)), 0, 100
    )
    np.savez(dest, levels=allbands.astype('uint8'))


def listen(
    folder,
    meta,
    start=0,
    end=None,
    bpm=None,
    first=None,
    *,
    overview=False,
    native_audio=False,
    images=True,
):
    end = min(float(end if end is not None else meta['duration']), meta['duration'])
    start = float(start)
    if not 0 <= start < end:
        raise ValueError('请求的音视频范围越界')
    analyze(folder)
    with np.load(folder / 'features.npz') as z:
        onset, env = z['onset'], z['env']
    with np.load(folder / 'bands.npz') as z:
        levels = z['levels']
    names = 'C C# D D# E F F# G G# A A# B'.split()
    stride = 60 * 4 / float(bpm or meta['bpm'])
    origin = float(meta['first'] if first is None else first)
    if not 0.2 < stride <= 12 or not 0 <= origin < meta['duration']:
        raise ValueError('参考时间网格无效')
    # Bar numbers are guides; expose transients in seconds as well, without snapping.
    obs = {
        'duration': meta['duration'],
        'estimatedBpm': meta['bpm'],
        'bpmAlternatives': meta['candidates'],
        'estimatedFirst': meta['first'],
        'gridFirst': origin,
        'secondsPerReferenceBar': round(stride, 7),
        'window': [start, end],
        'cuts': [float(t) for t in meta['cuts'] if start <= t < end],
        'guide': 'Each row: reference 4/4 bar, start seconds, loudness, bass/mid/high relative energy (0..100), two dominant chroma bins (approximate, not melody), 16 onset digits (0..9). Independent of Simai subdivisions.',
        'bars': [],
    }
    for i, t in enumerate(np.arange(origin, meta['duration'], stride)):
        if t + stride <= start or t >= end:
            continue
        seg = levels[int(t * 100) : int((t + stride) * 100)]
        if not len(seg):
            continue
        mean = seg.mean(axis=0)
        peaks = np.argsort(-mean[3:])[:2]
        raw = []
        for j in range(16):
            k = round((t + stride * j / 16) * media.FPS)
            radius = max(1, round(stride / 32 * media.FPS))
            if k >= len(onset):
                break
            raw.append(str(round(float(onset[max(0, k - radius) : k + radius].max(initial=0)) * 9)))
        vol = round(float(env[int(t * media.FPS) : int((t + stride) * media.FPS)].mean()) * 100)
        obs['bars'].append(
            [
                i + 1,
                round(float(t), 4),
                vol,
                *map(int, mean[:3]),
                '/'.join(names[k] for k in peaks) if vol else '',
                ''.join(raw),
            ]
        )
    if not overview:
        lo = int(start * media.FPS)
        seq = onset[lo : int(end * media.FPS)]
        hits = signal.find_peaks(seq, distance=10, height=0.18)[0]
        obs['transientsGuide'] = (
            'Local peaks [absolute seconds, onset 0..100, bass, mid, high]. Some peaks may be noisy.'
        )
        obs['transients'] = [
            [
                round((lo + int(k)) / media.FPS, 3),
                round(float(seq[k]) * 100),
                *map(int, levels[min((lo + int(k)) // 2, len(levels) - 1), :3]),
            ]
            for k in hits
        ]
    pics = bga(folder, start, end - start, 24 if overview else 9) if images else []
    sound = wav(folder, start, end - start) if native_audio and end - start <= 150 else None
    obs['attachments'] = {
        'bgaContactSheet': bool(pics),
        'audioWindow': obs['window'] if sound else None,
    }
    return obs, pics, sound


def spectrum(audio, start, title):
    """A time-aligned view of the supplied WAV for image-only providers."""
    buf = io.BytesIO(base64.b64decode(audio.split(',', 1)[1]))
    with wave.open(buf, 'rb') as wav_in:
        sr = wav_in.getframerate()
        pcm = (
            np.frombuffer(wav_in.readframes(wav_in.getnframes()), dtype='<i2').astype('f4') / 32768
        )
    if not len(pcm):
        raise ValueError('无法读取待分析的音频片段')
    width, height = 1200, 266
    delta = len(pcm) / sr
    times = np.rint(np.arange(width) * len(pcm) / width).astype(int)
    win = np.lib.stride_tricks.sliding_window_view(np.pad(pcm, 512), 1024)[times]
    power = np.abs(np.fft.rfft(win * np.hanning(1024), axis=1))
    bins = np.geomspace(45, min(sr / 2, 7500), height)[::-1] * 1024 / sr
    lo = bins.astype(int)
    mag = power[:, lo] * (1 - (bins - lo)) + power[:, lo + 1] * (bins - lo)
    db = 20 * np.log10(np.maximum(mag, 1e-6) / max(float(power.max()), 1e-5))
    levels = np.clip((db + 65) / 65, 0, 1).T
    colors = np.array([[13, 17, 33], [32, 44, 89], [40, 130, 153], [219, 199, 86], [255, 245, 219]])
    pixels = np.stack(
        [np.interp(levels, np.linspace(0, 1, len(colors)), c) for c in colors.T], axis=2
    )
    sheet_im = Image.new('RGB', (width + 92, height + 88), '#131820')
    sheet_im.paste(Image.fromarray(pixels.astype('uint8')), (62, 30))
    d = ImageDraw.Draw(sheet_im)
    d.text(
        (62, 7),
        f'{title}    {start:.3f} - {start+delta:.3f} s    log frequency / dB, brighter = stronger',
        fill='#edf6fe',
    )
    for hz in (50, 100, 200, 400, 800, 1600, 3200, 6400):
        y = 30 + int(np.argmin(abs(bins - hz * 1024 / sr)))
        d.text((4, y - 7), str(hz) + 'Hz', fill='#bcc7dc')
    for i in range(11):
        x = 62 + round(width * i / 10)
        d.line((x, 30 + height, x, 37 + height), fill='#95a4bb')
        d.text((x - 17, 39 + height), f'{start+delta*i/10:.3f}', fill='#eaf3ff')
    for i in range(width):
        t = pcm[int(i * len(pcm) / width) : int((i + 1) * len(pcm) / width)]
        h = round(float(np.max(np.abs(t), initial=0)) * 14)
        d.line((i + 62, height + 68 - h, i + 62, height + 68 + h), fill='#b5f897')
    return data_png(sheet_im)


def video_frames(path, start, end):
    """Sample an already rendered zero-origin movie on its absolute clock."""
    count = min(12, max(1, round(30 * (end - start))))
    pairs = []
    for i in range(count):
        t = (i + 0.5) * (end - start) / count + start
        pixels = media.ff(
            '-ss',
            str(t),
            '-i',
            path,
            '-frames:v',
            1,
            '-vf',
            'scale=360:360',
            '-f',
            'rawvideo',
            '-pix_fmt',
            'rgb24',
            'pipe:1',
        )
        if len(pixels) == 360 * 360 * 3:
            pairs.append((t, Image.frombytes('RGB', (360, 360), pixels)))
    return [sheet(pairs, 360, 360, 4)] if pairs else []
