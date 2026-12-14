"""The AI voices in the demonstration: free Kokoro voices, or ElevenLabs if you ask for it.

    TABLEJUDGE_VOICES=elevenlabs   needs ELEVENLABS_API_KEY (in the environment or .env) and ffmpeg

The app itself always speaks with a Kokoro voice. This only changes the recorded demonstration.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path
from typing import Callable

import httpx
import numpy as np

RATE = 24000
CACHE = Path("runs/audio/eleven")
MODEL = "eleven_v3"
KOKORO = {"DM": "kokoro_am_michael", "Mira": "kokoro_af_heart", "Theo": "kokoro_am_puck",
          "Bram": "kokoro_am_onyx", "Judge": "kokoro_af_bella", "Narrator": "kokoro_am_fenrir"}
# ElevenLabs' ready-made voices by their fixed ids: Eric, Laura, Liam, Bill, Jessica, Brian.
ELEVEN = {"DM": "cjVigY5qzO86Huf0OWal", "Mira": "FGY2WhTYpPnrIDTdsKH5", "Theo": "TX3LPaxmHKxFdv7VOQHJ",
          "Bram": "pqHfZKP75CvOlQylNhV4", "Judge": "cgSgspJ2msm6clMCkdW9", "Narrator": "nPczCjzI2devNBz1zQrb"}
# The listener has to tell the players apart, so two of them are moved a semitone further from each other.
NUDGE = {"DM": 0, "Mira": 0, "Theo": 1, "Bram": -1}
CREDIT = {"elevenlabs": "Demo voices by elevenlabs.io. The app itself speaks with a free local voice."}

Voice = Callable[[str], np.ndarray]


def chosen() -> str:
    return os.environ.get("TABLEJUDGE_VOICES") or "kokoro"


def load(provider: str, role: str) -> Voice:
    """A function that turns a sentence into sound at RATE, in one person's voice."""
    if provider == "elevenlabs":
        key = api_key()
        if role in NUDGE:  # a player: these lines are transcribed, so short pauses and distinct voices matter
            return lambda text: shift(tighten(eleven(key, ELEVEN[role], text)), NUDGE[role])
        return lambda text: eleven(key, ELEVEN[role], text)
    if provider != "kokoro":
        raise SystemExit(f"unknown voices: {provider}")
    from moonshine_voice import TextToSpeech
    tts = TextToSpeech().language("en_us").voice(KOKORO[role])
    tts.load()

    def speak(text: str) -> np.ndarray:
        samples, rate = tts.synthesize(text)
        assert rate == RATE
        return np.asarray(samples, np.float32)

    return speak


def tighten(a: np.ndarray, longest: float = 0.22) -> np.ndarray:
    """Cap the pauses inside a line and pad its ends, so the listener takes it as one person's turn."""
    step = int(RATE * 0.02)
    blocks = [a[i:i + step] for i in range(0, len(a), step)]
    quiet = [float(np.sqrt(np.mean(b ** 2))) < 0.008 for b in blocks]
    loud = [i for i, q in enumerate(quiet) if not q]
    if not loud:
        return a
    kept, run = [], 0
    for i in range(loud[0], loud[-1] + 1):
        run = run + 1 if quiet[i] else 0
        if run * 0.02 <= longest:
            kept.append(blocks[i])
    return np.concatenate([np.zeros(int(RATE * 0.3), np.float32), *kept, np.zeros(int(RATE * 0.6), np.float32)])


def shift(a: np.ndarray, semitones: float) -> np.ndarray:
    """Raise or lower a voice without changing how long it lasts."""
    if not semitones:
        return a
    f = 2 ** (semitones / 12)
    return ffmpeg(["-f", "f32le", "-ar", str(RATE), "-ac", "1", "-i", "-", "-af",
                   f"asetrate={int(RATE * f)},aresample={RATE},atempo={1 / f:.4f}"], a.astype(np.float32).tobytes())


def ffmpeg(args: list[str], data: bytes | None = None) -> np.ndarray:
    """Run ffmpeg and read the sound it writes, as samples."""
    done = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", *args, "-f", "f32le", "-ac", "1", "-"],
                          input=data, capture_output=True, check=True)
    return np.frombuffer(done.stdout, np.float32)


def api_key() -> str:
    key, env = os.environ.get("ELEVENLABS_API_KEY", ""), Path(".env")
    if not key and env.exists():
        for line in env.read_text(encoding="utf-8-sig").splitlines():
            name, _, value = line.partition("=")
            if name.strip() == "ELEVENLABS_API_KEY":
                key = value.strip().strip("\"'")
    if not key:
        raise SystemExit("no ElevenLabs key: put it after ELEVENLABS_API_KEY= in .env")
    return key


def eleven(key: str, voice_id: str, text: str) -> np.ndarray:
    # Kept on disk, so running again costs no credits and gives the same sound.
    clip = CACHE / (hashlib.sha1(f"{voice_id}|{MODEL}|{text}".encode()).hexdigest()[:16] + ".mp3")
    if not clip.exists():
        r = httpx.post(f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}", headers={"xi-api-key": key},
                       params={"output_format": "mp3_44100_128"}, json={"text": text, "model_id": MODEL}, timeout=120)
        if r.status_code != 200:
            raise SystemExit(f"ElevenLabs said HTTP {r.status_code}: {r.text[:300].replace(key, '***')}")
        CACHE.mkdir(parents=True, exist_ok=True)
        clip.write_bytes(r.content)
    samples = ffmpeg(["-i", str(clip), "-ar", str(RATE)])
    level = float(np.sqrt(np.mean(samples ** 2))) or 1.0
    gain = min(0.1 / level, 0.95 / (float(np.abs(samples).max()) or 1.0))  # even loudness between voices
    return samples * np.float32(gain)
