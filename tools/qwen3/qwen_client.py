"""Small Gradio REST client for the official Qwen3-TTS public demo.

No credentials, automatic retries, alternate services or publishing. Transient
event IDs and download URLs are used only in memory, never saved to metadata.
The public service may require sign-in or reject a request; callers must stop.
"""

from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import time
import urllib.parse
import urllib.request
import wave


ENDPOINT = "https://qwen-qwen3-tts.hf.space/gradio_api/call/generate_custom_voice"
MODEL_ID = "Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice"
DEFAULT_INSTRUCT = (
    "Speak in clear British English with a warm, natural, encouraging teacher voice. "
    "Use an easy, unhurried pace for a thirteen year old learning Python. "
    "Emphasise programming keywords clearly."
)
LESSON_INSTRUCT = (
    DEFAULT_INSTRUCT + " Pause naturally between the five short teaching steps. "
    "Use a calm conversational pace, about 150 words per minute, with clear short pauses after questions. "
    "Read only the supplied text. Do not add words."
)


def text_hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def inspect_wav(audio):
    if len(audio) < 44 or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
        raise ValueError("The returned data is not a complete WAV file.")
    with wave.open(io.BytesIO(audio), "rb") as wav:
        channels, rate, frames = wav.getnchannels(), wav.getframerate(), wav.getnframes()
        samples = wav.readframes(frames)
        if channels not in (1, 2) or not 8000 <= rate <= 96000 or frames < rate / 5:
            raise ValueError("Unexpected WAV format or empty recording.")
        if len(samples) != frames * channels * wav.getsampwidth():
            raise ValueError("The returned WAV is truncated.")
        if not any(samples):
            raise ValueError("The returned WAV contains only zero samples.")
    return {"sample_rate": rate, "channels": channels, "frames": frames,
            "duration": frames / rate, "bytes": len(audio),
            "sha256": hashlib.sha256(audio).hexdigest()}


def generate(text, output, instruct=LESSON_INSTRUCT, speaker="Ryan", model_size="1.7B",
             *, language="English", profile_id=None):
    """Submit one approved public lesson script and save validated WAV+metadata."""
    if not isinstance(text, str) or not 1 <= len(text) <= 5000:
        raise ValueError("Expected between 1 and 5,000 text characters.")
    if speaker != "Ryan" or model_size != "1.7B" or language != "English":
        raise ValueError("This reviewed pipeline is configured for English / Ryan / 1.7B only.")
    if profile_id is not None and (not isinstance(profile_id, str) or
            re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", profile_id) is None):
        raise ValueError("Unexpected narration profile ID.")
    if not isinstance(instruct, str) or not 1 <= len(instruct) <= 2000:
        raise ValueError("Unexpected narration instruction.")
    output = Path(output)
    if output.suffix.lower() != ".wav" or output.exists() or output.is_symlink():
        raise ValueError("Choose a new WAV output path; existing recordings are never overwritten.")
    started = time.monotonic()
    payload = {"data": [text, language, speaker, instruct, model_size]}
    request = urllib.request.Request(
        ENDPOINT, data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        event = json.load(response)
    event_id = event.get("event_id")
    if not isinstance(event_id, str) or not event_id.isalnum():
        raise RuntimeError("The Qwen demo returned no usable generation event.")
    current_event, result = "", None
    with urllib.request.urlopen(ENDPOINT + "/" + event_id, timeout=90) as response:
        for raw_line in response:
            line = raw_line.decode("utf-8").strip()
            if line.startswith("event:"):
                current_event = line[6:].strip()
            elif line.startswith("data:") and current_event in ("complete", "error"):
                data = json.loads(line[5:].strip())
                if current_event == "error":
                    detail = "no error details supplied" if data is None else str(data)
                    raise RuntimeError("Qwen demo rejected the request: " + detail)
                result = data
                break
    if not isinstance(result, list) or not result or not isinstance(result[0], dict):
        raise RuntimeError("The Qwen demo did not return a generated audio file.")
    download_url = result[0].get("url", "")
    parsed = urllib.parse.urlparse(download_url)
    if (parsed.scheme != "https" or parsed.netloc != "qwen-qwen3-tts.hf.space"
            or not parsed.path.startswith("/gradio_api/file=")):
        raise RuntimeError("The demo returned an unexpected audio download location.")
    with urllib.request.urlopen(download_url, timeout=45) as response:
        audio = response.read(20 * 1024 * 1024 + 1)
    if len(audio) > 20 * 1024 * 1024:
        raise RuntimeError("The generated file is unexpectedly large.")
    metadata = inspect_wav(audio)
    metadata.update({
        "model_id": MODEL_ID, "model_size": model_size, "speaker": speaker,
        "language": language, "input_sha256": text_hash(text),
        "instruction_sha256": text_hash(instruct),
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_wall_seconds": time.monotonic() - started,
    })
    if profile_id is not None:
        metadata["profile_id"] = profile_id
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix(".wav.partial")
    temporary.write_bytes(audio)
    temporary.replace(output)
    output.with_suffix(".metadata.json").write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )
    return metadata
