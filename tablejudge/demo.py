"""The demonstration game: a made-up campaign, and the judge's answers about it.

    python -m tablejudge.demo rule       # the judge answers the questions in data/demo.json
    python -m tablejudge.demo long 165   # a campaign of 165 sessions, about 3.2M tokens with the rules
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from . import campaign

HISTORY = Path("data/demo-history.txt")
LONG = Path("data/long-history.txt")
OUT = Path("data/demo.json")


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
        {"rule": rule}[sys.argv[1]]()
