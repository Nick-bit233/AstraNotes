"""Time-registered waveform and log-frequency displays. No predicted event overlay."""

import io
import os
import math
import numpy as np
from scipy.signal import stft
from PIL import Image, ImageDraw, ImageFont

SR = 16000


def face(size, bold=False):
    for path in (
        os.environ.get('NDUA_MONO_FONT'),
        'consolab.ttf' if bold else 'consola.ttf',
        'DejaVuSansMono-Bold.ttf' if bold else 'DejaVuSansMono.ttf',
    ):
        if path:
            try:
                return ImageFont.truetype(path, size)
            except OSError:
                pass
    return ImageFont.load_default()


def rgb(x):
    cuts = np.array([0, 0.16, 0.34, 0.52, 0.7, 0.86, 1])
    colors = np.array(
        [
            [9, 16, 31],
            [26, 37, 72],
            [68, 57, 125],
            [155, 61, 112],
            [231, 105, 66],
            [255, 184, 72],
            [255, 247, 189],
        ]
    )
    return np.stack([np.interp(x, cuts, c) for c in colors.T], axis=2).astype('uint8')


def bank(x, width, height=198):
    # Frame zero is centred at sample zero, no artificial onset offsets.
    f, t, Z = stft(x, fs=SR, window='hann', nperseg=640, noverlap=592, nfft=1024, boundary='zeros')
    mag = np.abs(Z)
    freq = np.geomspace(7800, 80, height)
    u = freq / f[1]
    idx = u.astype(int)
    alpha = (u - idx)[:, None]
    q = np.arange(width) / width * len(x) / 48
    l = q.astype(int)
    a = (1 - alpha) * mag[idx] + alpha * mag[idx + 1]
    v = (1 - (q - l)) * a[:, l] + (q - l) * a[:, np.minimum(l + 1, a.shape[1] - 1)]
    return rgb(np.clip((20 * np.log10(v + 1e-7) + 77) / 59, 0, 1))


def chart(
    x, start, end, pts, spectral=True, scale=1, markcolor='#27f7d8', *, origin, seconds, beats=4
):
    A = origin
    BAR = seconds
    steps = max(1, round(beats * 4))
    unit = 384 * scale
    count = end - start + 1
    wid = count * unit
    samples = x[round((start - A) * BAR * SR) : round((end - A + 1) * BAR * SR)]
    if len(samples) < 1024:
        samples = np.pad(samples, (0, 1024 - len(samples)))
    left = 55
    H = 198
    h = 162 + (H if spectral else 0)
    img = Image.new('RGB', (left + wid + 12, h), '#0b1726')
    small = face(15)
    big = face(20, True)
    draw = ImageDraw.Draw(img)
    y0 = 147
    if spectral:
        img.paste(Image.fromarray(bank(samples, wid, H)), (left, y0))
        for hz in [100, 250, 500, 1000, 2000, 4000, 7000]:
            y = y0 + round((H - 1) * np.log(7800 / hz) / np.log(7800 / 80))
            draw.text((left - 6, y), str(hz), anchor='rm', font=small, fill='#c3d5ed')
    draw.text((left - 6, 20), 'bar', font=small, anchor='rm', fill='#aabcd2')
    draw.text((left - 6, 49), '1/16', font=small, anchor='rm', fill='#aabcd2')
    draw.text((left - 6, 100), 'amp', font=small, anchor='rm', fill='#aabcd2')
    draw.rectangle((left, 64, left + wid, 139), fill='#152941')
    edges = np.floor(np.arange(wid + 1) * len(samples) / wid).astype(int)
    low = np.minimum.reduceat(samples, edges[:-1])
    high = np.maximum.reduceat(samples, edges[:-1])
    gain = 34 / max(0.08, np.quantile(np.abs(samples), 0.997))
    low = np.clip(low * gain, -36, 36)
    high = np.clip(high * gain, -36, 36)
    for i in range(wid):
        draw.line((left + i, 101 - high[i], left + i, 101 - low[i]), fill='#f6dfa4')
    for m in range(count):
        x0 = left + m * unit
        draw.text((x0 + 5, 8), f'M{start+m}', font=big, fill='#f5fdff')
        for j in range(steps):
            xx = x0 + j * unit // steps
            c = '#ffffff' if j % 4 == 0 else '#b3c9e3' if j % 2 == 0 else '#70879f'
            if not j % max(1, math.ceil(steps / 20)):
                draw.text((xx, 49), str(j), font=small, anchor='mm', fill=c)
            draw.line(
                (xx, 61, xx, h - 11),
                fill=('#c3daf6' if j == 0 else '#698198' if j % 4 == 0 else '#334663'),
                width=2 if j == 0 else 1,
            )
            if j % 4 == 0:
                draw.line((xx + 1, 60, xx + unit * 4 // steps - 3, 60), fill='#7d90a6')
    for t in pts:
        local = t / BAR - (start - A)
        if not -1e-7 <= local < count - 1e-7:
            continue
        xx = left + round(local * unit)
        draw.line((xx, 62, xx, h - 5), fill=markcolor, width=3)
        draw.polygon([(xx - 6, 57), (xx + 6, 57), (xx, 67)], fill=markcolor)
    return img


def page(images):
    canvas = Image.new(
        'RGB', (max(x.width for x in images), sum(x.height for x in images)), '#0b1726'
    )
    offset = 0
    for im in images:
        canvas.paste(im, (0, offset))
        offset += im.height
    buf = io.BytesIO()
    canvas.convert('P', palette=Image.Palette.ADAPTIVE, colors=160, dither=Image.Dither.NONE).save(
        buf, 'PNG'
    )
    return buf.getvalue()
