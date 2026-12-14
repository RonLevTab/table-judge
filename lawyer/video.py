"""Lay out the demonstration video: what is shown when, and the sound that goes with it.

    python -m lawyer.video plan   # data/demo.json -> web/timeline.js and runs/audio/video.wav
"""

from __future__ import annotations

import json
import sys
import wave

import numpy as np

from .demo import AUDIO, OUT, VOICES, write

RATE = 24000
JUDGE_VOICE = "kokoro_af_bella"
NARRATOR_VOICE = "kokoro_am_fenrir"


def plan() -> None:
    from moonshine_voice import TextToSpeech
    data = json.loads(OUT.read_text(encoding="utf-8"))
    with wave.open(str(AUDIO / "scene.wav"), "rb") as w:
        scene = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32767
    judge = TextToSpeech().language("en_us").voice(JUDGE_VOICE)
    judge.load()
    sound: list[np.ndarray] = []
    events: list[dict] = []

    def now() -> float:
        return sum(map(len, sound)) / RATE

    def quiet(seconds: float) -> None:
        sound.append(np.zeros(int(RATE * seconds), np.float32))

    narrator = TextToSpeech().language("en_us").voice(NARRATOR_VOICE)
    narrator.load()

    def card(event: dict, spoken: str, at_least: float) -> None:
        """A title card, read aloud, and held long enough to read twice."""
        events.append({"at": now(), **event})
        start = now()
        quiet(0.5)
        samples, rate = narrator.synthesize(spoken)
        assert rate == RATE
        sound.append(np.asarray(samples, np.float32))
        quiet(max(0.8, at_least - (now() - start)))

    card({"type": "story", "small": "Game night. The eighth session of your adventure.",
          "big": "\u201cWait. Can you\neven do that?\u201d"},
         "Game night. The eighth session. Wait. Can you even do that?", 5)
    card({"type": "story", "small": "Did they already use that spell? Was there a house rule?", "big": "Nobody remembers."},
         "Did they already use that spell? Was there a house rule? Nobody remembers.", 5)
    card({"type": "title"}, "So just ask. Judge, was that legal? Rules Lawyer has been listening to your game.", 5)
    card({"type": "earlier", "lines": data["history"], "tokens": data["rulings"][0]["tokens"]},
         "It already heard your earlier sessions. All of it, and the whole rulebook, goes into every question.", 6)

    waiting = {r["after_line"]: r for r in data["rulings"]}
    for n, (line, mark) in enumerate(zip(data["heard"], data["marks"])):
        clip = scene[int(mark["from"] * RATE): int(mark["to"] * RATE)]
        events.append({"at": now(), "until": now() + len(clip) / RATE, "type": "line",
                       "who": line["who"], "text": line["text"]})
        sound.append(clip)
        quiet(0.6)
        if ruling := waiting.get(n):
            events.append({"at": now(), "type": "thinking", "took": ruling["seconds"]})
            quiet(2.2)
            word = {"yes": "Yes.", "no": "No.", "unclear": "I can't tell."}[ruling["verdict"]]
            spoken, rate = judge.synthesize(f"{word} {ruling['why']}")
            assert rate == RATE
            events.append({"at": now(), "type": "ruling", **{k: ruling[k] for k in
                           ("verdict", "why", "quote", "page", "quoted", "said_at", "evidence", "seconds")}})
            sound.append(np.asarray(spoken, np.float32))
            quiet(3.5)
    card({"type": "end"}, "Rules Lawyer. It was listening.", 5)
    track = np.concatenate(sound)
    write(AUDIO / "video.wav", track, RATE)
    (OUT.parent.parent / "web" / "timeline.js").write_text(
        "window.TIMELINE = " + json.dumps({"duration": len(track) / RATE, "events": events}) + ";\n", encoding="utf-8")
    print(f"{len(track) / RATE:.1f} seconds, {len(events)} events")


if __name__ == "__main__":
    {"plan": plan}[sys.argv[1]]()
