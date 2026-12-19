"""Isolated offline transcription of one bounded PCM excerpt."""

import json
import os
from pathlib import Path
import sys


def main():
    local = Path(__file__).resolve().parents[1] / '.local'
    sys.path[:0] = [str(local / 'lyrics-ct2'), str(local / 'lyrics-site')]
    if os.name == 'nt':
        import ctypes
        ctypes.windll.kernel32.SetErrorMode(3)
    os.environ['CT2_USE_MKL'] = '0'
    os.environ['OMP_NUM_THREADS'] = '4'
    import numpy as np
    from faster_whisper import WhisperModel

    model, language = sys.argv[1:3]
    pcm = np.frombuffer(sys.stdin.buffer.read(), dtype='<i2').astype('float32') / 32768
    engine = WhisperModel(model, device='cpu', compute_type='int8', cpu_threads=4,
                          local_files_only=True)
    if not len(pcm) or np.max(np.abs(pcm)) < .002:
        print(json.dumps(dict(language=language or 'unknown', lines=[])))
        return
    segments, info = engine.transcribe(pcm, task='transcribe', language=language or None,
                                       beam_size=3, temperature=0, word_timestamps=True,
                                       condition_on_previous_text=False, vad_filter=False)
    rows = []
    for part in segments:
        if not part.text.strip():
            continue
        warnings = []
        if part.no_speech_prob > .6 or part.avg_logprob < -.8:
            warnings.append('人声或文字置信度低')
        if part.compression_ratio > 2.4 or len(part.words or []) > 8 * (part.end - part.start):
            warnings.append('可能有重复词或词时刻挤压')
        rows.append(dict(text=part.text.strip(), start=part.start, end=part.end,
                         warnings=warnings,
                         words=[[w.start, w.end, w.word, round(w.probability, 3)]
                                for w in part.words or []]))
    print(json.dumps(dict(language=info.language, languageProbability=round(info.language_probability, 3),
                          lines=rows), ensure_ascii=True))


if __name__ == '__main__':
    main()
