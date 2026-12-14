"""The recorded demonstration: earlier sessions, then a short scene spoken by AI voices.

    python -m tablejudge.demo speak   # voices -> runs/audio/, then Moonshine writes it down
    python -m tablejudge.demo rule    # the judge answers the questions in the scene
    python -m tablejudge.demo long 165   # a campaign of 165 sessions, about 3.2M tokens with the rules

Every voice is generated (see tablejudge/voices.py). Nobody is recorded.
"""

from __future__ import annotations

import json
import sys
import wave
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from . import campaign

AUDIO = Path("runs/audio")
HISTORY = Path("data/demo-history.txt")
LONG = Path("data/long-history.txt")
OUT = Path("data/demo.json")
SCENE = [
    ("DM", "Quick roll call before we go on. I am the Dungeon Master."),
    ("Mira", "Mira here. I am playing the cleric tonight."),
    ("Theo", "I am Theo, the wizard. I brought snacks, and I would like to set something on fire."),
    ("Bram", "This is Bram, the fighter. I have a sword, a shield, and no patience for locked doors."),
    ("DM", "The big ghoul lunges at you. Theo, you are up."),
    ("Theo", "Fireball on all of them. I am using a third level spell slot."),
    ("Bram", "Judge, does Theo still have a third level slot for that?"),
    ("DM", "All right then, moving on. It is your turn now, Bram."),
    ("Bram", "I drink a healing potion as a bonus action, then I attack twice."),
    ("Mira", "Judge, is Bram allowed to do that?"),
]


def play(after: int = 8) -> campaign.Table:
    """Play the campaign until a wizard has nothing left of third level, late in a long day after session `after`."""
    table = campaign.Table(seed=7)
    table.say("DM", campaign.HOUSE_RULE)
    table.say("DM", "And remember, you are all level five.")  # a real table knows this; slot counts depend on it
    for session in range(1, after + 5):
        table.say("DM", f"Right, everyone, session {session}. Where were we?")
        for fight in range(1, 8):
            table.chatter(table.r.randint(75, 150))
            if fight == 2 and session <= 5:
                table.find_item()
            table.fight()
            if session >= after and fight >= 4 and not table.slots["Theo"][3]:
                table.chatter(60)
                return table
            if fight % 3 == 0:
                table.rest(long=False)
        if session % 2 == 0:
            table.rest(long=True)
        table.say("DM", "Let us stop there for tonight.")
    raise SystemExit("no suitable moment in this campaign")


def history() -> list[str]:
    return play().log


def long(after: int) -> None:
    """A campaign of several years, to fill most of what SubQ reads at once. Not kept in the repository."""
    log = play(after).log
    nights = sum("Right, everyone, session" in line for line in log)
    first = datetime(2026, 12, 10, 19, 0) - timedelta(weeks=nights - 1)  # one night a week, ending last week
    LONG.write_text("\n".join(campaign.stamped(log, first)) + "\n", encoding="utf-8", newline="\n")
    print(f"{LONG}: {nights} game nights, {len(log):,} lines")


def speak() -> None:
    from . import listen, voices
    from .app import Session
    AUDIO.mkdir(parents=True, exist_ok=True)
    HISTORY.parent.mkdir(exist_ok=True)
    HISTORY.write_text("\n".join(campaign.stamped(history())) + "\n", encoding="utf-8", newline="\n")
    provider, people, clips, rate, marks, at = voices.chosen(), {}, [], voices.RATE, [], 0.0
    for who, text in SCENE:
        if who not in people:
            people[who] = voices.load(provider, who)
        clip = people[who](text)
        pause = np.zeros(int(rate * 0.9), np.float32)
        marks.append({"who": who, "said": text, "from": round(at, 2), "to": round(at + len(clip) / rate, 2)})
        at += (len(clip) + len(pause)) / rate
        clips += [clip, pause]
    scene = np.concatenate(clips)
    write(AUDIO / "scene.wav", scene, rate)
    session = Session(HISTORY.read_text(encoding="utf-8").splitlines())
    session.ask = lambda question: None
    listen.replay(listen.load(), scene.tolist(), rate, session.heard)
    heard = [{"speaker": x["speaker"], "who": session.name(x["speaker"]), "text": x["text"]} for x in session.live]
    for line, mark in zip(heard, marks):
        print(f"  {mark['who']:5s} heard as {line['who']:10s} {line['text']}")
    if len(heard) != len(marks):
        raise SystemExit(f"{len(marks)} lines spoken but {len(heard)} heard")
    save(marks=marks, heard=heard, voices=provider)


def write(path: Path, samples, rate: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype(np.int16).tobytes())


def save(**more) -> None:
    data = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    OUT.write_text(json.dumps(data | more, indent=1), encoding="utf-8", newline="\n")


def rule() -> None:
    """Feed the judge what Moonshine heard, not what was meant, exactly as the app does."""
    from .app import CALL, Session
    from .subq import SubQ
    data = json.loads(OUT.read_text(encoding="utf-8"))
    session = Session(HISTORY.read_text(encoding="utf-8").splitlines())
    session.client = SubQ(idle_s=180, total_s=600)
    rulings = []
    for n, (line, mark) in enumerate(zip(data["heard"], data["marks"])):
        session.heard(n, line["speaker"], line["text"])
        if CALL.match(line["text"]):
            while session.rulings[-1].get("waiting"):
                __import__("time").sleep(1)
            ruling = session.rulings[-1] | {"after_line": n}
            rulings.append(ruling)
            print(json.dumps({k: v for k, v in ruling.items() if k != "usage"}, indent=1))
    save(rulings=rulings, history=len(session.history),
         characters=session.state()["characters"])


if __name__ == "__main__":
    if sys.argv[1] == "long":
        long(int(sys.argv[2]))
    else:
        {"speak": speak, "rule": rule}[sys.argv[1]]()
