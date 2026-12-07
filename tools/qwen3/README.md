# Qwen3-TTS narration preparation

## Current status — 7 December 2026

**2 clips generated; 11 clips pending.** This is a review branch with two real
Qwen audio previews and the preparation needed to finish the remaining clips.
The existing production revision player and its 13 recordings have not been
replaced. The requested review must happen before publishing the replacement
audio.

| Clip | Qwen source recording | State |
| --- | --- | --- |
| Your first Python program (`basics`) | 27.15375 seconds | Generated; preview prepared |
| For loops (`for-loops`) | 24.99375 seconds | Generated; preview prepared |
| Other 11 clips | Not generated | Pending legitimate inference access |

The next request, for `while-loops`, returned a service `error` event with a null
detail. Its cause was not supplied. The official ModelScope demo subsequently
displayed a sign-in requirement. No additional recordings were claimed or
generated after those blockers. Public-demo access and capacity can vary.

### British English refinement

The user approved the quality of the two Ryan previews and then requested British
English. The more explicit profile is prepared at
`profiles/british-english-v1.json`. **The original two previews are preserved;
the new British profile has 0 of 13 recordings generated.** Its accent is a
requested setting and has not yet been verified by listening to a new sample.

Validate the new profile without contacting Qwen or creating output files:

```bash
python tools/qwen3/generate_batch.py --profile tools/qwen3/profiles/british-english-v1.json
```

Generation with this profile uses the separate, ignored
`tools/qwen3/generated-british-english-v1/` folder. New metadata binds each WAV to
the profile ID, exact instruction, script and model; it cannot inherit the old
two recordings as completed British-profile output. The original default
command still reports two available recordings and eleven pending.
See `profiles/README.md` for the comparison and voice-design fallback.

Open the repository's `qwen3-preview.html` to review the two clips. The unchanged
revision site is `revision.html`. Raw successful recordings are preserved at
`media/qwen3-preview/source/{basics,for-loops}.wav`; the preview MP4/VTT files are
under `media/qwen3-preview/`.

`generation-status.json` records the exact successful file hashes, input hashes,
settings and pending clip IDs. It contains no transient service download URLs,
event IDs, credentials or machine-specific paths.

## Model and delivery settings

| Setting | Value used for the two previews |
| --- | --- |
| Model | `Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice` |
| Demo model size | `1.7B` |
| Speaker | `Ryan` |
| Language | `English` |
| Delivery instruction | British English, warm encouraging teacher, clear programming keywords, calm conversational delivery, natural pauses between five teaching steps |
| Requested pace | About 150 words per minute |
| Spoken pronunciation correction | `four loop` in the first for-loop cue |
| Displayed captions and code | `for loop`, unchanged |

Ryan is a stock English voice. British English and the teacher delivery are
instruction settings; listen to the resulting recording to judge pronunciation,
pacing and naturalness. No voice cloning is used. The exact instruction string is
`LESSON_INSTRUCT` in `qwen_client.py` and is also recorded in the status JSON.

Official references:

- [Qwen3-TTS model card](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice)
- [Official implementation and local inference instructions](https://github.com/QwenLM/Qwen3-TTS)
- [Official Hugging Face demo](https://huggingface.co/spaces/Qwen/Qwen3-TTS)
- [Official demo source](https://huggingface.co/spaces/Qwen/Qwen3-TTS/blob/main/app.py)
- [Apache 2.0 licence](https://github.com/QwenLM/Qwen3-TTS/blob/main/LICENSE)

The official model card identifies this model as Apache 2.0. The open model can
also be run using the official package on suitable compute already available to
the maintainer. This preparation does not provision compute, start a paid
service, create an account or include an untested notebook.

## Files

| File | Purpose |
| --- | --- |
| `narration.json` | All 13 clips and 65 existing caption cues, with separate displayed and spoken text |
| `public-source-verification.json` | HTTP-200 verification and SHA-256 snapshots of the 13 publicly accessible lesson caption files |
| `generation-status.json` | Two verified completed recordings and 11 pending clips |
| `qwen_client.py` | One-request client for the official demo; validates WAV output and saves sanitized metadata |
| `generate_batch.py` | Validates the source scripts and reuses verified recordings; generation requires `--generate` |
| `prepare_alignment_models.py` | Downloads checksum-verified public model files for local timing analysis |
| `align_words.py`, `ctc_words.py` | Local word timing analysis |
| `render_qwen.py` | Splits the new narration into teaching steps and retimes the existing visual highlights |
| `data/semantic-highlights.json` | Reviewed semantic associations for the existing highlights |
| `data/highlight-transitions-all.json` | Observed highlight transitions in all 13 original videos |
| `data/original-words/` | Original narration word timings and source video hashes |
| `integrate_qwen.py` | Validates and optionally integrates only a complete 13-clip MP4/VTT set |

Raw generation outputs, downloaded models, virtual environments and caches are
excluded from Git by this folder's `.gitignore`. Only the two deliberate preview
recordings are preserved under `media/qwen3-preview/source/`.

## Check the current state

Run these commands from the repository root with Python 3.10 or newer:

```bash
python tools/qwen3/generate_batch.py
```

The default command is read-only and makes no network requests. It checks all
13 public-source hashes, all 65 cue texts, the sole spoken pronunciation change,
and any existing recording metadata. With this review branch's assets, it
reports two available recordings and 11 pending clips.

The source verification snapshot binds the approved text to the existing public
caption files. If those files have changed, generation stops until the source
and snapshot have been reviewed again.

## Resume generation after inference access is available

Use the service through its supported access mechanism. Once legitimate access
to the configured public endpoint is available, run:

```bash
python tools/qwen3/generate_batch.py --generate
```

This copies the two verified preview source recordings into the ignored
`tools/qwen3/generated/` working folder and requests only missing clips. It stops
at the first service error, does not retry automatically, and never replaces an
existing recording. An optional `--limit 1` restricts the run to one new request;
`--only while-loops` selects a particular pending clip.

The bundled client supports the demonstrated public endpoint. It does not store
credentials or automate sign-in. If access remains blocked, use the official
local inference implementation on suitable compute or another expressly
authorized Qwen endpoint, then review and record the resulting audio metadata.
Do not change service routes or accounts merely to evade a rejection or limit.

## Align and render

The renderer requires FFmpeg/ffprobe and the Python packages in
`alignment-requirements.txt`. The verified alignment environment uses Python
3.12. Install the packages in a virtual environment, then prepare
the local acoustic model. The commands below use a POSIX environment; on Windows,
use the virtual environment's `Scripts/python.exe` executable instead.

```bash
python -m venv tools/qwen3/.venv
tools/qwen3/.venv/bin/python -m pip install -r tools/qwen3/alignment-requirements.txt
tools/qwen3/.venv/bin/python tools/qwen3/prepare_alignment_models.py
tools/qwen3/.venv/bin/python tools/qwen3/render_qwen.py --generated-dir tools/qwen3/generated --out ../year9-qwen-rendered
```

For a review render of the two existing recordings, use
`--generated-dir media/qwen3-preview/source`. `--id for-loops` selects one clip.
No narration or transcript is uploaded by the local alignment stage. Its model
dependencies may need to be downloaded on the first run.

The renderer preserves the five teaching scenes and reading time, repositions
the baked highlight changes against the new words, and emits MP4, VTT, WAV and
per-clip alignment reports. Caption spelling stays unchanged. It checks the
original MP4 hashes before retiming, so render the complete set before applying
the integration step below. Its source timing data describes the original
recordings, not an already replaced Qwen video.

Check the actual recordings, scene cuts, phrase highlights and captions before
integrating. Word timings are estimates; inspect any flagged alignment. Keep
the renderer output outside the repository for the integration review.

## Review and integrate the complete set

The two-clip preview cannot be applied as the production replacement. Once all
13 clips have been generated and rendered, inspect the proposed text changes:

```bash
python tools/qwen3/integrate_qwen.py --repo . --rendered ../year9-qwen-rendered --show-diff
```

This dry run refuses incomplete or mismatched sets. It verifies the exact clip
IDs, identical displayed caption text, five ordered cues per clip, valid
durations, non-silent audio, H.264/AAC format and consistent manifests. It also
prepares new cache versions for videos, caption playback and downloads, plus
matching script versions and narration metadata.

Apply the complete validated set locally to prepare the full preview for review:

```bash
python tools/qwen3/integrate_qwen.py --repo . --rendered ../year9-qwen-rendered --apply
```

`--apply` stages and validates the replacements before touching the repository,
checks for concurrent source changes, and rolls back a failed replacement.
It does not commit, merge, push or publish. Publishing remains a separate action
after the user has reviewed the proposed replacement.
