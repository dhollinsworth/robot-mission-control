# British English narration profile

Prepared on 7 December 2026 after the user approved the two Ryan previews and
requested British English. This folder contains a proposed delivery profile;
it does not contain a newly generated or verified British recording.

## Ready to use

`british-english-v1.json` provides two exact instruction strings:

- `custom_voice.instruct` requests a neutral British accent from the existing
  Ryan voice while keeping its warm, calm teaching delivery.
- `voice_design.instruct` describes an original British male teacher voice.
  It includes the full for-loop script as a reference text so the result can
  be compared with the existing preview.

Set Qwen's language field to **English**. `en-GB` in the profile records the
requested locale; it is not a documented replacement for Qwen's language
argument. British accent control is requested through the instruction.

## Recommended sequence

Start with one Ryan comparison using the stronger instruction. The previous
previews already requested British English in general terms, so merely selecting
English or retaining the previous prompt would not establish the new accent
requirement. Listen to the comparison for the intended neutral British delivery.

If Ryan does not produce the required accent, use the documented
**VoiceDesign → reusable Base voice-clone prompt** workflow. Design one original
British voice, save that reference and its exact transcript, and reuse it for
the lessons. Designing each clip independently can produce different voices.
The reuse approach is intended to support consistency; listening still decides
whether the accent and tone meet the request.

This workflow creates its own synthetic reference. It does not require the
user's voice or another provider's existing voice recording.

## Wording and pronunciation

`cue-language-review.json` records the review of all 13 clips and 65 cues.
No lesson wording changes are required for British English:

- The sensor script already uses **water vapour**.
- The loop script already uses **afterwards**.
- Spoken whole numbers already include **and**, where relevant.
- Preserve **program** for a computer program, all Python keywords, example
  identifiers, letter names and numerical values.
- Keep the existing **four loop** spoken-only correction. Captions and code
  continue to display **for loop**.

The change concerns the spoken accent. Do not insert phonetic spellings into
the displayed teaching text merely to make a voice sound British.

## Generate a separate profile batch

`generate_batch.py --profile` selects the `custom_voice` settings and checks
recordings against that profile's ID, model and exact instruction hash. Do not
edit historical metadata hashes or rename previous recordings as
British-verified output.

Run the profile's validation without contacting Qwen:

```bash
python tools/qwen3/generate_batch.py --profile tools/qwen3/profiles/british-english-v1.json
```

It reports zero British-profile recordings and all thirteen pending while the
original two previews remain available under the default configuration.
The new default output folder is
`tools/qwen3/generated-british-english-v1/` and is excluded from Git.
An explicit `--out` folder is also supported; conflicting settings or recording
metadata are rejected before generation.

Once legitimate generation access is available, use the same command with
`--generate --only for-loops --limit 1` for the first comparison. The output
folder keeps its own `generation-profile.json`, per-recording metadata,
`progress.json` and any `stop.json`; the historical `generation-status.json`
is not modified. No automatic retries occur.

After the selected profile sounds right, generate the consistent complete
13-clip set and run the existing alignment and integration checks. A changed
instruction or voice requires new recordings for the original two clips as
well. All thirteen must be present before integration.

For VoiceDesign, the current REST client only calls `generate_custom_voice`.
It cannot be made into a VoiceDesign client by changing the speaker value.
Use the official `generate_voice_design` and `generate_voice_clone` APIs or the
corresponding supported demo modes. Save the chosen reference WAV's hash and
its exact transcript in the new profile metadata. The official local package
can reuse `create_voice_clone_prompt` once for many new lines.

This folder does not submit a request, provision compute, change credentials,
update the live player or publish anything. The earlier review-before-publish
requirement remains in place.

## Sources

- [Official CustomVoice API and speaker descriptions](https://github.com/QwenLM/Qwen3-TTS#custom-voice-generate).
- [Official VoiceDesign API](https://github.com/QwenLM/Qwen3-TTS#voice-design).
- [Official design-then-clone workflow](https://github.com/QwenLM/Qwen3-TTS#voice-design-then-clone).

The official list describes Ryan as an English voice; it does not designate a
British accent. Qwen documents instruction control for the 1.7B CustomVoice
model and a design-then-clone workflow for a reusable designed voice. The
recommendation above applies those features to this project's British English
request and does not represent a verified accent result.
