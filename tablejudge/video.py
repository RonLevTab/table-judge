"""Lay out the demonstration video: what is shown when, and the sound that goes with it.

    python -m tablejudge.video plan   # data/demo.json -> web/timeline.js and runs/audio/video.wav
"""

from __future__ import annotations

import json
import sys
import wave

import numpy as np

from . import voices
from .demo import AUDIO, OUT, write

RATE = voices.RATE


def plan() -> None:
    data = json.loads(OUT.read_text(encoding="utf-8"))
    with wave.open(str(AUDIO / "scene.wav"), "rb") as w:
        scene = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32767
    provider = data.get("voices", "kokoro")
    judge = voices.load(provider, "Judge")
    sound: list[np.ndarray] = []
    events: list[dict] = []

    def now() -> float:
        return sum(map(len, sound)) / RATE

    def quiet(seconds: float) -> None:
        sound.append(np.zeros(int(RATE * seconds), np.float32))

    def card(event: dict, seconds: float) -> None:
        """A title card: text only, held long enough to read."""
        events.append({"at": now(), **event})
        quiet(seconds)

    card({"type": "story", "small": "Game night. The eighth session of your adventure.",
          "big": "\u201cWait. Can you\neven do that?\u201d"}, 5.5)
    card({"type": "story", "small": "Did they already use that spell? Was there a house rule?", "big": "Nobody remembers."}, 5.5)
    card({"type": "title"}, 7)
    card({"type": "earlier", "lines": data["history"], "tokens": data["rulings"][0]["tokens"]}, 8)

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
            spoken = judge(f"{word} {ruling['why']}")
            events.append({"at": now(), "type": "ruling", **{k: ruling[k] for k in
                           ("verdict", "why", "quote", "page", "quoted", "said_at", "evidence", "seconds")}})
            sound.append(spoken)
            quiet(3.5)
    card({"type": "end", "credit": voices.CREDIT.get(provider, "")}, 6)
    track = np.concatenate(sound)
    write(AUDIO / "video.wav", track, RATE)
    (OUT.parent.parent / "web" / "timeline.js").write_text(
        "window.TIMELINE = " + json.dumps({"duration": len(track) / RATE, "events": events}) + ";\n", encoding="utf-8")
    print(f"{len(track) / RATE:.1f} seconds, {len(events)} events")


if __name__ == "__main__":
    {"plan": plan}[sys.argv[1]]()
