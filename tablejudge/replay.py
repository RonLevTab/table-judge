"""Cut the recorded demo down to the scene itself, for the replay website.

    python -m tablejudge.replay     # web/timeline.js and runs/audio/video.wav -> site/data.js and site/replay.mp3
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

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
    kept = []
    for e in events:
        if start <= e["at"] < end:
            moved = e | {"at": round(e["at"] - start, 2)}
            if "until" in moved:
                moved["until"] = round(moved["until"] - start, 2)
            if e["type"] == "ruling":
                moved["question"] = next(asked)["question"]
            kept.append(moved)
    credit = next(e for e in events if e["type"] == "end").get("credit", "")
    data = {"duration": round(end - start, 2), "earlier": earlier["lines"], "tokens": earlier["tokens"], "credit": credit,
            "events": kept}
    (SITE / "data.js").write_text("window.REPLAY = " + json.dumps(data) + ";\n", encoding="utf-8", newline="\n")
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-ss", str(start), "-t", str(end - start),
                    "-i", str(ROOT / "runs" / "audio" / "video.wav"), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
                    "-ar", "44100", "-b:a", "96k", str(SITE / "replay.mp3")], check=True)
    shutil.copy(ROOT / "web" / "media" / "table-judge.mp4", SITE / "table-judge.mp4")
    print(f"{data['duration']:.0f} seconds, {len(kept)} events")


if __name__ == "__main__":
    main()
