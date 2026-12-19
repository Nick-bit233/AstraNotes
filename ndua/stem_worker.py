"""Isolated TorchAudio worker. Reads a local stereo recording and local weights only."""

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import wave

import numpy as np
import torch
from torchaudio.models import hdemucs_high

NAMES = ['drums', 'bass', 'other', 'vocals']
SR = 44100


@torch.inference_mode()
def separate(source, weights, output):
    device = 'cuda' if torch.cuda.is_available() else 'cpu'
    torch.set_num_threads(min(6, os.cpu_count() or 1))
    net = hdemucs_high(sources=NAMES)
    net.load_state_dict(torch.load(weights, map_location='cpu', weights_only=True))
    net.eval().to(device)
    pcm = subprocess.check_output(
        [
            'ffmpeg',
            '-nostdin',
            '-v',
            'error',
            '-protocol_whitelist',
            'file,pipe',
            '-i',
            source,
            '-vn',
            '-ac',
            '2',
            '-ar',
            str(SR),
            '-f',
            'f32le',
            'pipe:1',
        ]
    )
    mix = torch.from_numpy(np.frombuffer(pcm, dtype='<f4').reshape(-1, 2).T.copy())
    n = mix.shape[1]
    ref = mix.mean(0)
    scale, mean = ref.std().clamp_min(1e-6), ref.mean()
    mix = (mix - mean) / scale
    # Keep time zero and the decoded frame count. Overlap-add avoids abrupt seams.
    block, overlap = SR * 8, SR
    acc = torch.zeros(4, 2, n)
    total = torch.zeros(n)
    for pos in range(0, n, block - overlap):
        size = min(block, n - pos)
        x = torch.nn.functional.pad(mix[:, pos : pos + size], (0, block - size))
        y = net(x[None].to(device))[0, :, :, :size].cpu()
        w = torch.ones(size)
        if pos:
            w[: min(size, overlap)] *= torch.linspace(0, 1, overlap)[:size]
        if pos + size < n:
            w[-overlap:] *= torch.linspace(1, 0, overlap)
        acc[:, :, pos : pos + size] += y * w
        total[pos : pos + size] += w
        if pos + size >= n:
            break
    acc = acc / total.clamp_min(1e-6) * scale + mean / 4
    if not acc.isfinite().all():
        raise ValueError('non-finite source separation')
    gain = min(1.0, 0.999 / max(1e-8, acc.abs().max().item()))
    stats = {}
    for name, data in zip(NAMES, acc):
        stereo = (data.T * gain * 32767).round().numpy().astype('<i2')
        with wave.open(str(output / (name + '.wav')), 'wb') as f:
            f.setparams((2, 2, SR, 0, 'NONE', 'NONE'))
            f.writeframes(stereo.tobytes())
        stats[name] = round(20 * math.log10(max(1e-9, data.square().mean().sqrt().item())), 2)
    residual = acc.sum(0) - (mix * scale + mean)
    print(
        json.dumps(
            dict(
                model='HDemucs High MUSDB Plus',
                device=device,
                samples=n,
                rate=SR,
                gain=gain,
                rmsDb=stats,
                residualRms=round(residual.square().mean().sqrt().item(), 7),
            )
        )
    )


if __name__ == '__main__':
    separate(*map(Path, sys.argv[1:]))
