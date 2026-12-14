"""Cut the recorded demo down to the scene itself, for the replay website.

    python -m tablejudge.replay     # web/timeline.js -> site/data.js and site/replay.mp3

The recorded voices are for the videos only, so replay.mp3 is silence that the page uses as its clock.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

from .app import unstamped

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"


def main() -> None:
    raw = (ROOT / "web" / "timeline.js").read_text(encoding="utf-8")
    timeline = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
    events = timeline["events"]
    start = next(e["at"] for e in events if e["type"] == "line")
    end = next(e["at"] for e in events if e["type"] == "end")
    earlier = next(e for e in events if e["type"] == "earlier")
    asked = iter(json.loads((ROOT / "data" / "demo.json").read_text(encoding="utf-8"))["rulings"])
    _, when = unstamped((ROOT / "data" / "demo-history.txt").read_text(encoding="utf-8").splitlines())
    # The scene is played a week after the last of those nights, a few seconds into it for each line.
    night = datetime.strptime(when[-1], "%Y-%m-%d %H:%M").replace(hour=20, minute=10) + timedelta(days=7)
    when += [f"{night + timedelta(seconds=e['at'] - start):%Y-%m-%d %H:%M}" for e in events
             if e["type"] == "line" and start <= e["at"] < end]
    kept = []
    for e in events:
        if start <= e["at"] < end:
            moved = e | {"at": round(e["at"] - start, 2)}
            if "until" in moved:
                moved["until"] = round(moved["until"] - start, 2)
            if e["type"] == "ruling":
                moved["question"] = next(asked)["question"]
                moved["evidence"] = [x | {"when": when[x["n"] - 1]} for x in e["evidence"]]
                if e["said_at"]:
                    moved["said_when"] = when[e["said_at"] - 1]
            kept.append(moved)
    data = {"tonight": f"{night:%Y-%m-%d}", "duration": round(end - start, 2), "earlier": earlier["lines"], "tokens": earlier["tokens"],
            "credit": "This replay is silent. The video has the voices.", "events": kept}
    (SITE / "data.js").write_text("window.REPLAY = " + json.dumps(data) + ";\n", encoding="utf-8", newline="\n")
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=22050:cl=mono",
                    "-t", str(data["duration"]), "-b:a", "16k", str(SITE / "replay.mp3")], check=True)
    shutil.copy(ROOT / "web" / "media" / "table-judge.mp4", SITE / "table-judge.mp4")
    print(f"{data['duration']:.0f} seconds, {len(kept)} events")


if __name__ == "__main__":
    main()
