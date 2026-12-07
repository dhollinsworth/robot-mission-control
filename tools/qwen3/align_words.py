"""Known-transcript Whisper attention/DTW alignment, not estimated word pacing.

This intermediate tool uses faster-whisper 1.2.1 and CTranslate2 on CPU. It
does not generate speech or publish files. Model confidence is recorded but
is not a guarantee of pronunciation or perceptual quality.
"""
from __future__ import annotations

import argparse
import json
import hashlib
from pathlib import Path
import subprocess
import time

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import pad_or_trim
from faster_whisper.tokenizer import Tokenizer

BASE = Path(__file__).resolve().parent
WORK = BASE
REPO = BASE.parents[1]


def decode_audio(path, sampling_rate=16000):
    result = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(path), '-f', 'f32le',
                             '-ac', '1', '-ar', str(sampling_rate), 'pipe:1'],
                            capture_output=True, check=True)
    return np.frombuffer(result.stdout, dtype='<f4').copy()


def load_model():
    return WhisperModel('base.en', device='cpu', compute_type='int8', cpu_threads=6,
                        download_root=str(BASE / '.models' / 'whisper'))


def align(model, signal, text, offset=0.0):
    """Align an exact known transcript to up to 30 seconds of 16 kHz audio."""
    duration = len(signal) / 16000
    if not 0 < duration <= 30:
        raise ValueError(f'Alignment window must be 0..30 seconds; got {duration}')
    tokenizer = Tokenizer(model.hf_tokenizer, model.model.is_multilingual,
                          task='transcribe', language='en')
    tokens = tokenizer.encode(' ' + text.strip())
    features = model.feature_extractor(signal)
    num_frames = min(features.shape[-1], model.feature_extractor.nb_max_frames)
    encoded = model.encode(pad_or_trim(features))
    result = model.find_alignment(tokenizer, [tokens], encoded, num_frames)[0]
    return [{'word': x['word'], 'start': round(float(x['start']) + offset, 3),
             'end': round(float(x['end']) + offset, 3),
             'probability': round(float(x['probability']), 4)} for x in result]


def original(model, clip):
    signal = decode_audio(str(REPO / clip['src']), sampling_rate=16000)
    output = {'id': clip['id'], 'method': 'known-transcript Whisper base.en cross-attention DTW',
              'source': clip['src'], 'source_sha256': hashlib.sha256((REPO / clip['src']).read_bytes()).hexdigest(), 'cues': []}
    for cue in clip['cues']:
        start, end = cue['start'], cue['end']
        words = align(model, signal[round(start*16000):round(end*16000)],
                      cue['spoken_text'], offset=start)
        output['cues'].append(dict(cue, words=words))
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--original', action='store_true')
    parser.add_argument('--id')
    parser.add_argument('--audio')
    parser.add_argument('--text')
    parser.add_argument('--out')
    args = parser.parse_args()
    model = load_model()
    if args.original:
        clips = json.loads((BASE / 'narration.json').read_text())
        outdir = BASE / 'data' / 'original-words'
        outdir.mkdir(exist_ok=True, parents=True)
        for clip in clips:
            if args.id and clip['id'] != args.id:
                continue
            destination = outdir / (clip['id'] + '.json')
            if destination.exists():
                print('CACHED', clip['id'], flush=True)
                continue
            started = time.monotonic()
            output = original(model, clip)
            destination.write_text(json.dumps(output, indent=2))
            print('ALIGNED', clip['id'], round(time.monotonic()-started, 2), flush=True)
    elif args.audio and args.text:
        result = align(model, decode_audio(args.audio, sampling_rate=16000), args.text)
        dest = Path(args.out) if args.out else BASE/'sample-alignment.json'
        dest.write_text(json.dumps(result, indent=2))
        print(json.dumps(result, indent=2), flush=True)
    else:
        parser.error('Use --original, or --audio + --text')


if __name__ == '__main__':
    main()
