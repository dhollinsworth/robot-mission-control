#!/usr/bin/env python3
"""Download and verify the public acoustic model used for offline word timing.

Only static model assets are downloaded. Audio and transcripts are never uploaded.
The model is an ONNX conversion of facebook/wav2vec2-base-960h; checksums pin the
reviewed files. Temporary model data belongs under ignored .models/.
"""
import hashlib
import json
from pathlib import Path
import urllib.request

BASE = Path(__file__).resolve().parent
REMOTE = 'https://huggingface.co/onnx-community/wav2vec2-base-960h-ONNX/resolve/main/'


def main():
    hashes = json.loads((BASE/'data'/'ctc-model-hashes.json').read_text())
    destination = BASE/'.models'/'ctc'
    destination.mkdir(parents=True, exist_ok=True)
    for local, remote in [('vocab.json','vocab.json'), ('config.json','config.json'),
                          ('model.onnx','onnx/model_int8.onnx')]:
        path = destination/local
        if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == hashes[local]:
            print('VERIFIED', local, flush=True)
            continue
        pending = path.with_suffix(path.suffix+'.partial')
        try:
            with urllib.request.urlopen(REMOTE+remote,timeout=60) as response, pending.open('wb') as output:
                while chunk := response.read(1024*1024):
                    output.write(chunk)
            if hashlib.sha256(pending.read_bytes()).hexdigest() != hashes[local]:
                raise ValueError(f'Model checksum differs for {local}; review the updated upstream file.')
            pending.replace(path)
        finally:
            if pending.exists():
                pending.unlink()
        print('DOWNLOADED_AND_VERIFIED', local, flush=True)


if __name__ == '__main__':
    main()
