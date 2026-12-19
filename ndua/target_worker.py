"""Offline HTDemucs inference worker. Only uses bundled local model files."""

import collections
from fractions import Fraction
import inspect
import json
import os
from pathlib import Path
import pickle
import sys
import types
import wave
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '.local/target-stems'))
import torch
from demucs.htdemucs import HTDemucs


class ModelReader(pickle.Unpickler):
    allowed = {
        ('collections', 'OrderedDict'): collections.OrderedDict,
        ('fractions', 'Fraction'): Fraction,
        ('demucs.htdemucs', 'HTDemucs'): HTDemucs,
        ('torch._utils', '_rebuild_tensor_v2'): torch._utils._rebuild_tensor_v2,
        ('torch', 'HalfStorage'): torch.HalfStorage,
    }

    def find_class(self, module, name):
        if (module, name) not in self.allowed:
            raise pickle.UnpicklingError('unexpected weight metadata')
        return self.allowed[(module, name)]


def model():
    loader = types.SimpleNamespace(Unpickler=ModelReader, __name__='model_reader')
    pack = torch.load(ROOT / '.local/htdemucs_6s.th', map_location='cpu', pickle_module=loader)
    assert pack['klass'] is HTDemucs
    kwargs = {
        k: v for k, v in pack['kwargs'].items() if k in inspect.signature(HTDemucs).parameters
    }
    net = HTDemucs(*pack['args'], **kwargs)
    net.load_state_dict(pack['state'])
    return net.eval()


@torch.inference_mode()
def export(net, path, dest):
    import subprocess

    device = next(net.parameters()).device
    sr = net.samplerate
    raw = subprocess.check_output(
        [
            'ffmpeg',
            '-nostdin',
            '-v',
            'error',
            '-protocol_whitelist',
            'file,pipe',
            '-threads',
            '1',
            '-i',
            str(path),
            '-vn',
            '-ar',
            str(sr),
            '-ac',
            '2',
            '-f',
            'f32le',
            'pipe:1',
        ]
    )
    x = torch.from_numpy(np.frombuffer(raw, '<f4').reshape(-1, 2).T.copy())
    mean = x.mean()
    scale = x.mean(0).std().clamp_min(1e-7)
    x = (x - mean) / scale
    block = int(sr * net.segment)
    n = x.shape[-1]
    total = torch.zeros(n)
    acc = torch.zeros((len(net.sources), n))
    weights = torch.minimum(torch.arange(1, block + 1), torch.arange(block, 0, -1)).float()
    for pos in range(0, n, 3 * block // 4):
        size = min(n - pos, block)
        pad = (block - size) // 2
        segment = torch.nn.functional.pad(x[:, pos : pos + size], (pad, block - size - pad))
        chunk = net(segment[None].to(device))[0].mean(1).cpu()[:, pad : pad + size]
        weight = weights[pad : pad + size]
        acc[:, pos : pos + size] += chunk * weight
        total[pos : pos + size] += weight
        if pos + size == n:
            break
    tracks = (acc / total) * scale + mean / len(net.sources)
    if not tracks.isfinite().all():
        raise ValueError('invalid samples')
    gain = min(1.0, 0.998 / max(1e-8, tracks.abs().max().item()))
    dest.mkdir(exist_ok=True, parents=True)
    report = {}
    for name, v in zip(net.sources, tracks):
        y = (v * gain * 32767).round().numpy().astype('<i2')
        with wave.open(str(dest / (name + '.wav')), 'wb') as f:
            f.setparams((1, 2, sr, 0, 'NONE', ''))
            f.writeframes(y.tobytes())
        report[name] = round(float(v.square().mean().sqrt()), 6)
    print(
        json.dumps(dict(model='htdemucs_6s', samples=n, rate=sr, rms=report, device=str(device))),
        flush=True,
    )


if __name__ == '__main__':
    torch.set_num_threads(min(5, os.cpu_count() or 1))
    network = model().to('cuda' if torch.cuda.is_available() else 'cpu')
    for i in range(1, len(sys.argv), 2):
        export(network, Path(sys.argv[i]), Path(sys.argv[i + 1]))
