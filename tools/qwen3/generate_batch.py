#!/usr/bin/env python3
"""Validate the public narration set; generate missing clips only with --generate.

No automatic retries. Stop on the first service error. A failed request is not
evidence that a clip was generated. Existing verified recordings are reused.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys

from integrate_qwen import EXPECTED_IDS, parse_vtt
from qwen_client import generate, inspect_wav, text_hash, LESSON_INSTRUCT, MODEL_ID


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def narration_settings(profile_path=None):
    settings = {"profile_id": None, "model_id": MODEL_ID, "model_size": "1.7B",
                "speaker": "Ryan", "language": "English", "instruct": LESSON_INSTRUCT}
    if profile_path is None:
        return settings
    profile = json.loads(Path(profile_path).read_text(encoding="utf-8"))
    require(isinstance(profile, dict) and profile.get("schema_version") == 1,
            "Expected a version-1 narration profile.")
    profile_id = profile.get("profile_id")
    require(isinstance(profile_id, str) and
            re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", profile_id) is not None,
            "Profile ID must be a lower-case name containing only letters, numbers and hyphens.")
    voice = profile.get("custom_voice")
    require(isinstance(voice, dict) and voice.get("model_id") == MODEL_ID and
            voice.get("model_size") == "1.7B" and voice.get("speaker") == "Ryan" and
            voice.get("language") == "English",
            "The profile must select the supported English / Ryan / 1.7B CustomVoice model.")
    require(isinstance(voice.get("instruct"), str) and 1 <= len(voice["instruct"]) <= 2000,
            "The profile must include a non-empty instruction of at most 2,000 characters.")
    settings.update({key: voice[key] for key in ("model_id", "model_size", "speaker", "language", "instruct")})
    settings["profile_id"] = profile_id
    return settings


def profile_manifest(settings):
    return {**settings, "instruction_sha256": text_hash(settings["instruct"])}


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


def verify_recording(path, metadata, script, settings=None):
    settings = settings or narration_settings()
    require(path.is_file() and not path.is_symlink(), f"Missing regular audio file: {path.name}")
    observed = inspect_wav(path.read_bytes())
    require(observed["sha256"] == metadata.get("sha256"), f"Audio hash differs: {path.name}")
    require(metadata.get("input_sha256") == text_hash(script) and
            metadata.get("instruction_sha256") == text_hash(settings["instruct"]) and
            metadata.get("model_id") == settings["model_id"] and
            metadata.get("model_size") == settings["model_size"] and
            metadata.get("speaker") == settings["speaker"] and
            metadata.get("language") == settings["language"] and
            metadata.get("profile_id") == settings["profile_id"],
            f"Recording does not match the reviewed script/model settings: {path.name}")
    return observed


def existing_recordings(clips, output, settings=None):
    settings = settings or narration_settings()
    manifest_path = output / "generation-profile.json"
    if manifest_path.exists():
        require(json.loads(manifest_path.read_text()) == profile_manifest(settings),
                "The output folder belongs to different narration settings; choose a separate folder.")
    saved = {}
    if settings["profile_id"] is None:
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
            verify_recording(generated, metadata, clip["script"], settings)
            found[clip_id] = (generated, metadata)
            continue
        # A selected profile never inherits the historical preview recordings.
        entry = saved.get(clip_id)
        if entry is None or entry["status"] != "generated":
            continue
        expected = f"media/qwen3-preview/source/{clip_id}.wav"
        require(entry.get("source") == expected, "Unexpected reviewed recording path.")
        source = REPO / expected
        if not source.exists():
            # A checkout that lacks the optional preview assets can still
            # validate the scripts; it must regenerate missing audio later.
            continue
        metadata = entry["metadata"]
        verify_recording(source, metadata, clip["script"], settings)
        found[clip_id] = (source, metadata)
    return found


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generate", action="store_true", help="Contact the official demo for missing clips; default only validates.")
    parser.add_argument("--profile", type=Path, help="Version-1 JSON profile; selects custom_voice settings and isolates the new recordings.")
    parser.add_argument("--out", type=Path, help="Local raw WAV folder; defaults to generated or generated-<profile_id> beside this script.")
    parser.add_argument("--only", choices=EXPECTED_IDS, nargs="+", help="Optional subset; existing verified audio is still reused.")
    parser.add_argument("--limit", type=int, default=13, help="Maximum new requests in this invocation, 1–13.")
    args = parser.parse_args()
    try:
        require(1 <= args.limit <= 13, "Limit must be between 1 and 13.")
        settings = narration_settings(args.profile)
        clips = validate_sources()
        default_folder = "generated-" + settings["profile_id"] if settings["profile_id"] else "generated"
        output = (args.out or HERE / default_folder).resolve()
        found = existing_recordings(clips, output, settings)
        pending = [c["id"] for c in clips if c["id"] not in found]
        print(json.dumps({"mode": "generate" if args.generate else "validate-only",
                          "profile_id": settings["profile_id"],
                          "instruction_sha256": text_hash(settings["instruct"]),
                          "output_folder": str(output),
                          "verified_public_clips": len(clips), "verified_cues": 65,
                          "available_recordings": sorted(found), "pending": pending}, indent=2), flush=True)
        if not args.generate:
            return 0
        output.mkdir(parents=True, exist_ok=True)
        (output / "generation-profile.json").write_text(json.dumps(profile_manifest(settings), indent=2) + "\n")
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
                metadata = generate(clip["script"], output / f"{clip_id}.wav",
                                    instruct=settings["instruct"], speaker=settings["speaker"],
                                    model_size=settings["model_size"], language=settings["language"],
                                    profile_id=settings["profile_id"])
            except Exception as exc:
                (output / "stop.json").write_text(json.dumps({"clip": clip_id, "error": str(exc), "generated": False,
                    "profile_id": settings["profile_id"], "instruction_sha256": text_hash(settings["instruct"])}, indent=2) + "\n")
                print(f"Stopped at {clip_id}: {exc}. No automatic retry.", file=sys.stderr, flush=True)
                return 2
            found[clip_id] = (output / f"{clip_id}.wav", metadata)
            print(f"Generated {clip_id}: {metadata['duration']:.3f} seconds", flush=True)
            (output / "progress.json").write_text(json.dumps({"profile_id": settings["profile_id"],
                "instruction_sha256": text_hash(settings["instruct"]),
                "generated": sorted(found), "pending": [c["id"] for c in clips if c["id"] not in found]}, indent=2) + "\n")
        print(f"Available recordings: {len(found)}/13. Pending: {13-len(found)}.", flush=True)
        return 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Validation refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
