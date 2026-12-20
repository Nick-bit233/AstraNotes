"""Local conversion, onset features and constant-tempo grid estimation."""
import json
import shutil
import subprocess

import numpy as np
from scipy import signal

SR = 16000
FPS = 200
MAX_TIME = 600


def ff(*args, timeout=120):
    # Restrict import to standalone local media files.
    if not shutil.which('ffmpeg'):
        raise ValueError('找不到 FFmpeg。请在桌面版「检查安装与依赖」中选择它的目录，或将其添加到系统 PATH。')
    p = subprocess.run(['ffmpeg', '-nostdin', '-v', 'error', '-y', '-protocol_whitelist', 'file,pipe',
                        *map(str, args)], capture_output=True, timeout=timeout)
    if p.returncode:
        raise ValueError('FFmpeg 处理失败，请确认文件可播放并包含对应的音轨或画面')
    return p.stdout


# Refuse playlist/concat demuxers that could point at other local files.
FORMATS = 'mp3,wav,flac,ogg,aac,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,mpeg,mpegts,asf,aiff,wv,ape,ac3,amr'


def convert(folder, music, bga):
    raw = folder/'input.audio'
    music.save(raw)
    try:
        ff('-format_whitelist',FORMATS,'-i',raw, '-t', MAX_TIME+1, '-map','0:a:0','-vn','-ac',2,'-ar',44100,
           '-b:a','224k','-map_metadata','-1',folder/'track.mp3')
    finally:
        raw.unlink(missing_ok=True)
    if bga:
        raw = folder/'input.video'
        bga.save(raw)
        try:
            ff('-format_whitelist',FORMATS,'-i',raw, '-t', MAX_TIME, '-map','0:v:0','-an', '-map_metadata','-1',
               '-vf', "scale=w='min(1280,iw)':h='min(720,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2,setsar=1,fps=30",
               '-c:v','libx264','-preset','veryfast','-crf',20,'-pix_fmt','yuv420p',
               '-movflags','+faststart',folder/'pv.mp4',timeout=360)
        finally:
            raw.unlink(missing_ok=True)


def features(samples):
    # Positive log spectral flux, in batches so long songs don't allocate a full STFT.
    frames = np.lib.stride_tricks.sliding_window_view(np.pad(samples, 256),512)[::SR//FPS]
    window = np.hanning(512).astype(np.float32)
    flux, energy = [], []
    prev = np.zeros((1,257))
    for i in range(0, len(frames), 2000):
        buf = frames[i:i+2000]
        spec = np.log1p(8*np.abs(np.fft.rfft(buf*window)))
        delta = np.maximum(0, np.diff(spec, axis=0, prepend=prev))
        flux.append(delta.mean(axis=1) + .23*delta[:,:7].mean(axis=1))
        energy.append(np.sqrt(np.mean(buf**2,axis=1)))
        prev = spec[-1:]
    flux = np.concatenate(flux)
    env = np.concatenate(energy)
    if env.max() < .0005:
        raise ValueError('未检测到足够音量，请更换音源')
    onset = np.maximum(0, flux - .82*signal.convolve(flux,np.ones(17)/17,mode='same'))
    return np.clip(onset/max(1e-6,np.percentile(onset,99.5)),0,1), env/env.max()


def phase(onset, tempo):
    period = FPS*60/tempo
    peaks = signal.find_peaks(onset, height=.11, distance=9)[0]
    if not len(peaks):
        return 0.0
    slots = np.rint((peaks/period % 1)*128).astype(int) % 128
    hist = np.bincount(slots, weights=onset[peaks], minlength=128)
    votes = sum(np.roll(hist,k)*(5-abs(k)) for k in range(-4,5))
    offset = np.argmax(votes)*period/128
    start = peaks[0]
    beat = offset + round((start-offset)/period)*period
    if beat < -FPS*.035:
        beat += period
    return round(max(0, beat/FPS), 4)


def tempo_grid(onset):
    x = onset - onset.mean()
    corr = signal.correlate(x,x,mode='full',method='fft')[len(x)-1:]
    corr /= max(1e-7,corr[0])
    bpms = np.arange(75.,210.01,.05)
    periods = 60*FPS/bpms
    score = np.zeros_like(bpms)
    for harmonic in range(1,10):
        score += np.interp(periods*harmonic, np.arange(len(corr)),corr,right=0)/harmonic**.65
    score *= 1-.20*((bpms-132)/82)**2
    candidates = signal.find_peaks(score,distance=80)[0]
    best = sorted(set(candidates.tolist()+[int(score.argmax())]), key=lambda i:-score[i])[:4]
    def snap(val):
        return round(float(val)) if abs(val-round(val))<.13 else round(float(val),2)
    alternatives = [snap(bpms[k]) for k in best] if score.max()>.08 else [120]
    bpm = alternatives[0]
    return bpm, phase(onset,bpm), alternatives, round(float(np.clip(score.max()/2.3,0,1)),2)


def analyze(folder):
    pcm = ff('-i',folder/'track.mp3','-vn','-ar',SR,'-ac',1,'-f','f32le','pipe:1')
    samples = np.frombuffer(pcm,dtype='<f4')
    duration = len(samples)/SR
    if not 3 <= duration <= MAX_TIME+.05:
        raise ValueError('音频长度须在 3 秒至 10 分钟之间')
    onset, env = features(samples)
    bpm, first, candidates, confidence = tempo_grid(onset)
    waveform = np.array([np.max(np.abs(s)) for s in np.array_split(samples,1400)])
    cuts = []
    if (folder/'pv.mp4').exists():
        ff('-i',folder/'pv.mp4','-frames:v',1,'-vf','scale=400:-2',folder/'bg.jpg')
        buf = ff('-i',folder/'pv.mp4','-vf','fps=6,scale=32:18,format=gray','-f','rawvideo','pipe:1')
        frames = np.frombuffer(buf,dtype=np.uint8).reshape((-1,576)).astype(float)
        if len(frames)>2:
            diff = np.abs(np.diff(frames,axis=0)).mean(axis=1)
            cuts = [round((i+1)/6,2) for i in signal.find_peaks(diff,height=max(12,diff.mean()+diff.std()*2),distance=3)[0] if (i+1)/6 < duration]
    np.savez(folder/'features.npz',onset=onset,env=env)
    meta = dict(duration=round(duration,4), bpm=bpm, first=first, candidates=candidates,
                confidence=confidence, bga=(folder/'pv.mp4').exists(), cuts=cuts,
                waveform=(waveform/waveform.max()*100).round().astype(int).tolist())
    (folder/'analysis.json').write_text(json.dumps(meta),encoding='utf8')
    return meta


def grid(folder, meta, bpm, first):
    with np.load(folder/'features.npz') as data:
        onset, env = data['onset'], data['env']
    width = 15/bpm
    times = np.arange(first,meta['duration']-.045,width)
    if not len(times):
        raise ValueError('首拍超出音频范围')
    ticks = []
    radius = int(min(.052,width*.48)*FPS)
    for t in times:
        i = round(t*FPS)
        peak = onset[max(0,i-radius):i+radius+1].max(initial=0)
        power = env[i:i+round(width*FPS)].mean()
        ticks.append((round(float(peak),3),round(float(power),3)))
    cuts = {round((t-first)/width) for t in meta['cuts']}
    return ticks, cuts
