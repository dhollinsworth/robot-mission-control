"""Acoustic CTC forced alignment for lexical keyword onsets.

Uses the public ONNX conversion of facebook/wav2vec2-base-960h. No GPU,
external speech service, inference API or private input is involved.
"""
from __future__ import annotations
import itertools
import json
from pathlib import Path
import re
import time
import numpy as np
import onnxruntime as ort
from align_words import BASE, decode_audio


class CTCAligner:
    def __init__(self):
        options = ort.SessionOptions()
        options.intra_op_num_threads = 6
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(BASE/'.models'/'ctc'/'model.onnx'),
                                           sess_options=options,
                                           providers=['CPUExecutionProvider'])
        self.vocab = json.loads((BASE/'.models'/'ctc'/'vocab.json').read_text())
        self.inverse = {v:k for k,v in self.vocab.items()}
        self.blank = self.vocab['<pad>']

    def align(self, audio_path, words):
        signal = decode_audio(audio_path)
        duration = len(signal)/16000
        normalized = ((signal-signal.mean())/np.sqrt(signal.var()+1e-7)).astype(np.float32)
        feed = {'input_values': normalized[None]}
        for item in self.session.get_inputs():
            if item.name == 'attention_mask':
                feed[item.name] = np.ones((1,len(normalized)), dtype=np.int64)
        logits = self.session.run(None, feed)[0][0]
        maximum = logits.max(axis=-1, keepdims=True)
        log_probs = logits-maximum-np.log(np.exp(logits-maximum).sum(axis=-1,keepdims=True))
        greedy = ''.join(self.inverse[int(k)] for k,g in itertools.groupby(logits.argmax(axis=-1))
                         if int(k) != self.blank).replace('|',' ').strip()
        # Preserve original token indices; punctuation has no acoustic CTC label.
        labels, owners = [], []
        for i, word in enumerate(words):
            normalized_word = re.sub(r"[^A-Z']",'',word['word'].upper())
            if not normalized_word:
                continue
            if labels:
                labels.append(self.vocab['|']);owners.append(None)
            for char in normalized_word:
                labels.append(self.vocab[char]);owners.append(i)
        expanded = np.full(2*len(labels)+1,self.blank,dtype=np.int64)
        expanded[1::2] = labels
        states = len(expanded)
        predecessors = np.zeros((len(log_probs),states),dtype=np.uint8)
        previous = np.full(states,-np.inf,dtype=np.float32)
        previous[0] = log_probs[0,self.blank]
        previous[1] = log_probs[0,expanded[1]]
        allowed_skip = (expanded != self.blank) & (expanded != np.r_[[-1,-1],expanded[:-2]])
        for t in range(1,len(log_probs)):
            advance_one = np.r_[np.float32(-np.inf),previous[:-1]]
            advance_two = np.r_[np.array([-np.inf,-np.inf],dtype=np.float32),previous[:-2]]
            advance_two[~allowed_skip] = -np.inf
            choices = np.stack((previous,advance_one,advance_two))
            pred = choices.argmax(axis=0)
            predecessors[t] = pred
            previous = choices[pred,np.arange(states)] + log_probs[t,expanded]
        state = states-1 if previous[-1] >= previous[-2] else states-2
        path = []
        for t in range(len(log_probs)-1,-1,-1):
            path.append((t,state))
            state -= int(predecessors[t,state])
        frames = {}
        for t,state in reversed(path):
            if state%2:
                owner = owners[(state-1)//2]
                if owner is not None:
                    frames.setdefault(owner,[]).append(t)
        ratio = duration/len(log_probs)
        result=[]
        for i,word in enumerate(words):
            copy=dict(word)
            if i in frames:
                ts=frames[i]
                copy.update(start=round(min(ts)*ratio,3),end=round((max(ts)+1)*ratio,3),
                            alignment='wav2vec2 CTC Viterbi')
            result.append(copy)
        return {'words':result,'greedy_transcript':greedy,
                'method':'wav2vec2-base-960h ONNX INT8 CTC Viterbi',
                'duration':duration,'frame_seconds':ratio}


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--audio',required=True)
    parser.add_argument('--words',required=True)
    parser.add_argument('--out',required=True)
    args=parser.parse_args()
    words=json.loads(Path(args.words).read_text())
    if isinstance(words,dict):
        words=words['words']
    start=time.monotonic()
    result=CTCAligner().align(args.audio,words)
    Path(args.out).write_text(json.dumps(result,indent=2))
    print('CTC_ALIGNED',round(time.monotonic()-start,2),result['greedy_transcript'],flush=True)
