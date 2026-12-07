#!/usr/bin/env python3
"""Validate the public narration set; generate missing clips only with --generate.

No automatic retries. Stop on the first service error. A failed request is not
evidence that a clip was generated. Existing verified recordings are reused.
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

from integrate_qwen import EXPECTED_IDS, parse_vtt
from qwen_client import generate, inspect_wav, text_hash, LESSON_INSTRUCT, MODEL_ID


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_sources():
    clips = json.loads((HERE / "narration.json").read_text(encoding="utf-8"))
    proof = json.loads((HERE / "public-source-verification.json").read_text(encoding="utf-8"))
    require(isinstance(clips, list) and len(clips) == 13 and
            all(isinstance(c, dict) for c in clips) and
            tuple(c.get("id") for c in clips) == EXPECTED_IDS,
            "Narration must contain the exact reviewed 13-clip set in order.")
    require(isinstance(proof, list) and len(proof) == 13 and
            all(p.get("unauthenticated_http_status") == 200 and p.get("exact_local_match") is True for p in proof),
            "Complete public-source verification is required.")
    public_hashes = {p["file"]: p["sha256"] for p in proof}
    require(set(public_hashes) == {clip_id + ".vtt" for clip_id in EXPECTED_IDS},
            "Public-source proof does not match the clip set.")
    for clip in clips:
        clip_id = clip["id"]
        require(clip.get("captions") == f"media/{clip_id}.vtt", "Unexpected caption path.")
        vtt = REPO / clip["captions"]
        require(hashlib.sha256(vtt.read_bytes()).hexdigest() == public_hashes[vtt.name],
                f"Public caption snapshot changed: {clip_id}. Reverify the public source before generating.")
        original = parse_vtt(vtt)
        cues = clip.get("cues")
        require(isinstance(cues, list) and len(cues) == 5, f"Expected five narration cues: {clip_id}")
        for index, (cue, existing) in enumerate(zip(cues, original), 1):
            require(cue.get("cue") == index and cue.get("text") == existing["text"] and
                    cue.get("start") == existing["start"] and cue.get("end") == existing["end"],
                    f"Narration differs from the verified public captions: {clip_id}, cue {index}")
            expected = cue["text"].replace("for loop", "four loop", 1) if clip_id == "for-loops" and index == 1 else cue["text"]
            require(cue.get("spoken_text") == expected,
                    f"Unreviewed spoken wording: {clip_id}, cue {index}")
        clip["script"] = "\n\n".join(cue["spoken_text"] for cue in cues)
    return clips


def verify_recording(path, metadata, script):
    require(path.is_file() and not path.is_symlink(), f"Missing regular audio file: {path.name}")
    observed = inspect_wav(path.read_bytes())
    require(observed["sha256"] == metadata.get("sha256"), f"Audio hash differs: {path.name}")
    require(metadata.get("input_sha256") == text_hash(script) and
            metadata.get("instruction_sha256") == text_hash(LESSON_INSTRUCT) and
            metadata.get("model_id") == MODEL_ID and metadata.get("speaker") == "Ryan" and
            metadata.get("language") == "English",
            f"Recording does not match the reviewed script/model settings: {path.name}")
    return observed


def existing_recordings(clips, output):
    status = json.loads((HERE / "generation-status.json").read_text(encoding="utf-8"))
    saved = {entry["id"]: entry for entry in status["clips"]}
    found = {}
    for clip in clips:
        clip_id = clip["id"]
        generated = output / f"{clip_id}.wav"
        if generated.exists():
            metadata_file = generated.with_suffix(".metadata.json")
            require(metadata_file.is_file(), f"Unverified generated audio: {generated.name}; metadata is missing.")
            metadata = json.loads(metadata_file.read_text())
            verify_recording(generated, metadata, clip["script"])
            found[clip_id] = (generated, metadata)
            continue
        entry = saved[clip_id]
        if entry["status"] != "generated":
            continue
        expected = f"media/qwen3-preview/source/{clip_id}.wav"
        require(entry.get("source") == expected, "Unexpected reviewed recording path.")
        source = REPO / expected
        if not source.exists():
            # A checkout that lacks the optional preview assets can still
            # validate the scripts; it must regenerate missing audio later.
            continue
        metadata = entry["metadata"]
        verify_recording(source, metadata, clip["script"])
        found[clip_id] = (source, metadata)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generate", action="store_true", help="Contact the official demo for missing clips; default only validates.")
    parser.add_argument("--out", type=Path, default=HERE / "generated", help="Local raw WAV folder (default: ignored tools/qwen3/generated).")
    parser.add_argument("--only", choices=EXPECTED_IDS, nargs="+", help="Optional subset; existing verified audio is still reused.")
    parser.add_argument("--limit", type=int, default=13, help="Maximum new requests in this invocation, 1–13.")
    args = parser.parse_args()
    try:
        require(1 <= args.limit <= 13, "Limit must be between 1 and 13.")
        clips = validate_sources()
        output = args.out.resolve()
        found = existing_recordings(clips, output)
        pending = [c["id"] for c in clips if c["id"] not in found]
        print(json.dumps({"mode": "generate" if args.generate else "validate-only",
                          "verified_public_clips": len(clips), "verified_cues": 65,
                          "available_recordings": sorted(found), "pending": pending}, indent=2), flush=True)
        if not args.generate:
            return 0
        output.mkdir(parents=True, exist_ok=True)
        for clip_id, (source, metadata) in found.items():
            destination = output / f"{clip_id}.wav"
            if source.resolve() != destination:
                require(not destination.exists(), f"Refusing to replace {destination.name}")
                shutil.copyfile(source, destination)
                destination.with_suffix(".metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
        requested = set(args.only or EXPECTED_IDS)
        calls = 0
        for clip in sorted(clips, key=lambda c: c["id"] != "for-loops"):
            clip_id = clip["id"]
            if clip_id in found or clip_id not in requested or calls >= args.limit:
                continue
            print(f"Generating {clip_id} ({len(clip['script'].split())} words)", flush=True)
            calls += 1
            try:
                metadata = generate(clip["script"], output / f"{clip_id}.wav")
            except Exception as exc:
                (output / "stop.json").write_text(json.dumps({"clip": clip_id, "error": str(exc), "generated": False}, indent=2) + "\n")
                print(f"Stopped at {clip_id}: {exc}. No automatic retry.", file=sys.stderr, flush=True)
                return 2
            found[clip_id] = (output / f"{clip_id}.wav", metadata)
            print(f"Generated {clip_id}: {metadata['duration']:.3f} seconds", flush=True)
            (output / "progress.json").write_text(json.dumps({"generated": sorted(found), "pending": [c["id"] for c in clips if c["id"] not in found]}, indent=2) + "\n")
        print(f"Available recordings: {len(found)}/13. Pending: {13-len(found)}.", flush=True)
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Validation refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
