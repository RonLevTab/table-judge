"""Ask every test question both ways and count who is right.

    python -m tablejudge.run judge   # the whole rulebook and log in one request
    python -m tablejudge.run search  # the same model with a search box
    python -m tablejudge.run score

Add "talk" for the second test, where the table talks naturally: python -m tablejudge.run judge talk
"""

from __future__ import annotations

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import campaign, judge, search
from .subq import SubQ, cost

OUT = Path("runs/eval")


def one(who: str, client: SubQ, log: list[str], number: int, q: dict) -> None:
    path = OUT / f"{number:02d}-{who}.json"
    if path.exists():
        return
    seen = log[: q["at"]]
    try:
        if who == "judge":
            result = judge.ask(client, seen, q["question"], tag=f"judge/{number}")
            result["calls"] = [result.pop("usage")]
        else:
            result = search.investigate(client, seen, q["question"], tag=f"search/{number}")
    except Exception as exc:  # one failed question must not stop the rest
        print(f"{number:02d} {who}: {type(exc).__name__}: {str(exc)[:200]}", flush=True)
        return
    OUT.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(q | result, indent=1), encoding="utf-8")
    mark = "right" if result["verdict"] == q["truth"] else "WRONG"
    print(f"{number:02d} {who:6s} {mark:5s} {result['seconds']:6.1f}s  {q['question']}", flush=True)


def score() -> None:
    for who in ("judge", "search"):
        rows = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(OUT.glob(f"*-{who}.json"))]
        if not rows:
            continue
        right = sum(r["verdict"] == r["truth"] for r in rows)
        seconds = sorted(r["seconds"] for r in rows)
        money = sum(cost(c) for r in rows for c in r["calls"])
        print(f"{who:6s} {right}/{len(rows)} right, median {seconds[len(seconds) // 2]:.0f}s, "
              f"${money / len(rows):.4f} a question")
        kinds = sorted({r["kind"] for r in rows})
        print("       " + ", ".join(
            f"{k} {sum(r['verdict'] == r['truth'] for r in rows if r['kind'] == k)}/{sum(r['kind'] == k for r in rows)}"
            for k in kinds))


def main() -> None:
    global OUT
    who = sys.argv[1] if len(sys.argv) > 1 else "score"
    talk = "talk" in sys.argv[2:]
    if talk:
        OUT = Path("runs/eval-talk")
    if who == "score":
        return score()
    log, questions = campaign.build(seed=11, natural=True) if talk else campaign.build()
    client = SubQ(idle_s=180, total_s=600)
    with ThreadPoolExecutor(max_workers=1 if who == "judge" else 3) as pool:
        for number, q in enumerate(questions):
            pool.submit(one, who, client, log, number, q)
    score()


if __name__ == "__main__":
    main()
