#!/usr/bin/env python3
"""Validate and optionally integrate a complete Qwen narration render.

Default operation is a read-only dry run. Nothing is copied into the repository
unless --apply is explicitly supplied. This script never commits or publishes.

Example:
  python tools/qwen3/integrate_qwen.py --repo . --rendered ../year9-qwen-rendered
  python tools/qwen3/integrate_qwen.py --repo . --rendered ../year9-qwen-rendered --apply

Requirements: Python 3.10+, ffprobe, ffmpeg. Input directory: exactly one MP4 and
one WebVTT per existing clip, using <clip-id>.mp4 and <clip-id>.vtt filenames.
The maintainer must first verify the render uses the intended Qwen recordings.
"""

from __future__ import annotations

import argparse
import copy
import difflib
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


EXPECTED_IDS = (
    "basics", "for-loops", "while-loops", "selection", "data-types",
    "operators", "logic-gates", "binary-denary", "denary-binary",
    "binary-hex", "debugging", "devices", "sensors",
)
MANIFEST_ASSIGNMENT = re.compile(
    r"\A\s*window\.REVISION_CLIPS\s*=\s*(\[.*\])\s*;\s*\Z", re.DOTALL
)
OLD_URL_HELPER = (
    "const clipUrl = c => `${c.src}?voice=${c.id === 'for-loops' ? "
    "'george-f04d6a3' : 'george-focus'}`;"
)
NEW_URL_HELPER = "\n".join((
    "const clipMediaUrl = (path, c) => `${path}${path.includes('?') ? '&' : '?'}v=${encodeURIComponent(c.audioVersion || 'original')}`;",
    "const clipUrl = c => clipMediaUrl(c.src, c);",
    "const clipCaptionUrl = c => clipMediaUrl(c.captions, c);",
))
OLD_README_BULLET = (
    "- 13 original portrait micro-lessons: 40 seconds each, silent on-screen "
    "teaching, VTT captions and transcripts."
)
NEW_README_BULLET = (
    "- 13 original portrait micro-lessons with Qwen3-TTS narration, synchronised "
    "gold highlights, VTT captions below the video and written walkthroughs."
)
README_AUDIO_SECTION = """## Clip narration

Qwen3-TTS narration is generated in advance and included in each MP4. Playback
does not call a speech-generation service. Video and caption URLs share a content
version so returning visitors receive matching media and caption timings.

Displayed Python and captions retain `for loop`; only the spoken script uses
`four loop` for clear pronunciation. Each clip's duration and narration metadata
are recorded consistently in `clips-data.js` and `media/clips.json`.
"""


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def replace_once_or_already(text: str, old: str, new: str, label: str) -> str:
    if text.count(old) == 1 and new not in text:
        return text.replace(old, new, 1)
    require(old not in text and text.count(new) == 1,
            f"Unexpected or ambiguous {label}; inspect before applying.")
    return text


def timestamp(value: str) -> float:
    parts = value.split(":")
    require(len(parts) in (2, 3), f"Invalid WebVTT timestamp: {value}")
    parts = ["0", *parts] if len(parts) == 2 else parts
    h, m, s = int(parts[0]), int(parts[1]), float(parts[2])
    require(h >= 0 and 0 <= m < 60 and 0 <= s < 60,
            f"Invalid WebVTT timestamp: {value}")
    return h * 3600 + m * 60 + s


def parse_vtt(path: Path) -> list[dict]:
    content = path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    require(content.startswith("WEBVTT"), f"Missing WEBVTT header: {path}")
    cues = []
    for block in re.split(r"\n\s*\n", content.strip()):
        if block.startswith(("WEBVTT", "NOTE", "STYLE", "REGION")):
            continue
        lines = block.splitlines()
        timing_lines = [i for i, line in enumerate(lines) if "-->" in line]
        require(len(timing_lines) == 1, f"Invalid cue block in {path}")
        n = timing_lines[0]
        match = re.fullmatch(
            r"((?:\d{2,}:)?\d{2}:\d{2}\.\d{3})\s+-->\s+"
            r"((?:\d{2,}:)?\d{2}:\d{2}\.\d{3})(?:\s+.*)?", lines[n]
        )
        require(match is not None, f"Invalid cue timing in {path}: {lines[n]}")
        start, end = timestamp(match[1]), timestamp(match[2])
        text = " ".join(" ".join(lines[n + 1:]).split())
        require(start < end and text != "", f"Empty or reversed cue in {path}")
        require(not cues or start >= cues[-1]["end"] - 0.001,
                f"Overlapping or out-of-order cues in {path}")
        cues.append({"start": start, "end": end, "text": text})
    require(len(cues) == 5, f"Expected five cues in {path}; found {len(cues)}")
    return cues


def probe_media(path: Path) -> dict:
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "format=duration:stream=codec_name,codec_type,duration,width,height,pix_fmt",
         "-of", "json", str(path)], capture_output=True, text=True, check=True,
    )
    data = json.loads(result.stdout)
    duration = float(data["format"]["duration"])
    require(math.isfinite(duration) and 5 < duration < 180,
            f"Unexpected clip duration in {path}: {duration}")
    video = [s for s in data["streams"] if s.get("codec_type") == "video"]
    audio = [s for s in data["streams"] if s.get("codec_type") == "audio"]
    require(len(video) == 1 and len(audio) == 1,
            f"Expected one video and one audio stream in {path}")
    require(video[0].get("codec_name") == "h264" and
            audio[0].get("codec_name") == "aac",
            f"Expected mobile-compatible H.264/AAC in {path}")
    require((video[0].get("width"), video[0].get("height")) == (540, 960),
            f"Unexpected video dimensions in {path}")
    require(video[0].get("pix_fmt") == "yuv420p",
            f"Expected widely supported yuv420p video in {path}")
    for stream in video + audio:
        if stream.get("duration") not in (None, "N/A"):
            require(abs(float(stream["duration"]) - duration) <= 0.3,
                    f"Audio/video duration mismatch in {path}")
    volume = subprocess.run(
        ["ffmpeg", "-hide_banner", "-i", str(path), "-map", "0:a:0",
         "-af", "volumedetect", "-f", "null", "-"],
        capture_output=True, text=True, check=True,
    )
    match = re.search(r"max_volume:\s*([-\w.]+) dB", volume.stderr)
    require(match is not None, f"Cannot verify audio level in {path}")
    peak = float(match[1])
    require(math.isfinite(peak) and peak > -60,
            f"Audio appears silent or unusably quiet in {path}: {peak} dBFS")
    return {"duration": duration, "audio_peak_dbfs": peak}


def update_player(text: str) -> str:
    text = replace_once_or_already(text, OLD_URL_HELPER, NEW_URL_HELPER,
                                  "clip URL helper")
    for old, new, label in (
        ('src="${esc(c.captions)}?spoken=1"',
         'src="${esc(clipCaptionUrl(c))}"', "caption track URL"),
        ('href="${esc(c.captions)}" download>Captions',
         'href="${esc(clipCaptionUrl(c))}" download>Captions',
         "caption download URL"),
        ("Follow the gold underline as George explains each example.",
         "Follow the gold underline as the narration explains each example.",
         "narrator wording"),
        ("Each video has a British English voiceover, captions and a written walkthrough.",
         "Each video has an English voiceover, captions and a written walkthrough.",
         "voiceover help wording"),
    ):
        text = replace_once_or_already(text, old, new, label)
    require("george-f04d6a3" not in text and "george-focus" not in text,
            "An old George media cache key remains.")
    return text


def update_html(text: str, version: str) -> str:
    for filename in ("clips-data.js", "revision.js"):
        pattern = re.compile(r'(\bsrc=")' + re.escape(filename) + r'(?:\?[^\"]*)?(\")')
        text, count = pattern.subn(lambda m: f'{m[1]}{filename}?v={version}{m[2]}', text)
        require(count == 1, f"Expected one {filename} script tag in revision.html")
    return text


def update_readme(text: str) -> str:
    text = replace_once_or_already(text, OLD_README_BULLET, NEW_README_BULLET,
                                  "revision README media bullet")
    if "## Clip narration" in text:
        require(README_AUDIO_SECTION in text,
                "Unexpected existing clip narration documentation; inspect it first.")
    else:
        text = text.rstrip() + "\n\n" + README_AUDIO_SECTION
    return text


def build_plan(repo: Path, rendered: Path, label: str, requested_version: str | None) -> tuple:
    require(repo.is_dir() and rendered.is_dir(), "Both input directories must exist.")
    require(repo != rendered and repo not in rendered.parents,
            "Use a render directory outside the repository to keep review assets separate.")
    for executable in ("ffprobe", "ffmpeg"):
        require(shutil.which(executable) is not None, f"Required command not found: {executable}")
    original = {}
    for name in ("clips-data.js", "media/clips.json", "revision.js", "revision.html", "REVISION_README.md"):
        original[name] = (repo / name).read_bytes()
    js = original["clips-data.js"].decode("utf-8")
    match = MANIFEST_ASSIGNMENT.fullmatch(js)
    require(match is not None,
            "clips-data.js must contain only window.REVISION_CLIPS = <JSON array>; no evaluation is allowed.")
    clips = json.loads(match[1])
    json_clips = json.loads(original["media/clips.json"])
    require(clips == json_clips, "The JavaScript and JSON clip manifests disagree.")
    require(isinstance(clips, list) and len(clips) == 13 and
            all(isinstance(c, dict) for c in clips) and
            tuple(c.get("id") for c in clips) == EXPECTED_IDS,
            "Clip IDs/order do not match the verified 13-clip revision set.")
    found = {p.name for p in rendered.iterdir() if p.suffix.lower() in (".mp4", ".vtt")}
    expected = {f"{clip_id}.{extension}" for clip_id in EXPECTED_IDS for extension in ("mp4", "vtt")}
    require(found == expected,
            f"Render set is incomplete or mismatched. Missing: {sorted(expected - found)}; unexpected: {sorted(found - expected)}")
    require(label.strip() and "Qwen3-TTS" in label and len(label) <= 100,
            "Narration label must name Qwen3-TTS and fit within 100 characters.")
    copies, measurements = {}, {}
    combined_digest = hashlib.sha256()
    for clip in clips:
        clip_id = clip["id"]
        require(clip.get("src") == f"media/{clip_id}.mp4" and
                clip.get("captions") == f"media/{clip_id}.vtt",
                f"Unexpected asset paths for {clip_id}")
        new_video = rendered / f"{clip_id}.mp4"
        new_captions = rendered / f"{clip_id}.vtt"
        require(not new_video.is_symlink() and not new_captions.is_symlink(),
                f"Rendered assets must be regular files: {clip_id}")
        old_cues = parse_vtt(repo / clip["captions"])
        new_cues = parse_vtt(new_captions)
        require([c["text"] for c in old_cues] == [c["text"] for c in new_cues],
                f"Displayed caption content changed in {clip_id}; timings alone may change.")
        metadata = probe_media(new_video)
        require(new_cues[-1]["end"] <= metadata["duration"] + 0.1,
                f"Captions extend beyond the video in {clip_id}")
        new_hash = digest(new_video)
        old_hash = digest(repo / clip["src"])
        require(new_hash != old_hash,
                f"Rendered video {clip_id} is identical to the current recording.")
        metadata.update({"video_sha256": new_hash, "captions_sha256": digest(new_captions),
                         "cue_count": len(new_cues)})
        measurements[clip_id] = metadata
        for key, source in ((clip["src"], new_video), (clip["captions"], new_captions)):
            original[key] = (repo / key).read_bytes()
            copies[key] = source
            combined_digest.update(key.encode("utf-8") + b"\0" + bytes.fromhex(digest(source)))
    version = requested_version or "qwen3-tts-" + combined_digest.hexdigest()[:12]
    require(re.fullmatch(r"qwen3-tts-[A-Za-z0-9_-]{6,60}", version) is not None,
            "Audio version must start with qwen3-tts- and contain 6–60 safe suffix characters.")
    updated = copy.deepcopy(clips)
    for clip in updated:
        clip.update({"silent": False, "narration": label.strip(), "audioVersion": version,
                     "seconds": round(measurements[clip["id"]]["duration"], 2)})
    changes = {
        "clips-data.js": "window.REVISION_CLIPS = " + json.dumps(updated, ensure_ascii=False, separators=(",", ":")) + ";\n",
        "media/clips.json": json.dumps(updated, ensure_ascii=False, indent=2) + "\n",
        "revision.js": update_player(original["revision.js"].decode("utf-8")),
        "revision.html": update_html(original["revision.html"].decode("utf-8"), version),
        "REVISION_README.md": update_readme(original["REVISION_README.md"].decode("utf-8")),
    }
    require(json.loads(MANIFEST_ASSIGNMENT.fullmatch(changes["clips-data.js"])[1]) ==
            json.loads(changes["media/clips.json"]), "Internal error: updated manifests disagree.")
    report = {"mode": "dry-run", "repository": str(repo), "rendered": str(rendered),
              "audio_version": version, "narration": label.strip(), "clips": measurements,
              "text_files": list(changes), "media_files": list(copies),
              "publish_action": "none"}
    return original, copies, changes, report


def apply_plan(repo: Path, original: dict, copies: dict, changes: dict, measurements: dict) -> None:
    # Stage the full validated set, then replace. Roll back every changed file if
    # an operation fails. No Git operation or external write is performed.
    with tempfile.TemporaryDirectory(prefix="qwen-integration-", dir=repo.parent) as temp:
        staging = Path(temp)
        for name, source in copies.items():
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            expected = measurements[source.stem][
                "video_sha256" if source.suffix == ".mp4" else "captions_sha256"
            ]
            require(digest(target) == expected,
                    f"Rendered asset changed after validation: {source}; rerun the review.")
        for name, content in changes.items():
            target = staging / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        for name, baseline in original.items():
            require((repo / name).read_bytes() == baseline,
                    f"Repository file changed during validation: {name}; rerun the review.")
        replaced = []
        try:
            for name in [*copies, *changes]:
                os.replace(staging / name, repo / name)
                replaced.append(name)
        except BaseException:
            for name in reversed(replaced):
                (repo / name).write_bytes(original[name])
            raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--rendered", required=True, type=Path)
    parser.add_argument("--narration-label", default="Qwen3-TTS · Ryan")
    parser.add_argument("--audio-version", help="Optional safe version; default uses rendered content hashes.")
    parser.add_argument("--show-diff", action="store_true", help="Show proposed text changes before the JSON report.")
    parser.add_argument("--apply", action="store_true", help="Apply the validated set locally; does not commit or publish.")
    args = parser.parse_args()
    try:
        repo, rendered = args.repo.resolve(), args.rendered.resolve()
        original, copies, changes, report = build_plan(repo, rendered, args.narration_label, args.audio_version)
        if args.show_diff:
            for name, content in changes.items():
                sys.stdout.writelines(difflib.unified_diff(
                    original[name].decode("utf-8").splitlines(keepends=True),
                    content.splitlines(keepends=True), fromfile="a/" + name, tofile="b/" + name,
                ))
        if args.apply:
            apply_plan(repo, original, copies, changes, report["clips"])
            report["mode"] = "applied-locally"
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as exc:
        print(f"Integration refused: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
