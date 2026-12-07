"""Retain each teaching scene and retime its existing visuals to measured speech.

No voice generation or publishing is performed. Qwen WAVs must already exist.
Known transcript attention/DTW timings drive audio cuts and video time mapping.
Additional semantic highlight anchors, when supplied, correct old approximate
highlight transitions. Output is 10 fps H.264/AAC MP4 and matching WebVTT.
"""
from __future__ import annotations

import argparse
import bisect
import json
import hashlib
import math
from pathlib import Path
import re
import subprocess
import time
import wave

import numpy as np
from align_words import BASE, WORK, REPO, align, decode_audio, load_model
from ctc_words import CTCAligner


def lexical(word):
    return bool(re.search(r'[A-Za-z0-9]', word))


def wav_read(path):
    with wave.open(str(path), 'rb') as reader:
        if reader.getsampwidth() != 2 or reader.getnchannels() != 1:
            raise ValueError('Expected mono 16-bit PCM WAV from Qwen')
        return np.frombuffer(reader.readframes(reader.getnframes()), dtype='<i2').copy(), reader.getframerate()


def wav_write(path, signal, sr):
    with wave.open(str(path), 'wb') as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(sr)
        writer.writeframes(signal.astype('<i2').tobytes())


def stamp(t):
    ms = round(t * 1000)
    return f'{ms//3600000:02}:{(ms//60000)%60:02}:{(ms//1000)%60:02}.{ms%1000:03}'


def clean_anchors(anchors):
    """Require monotonic mapping; merge coincident source anchors only."""
    clean = []
    for source, target in sorted(anchors):
        if clean and source - clean[-1][0] < .002:
            if abs(target - clean[-1][1]) > .15:
                raise ValueError('Conflicting coincident timing anchors')
            continue
        if clean and target < clean[-1][1] - .001:
            raise ValueError(f'Nonmonotonic timing anchors: {clean[-1]} then {(source, target)}')
        if clean and abs(target - clean[-1][1]) < .001:
            # Zero-duration word alignments are a normal DTW boundary artefact.
            # Keep the most recent source point; no fictitious speech time added.
            if len(clean) > 1:
                clean[-1] = (source, target)
                continue
        clean.append((float(source), float(target)))
    return clean


def render_frames(source, audio, destination, anchors, duration, fps=10):
    """Stream original frames through a monotonic inverse time map (bounded RAM)."""
    width, height = 540, 960
    frame_bytes = width * height * 3
    decoder = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', str(source), '-an',
                                '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1'],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    encoder = subprocess.Popen(['ffmpeg', '-y', '-v', 'error', '-f', 'rawvideo',
                                '-pix_fmt', 'rgb24', '-s', f'{width}x{height}',
                                '-r', str(fps), '-i', 'pipe:0', '-i', str(audio),
                                '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'libx264',
                                '-preset', 'veryfast', '-crf', '20', '-pix_fmt', 'yuv420p',
                                '-c:a', 'aac', '-b:a', '96k', '-movflags', '+faststart',
                                '-t', str(duration), str(destination)],
                               stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    source_times = np.array([a[0] for a in anchors])
    target_times = np.array([a[1] for a in anchors])
    last_index, frame = -1, None
    try:
        for out_index in range(round(duration * fps)):
            target = out_index / fps
            source_time = float(np.interp(target, target_times, source_times))
            index = min(399, max(0, int(math.floor(source_time * 10 + 1e-7))))
            while last_index < index:
                frame = decoder.stdout.read(frame_bytes)
                if len(frame) != frame_bytes:
                    raise ValueError(f'Incomplete original video frame {last_index+1}')
                last_index += 1
            encoder.stdin.write(frame)
        encoder.stdin.close()
        encoder.stdin = None
        _, encoding_errors = encoder.communicate()
        if encoder.returncode:
            raise RuntimeError(encoding_errors.decode(errors='replace'))
    finally:
        if encoder.poll() is None:
            encoder.kill()
            encoder.wait()
        decoder.stdout.close()
        if decoder.poll() is None:
            decoder.terminate()
        decoder.wait()


def render(model, ctc, clip, outdir, generated_dir):
    identifier = clip['id']
    original = json.loads((BASE / 'data' / 'original-words' / f'{identifier}.json').read_text())
    wav_path = generated_dir / f'{identifier}.wav'
    source_hash = hashlib.sha256((REPO / clip['src']).read_bytes()).hexdigest()
    if source_hash != original['source_sha256']:
        raise ValueError('Original video differs from reviewed source. Restore the source version before retiming.')
    pcm, sr = wav_read(wav_path)
    whole_duration = len(pcm) / sr
    text = ' '.join(c['spoken_text'] for c in clip['cues'])
    full_words = align(model, decode_audio(wav_path), text)
    acoustic = ctc.align(wav_path, full_words)
    full_words = acoustic['words']
    lexical_words = [w for w in full_words if lexical(w['word'])]
    if any(w['end'] <= w['start'] for w in lexical_words):
        raise ValueError('Acoustic alignment has a zero-duration lexical word')
    if any(b['start'] < a['end'] for a,b in zip(lexical_words,lexical_words[1:])):
        raise ValueError('Acoustic lexical word alignment is not monotonic')
    old_words = [w for c in original['cues'] for w in c['words']]
    if [w['word'].strip() for w in full_words] != [w['word'].strip() for w in old_words]:
        raise ValueError(f'Transcript token boundaries disagree for {identifier}')
    partitions, index = [], 0
    for cue in original['cues']:
        partitions.append(full_words[index:index + len(cue['words'])])
        index += len(cue['words'])
    cuts = [0.0]
    for previous, following in zip(partitions, partitions[1:]):
        previous_end = next(w['end'] for w in reversed(previous) if lexical(w['word']))
        following_start = next(w['start'] for w in following if lexical(w['word']))
        cuts.append((previous_end + following_start) / 2)
    cuts.append(whole_duration)
    if any(b <= a for a, b in zip(cuts, cuts[1:])):
        raise ValueError('Invalid spoken scene boundaries')
    overrides_file = BASE / 'data' / 'semantic-highlights.json'
    semantic = json.loads(overrides_file.read_text()).get(identifier, []) if overrides_file.exists() else []
    result = {'id': identifier, 'method': 'known-transcript wav2vec2 CTC lexical timing plus Whisper punctuation timing; semantic source-frame retiming',
              'input_audio_duration': whole_duration, 'input_sample_rate': sr,
              'source_video': clip['src'], 'source_audio': wav_path.name, 'source_video_sha256': source_hash, 'source_audio_sha256': hashlib.sha256(wav_path.read_bytes()).hexdigest(),
              'semantic_overrides': semantic, 'cues': [], 'anchors': [],
              'acoustic_frame_seconds': acoustic['frame_seconds'],
              'ctc_greedy_transcript_for_diagnostics': acoustic['greedy_transcript'],
              'limitations': ['Lexical word timestamps are acoustic model estimates on an approximately 20 ms grid.',
                             'Video frames have 100 ms granularity.',
                             'Unannotated highlight timing preserves the original phrase relationship.',
                             'Timing checks do not verify perceived voice quality or every pronunciation.']}
    segments, offset = [], 0.0
    for n, (cue, new_words) in enumerate(zip(original['cues'], partitions)):
        cut_start, cut_end = cuts[n], cuts[n+1]
        audio = pcm[round(cut_start*sr):round(cut_end*sr)]
        lead = .25
        target_duration = max(8.0, math.ceil((len(audio)/sr + lead + .45)*10)/10)
        padded = np.zeros(round(target_duration*sr), dtype=np.int16)
        insertion = round(lead*sr)
        padded[insertion:insertion + len(audio)] = audio
        segments.append(padded)
        source_start, source_end = cue['start'], cue['end']
        anchors = [(source_start, offset), (source_end, offset + target_duration)]
        corrections = [x for x in semantic if x['cue'] == n+1]
        if corrections:
            for correction in corrections:
                word = new_words[correction['word_index']]
                which = correction.get('anchor', 'start')
                target_word_time = ((word['start']+word['end'])/2 if which == 'mid' else word[which])
                if source_start < correction['source_time'] < source_end:
                    anchors.append((correction['source_time'], offset + lead + target_word_time-cut_start))
        else:
            for old, new in zip(cue['words'], new_words):
                if not lexical(old['word']):
                    continue
                source_mid = (old['start'] + old['end'])/2
                new_mid = (new['start'] + new['end'])/2
                if source_start < source_mid < source_end:
                    anchors.append((source_mid, offset+lead+new_mid-cut_start))
        anchors = clean_anchors(anchors)
        result['anchors'].extend(anchors[:-1])
        shifted = [dict(w, start=round(offset+lead+w['start']-cut_start,3),
                        end=round(offset+lead+w['end']-cut_start,3)) for w in new_words]
        result['cues'].append({'cue': n+1, 'start': offset, 'end': offset+target_duration,
                               'text': cue['text'], 'spoken_text': cue['spoken_text'],
                               'audio_cut': [cut_start, cut_end], 'lead': lead,
                               'source_words': cue['words'], 'words': shifted,
                               'anchors': anchors, 'semantic_corrections': len(corrections)})
        offset += target_duration
    result['anchors'].append((40.0, offset))
    result['anchors'] = clean_anchors(result['anchors'])
    result['duration'] = offset
    combined = np.concatenate(segments)
    peak = int(np.max(np.abs(combined.astype(np.int32))))
    gain = min(1.0, (32767*.89)/peak) if peak else 1.0
    combined = np.round(combined.astype(np.float64)*gain).astype(np.int16)
    result['peak_gain'] = gain
    result['audio_rms_dbfs'] = 20*math.log10(max(float(np.sqrt(np.mean((combined.astype(float)/32768)**2))),1e-12))
    outdir.mkdir(exist_ok=True, parents=True)
    padded_path = outdir / f'{identifier}.wav'
    wav_write(padded_path, combined, sr)
    resultdir = outdir / 'report'
    resultdir.mkdir(exist_ok=True)
    (resultdir/f'{identifier}.json').write_text(json.dumps(result, indent=2))
    vtt = ['WEBVTT', '']
    for cue in result['cues']:
        vtt.extend([str(cue['cue']), f"{stamp(cue['start'])} --> {stamp(cue['end'])}", cue['text'], ''])
    (outdir/f'{identifier}.vtt').write_text('\n'.join(vtt))
    render_frames(REPO / clip['src'], padded_path, outdir/f'{identifier}.mp4', result['anchors'], offset)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--id')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--generated-dir', type=Path, default=BASE/'generated')
    args = parser.parse_args()
    model = load_model()
    ctc = CTCAligner()
    clips = json.loads((BASE/'narration.json').read_text())
    for clip in clips:
        if args.id and clip['id'] != args.id:
            continue
        if not (args.generated_dir/f"{clip['id']}.wav").exists():
            print('NOT_GENERATED', clip['id'], flush=True)
            continue
        started = time.monotonic()
        result = render(model, ctc, clip, args.out, args.generated_dir)
        print('RENDERED', clip['id'], result['duration'], round(time.monotonic()-started, 2), flush=True)


if __name__ == '__main__':
    main()
