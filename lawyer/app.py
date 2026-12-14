"""The table: what has been said, who said it, and what the judge ruled.

    python -m lawyer.app                              # listen on the microphone
    python -m lawyer.app --history data/campaign.txt  # with earlier sessions already known

Open http://127.0.0.1:8770. The key stays in this program; the page never sees it.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import judge, rules
from .subq import SubQ

WEB = Path(__file__).resolve().parent.parent / "web"
CALL = re.compile(r"^\W*(?:hey |okay |ok |so )?judge\b[\s,.:!?-]*(.*)$", re.IGNORECASE)

# How a player introduces themselves at the start: "Mira here", "I am Theo, the wizard", "I am the Dungeon Master".
CLASSES = "barbarian|bard|cleric|druid|fighter|monk|paladin|ranger|rogue|sorcerer|warlock|wizard"
INTRODUCTIONS = [
    re.compile(rf"^(?:and )?(?:i am|i'm|this is) (\w+),? (?:the |your )?(?:{CLASSES})\b", re.IGNORECASE),
    re.compile(r"^(\w+) here\b", re.IGNORECASE),
]


def introduced(text: str) -> str | None:
    text = text.replace(",", "")  # dictation puts commas in odd places
    if re.search(r"\bi am (?:the |your )?(?:dungeon master|game master)\b", text, re.IGNORECASE):
        return "DM"
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        for pattern in INTRODUCTIONS:
            if found := pattern.match(sentence):
                name = found.group(1)
                return name.capitalize()
    return None


class Session:
    def __init__(self, history: list[str]):
        self.history = history
        # Players already named in earlier sessions, to catch a misheard name ("Bran" for Bram).
        self.known = {line.split(":", 1)[0] for line in history if ":" in line}
        self.live: list[dict] = []  # {id, speaker, text}
        self.names: dict[int, str] = {}  # names typed in by hand
        self.rulings: list[dict] = []
        self.lock = threading.Lock()
        self.client = None

    def name(self, speaker: int | None) -> str:
        if speaker is None:
            return "Someone"
        if speaker in self.names:
            return self.names[speaker]
        # Read off the lines as they stand now: who is speaking gets revised as more of each voice is heard.
        for x in self.live:
            if x["speaker"] == speaker and (who := introduced(x["text"])):
                return next(iter(difflib.get_close_matches(who, self.known, n=1, cutoff=0.7)), who)
        return f"Speaker {speaker + 1}"

    def log(self) -> list[str]:
        with self.lock:
            return self.history + [f"{self.name(x['speaker'])}: {x['text']}" for x in self.live]

    def heard(self, line_id: int, speaker: int | None, text: str) -> None:
        with self.lock:
            for x in self.live:
                if x["id"] == line_id:
                    x["speaker"], x["text"] = speaker, text
                    return
            self.live.append({"id": line_id, "speaker": speaker, "text": text})
        if called := CALL.match(text):  # "Judge, was that legal?"
            said = re.sub(r"^'s\b", "Is", called.group(1))  # "Judge's Bram allowed" is "Judge, is Bram allowed"
            self.ask(f"{self.name(speaker)} asks: {said or 'Was that last move legal?'}")

    def ask(self, question: str) -> None:
        log = self.log()
        ruling = {"question": question, "waiting": True, "after": len(log)}
        with self.lock:
            self.rulings.append(ruling)

        def work() -> None:
            try:
                self.client = self.client or SubQ(idle_s=180, total_s=600)
                asked = ("Judge the question below. If it asks whether a move was allowed, 'yes' means allowed.\n" + question)
                result = judge.ask(self.client, log, asked)
                result["tokens"] = result.pop("usage", {}).get("prompt_tokens")
                result["evidence"] = [{"n": n, "text": log[n - 1]} for n in result["lines"]]
                ruling.update(result, waiting=False)
            except Exception as exc:
                ruling.update(waiting=False, verdict="unclear", why=f"The judge could not be reached: {exc}"[:200])

        threading.Thread(target=work, daemon=True).start()

    def state(self) -> dict:
        with self.lock:
            live = [{"n": len(self.history) + i + 1, "speaker": x["speaker"], "who": self.name(x["speaker"]),
                     "text": x["text"]} for i, x in enumerate(self.live)]
        return {"history": len(self.history), "lines": live, "rulings": self.rulings,
                "characters": len(rules.text()) + sum(map(len, self.history))}


def local(host: str, origin: str | None) -> bool:
    """Is this our own page talking? Refuses other sites reaching the server through the visitor's browser."""
    return host.rsplit(":", 1)[0] in ("127.0.0.1", "localhost") and (not origin or origin == f"http://{host}")


def serve(session: Session, port: int) -> None:
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(WEB), **kwargs)

        def _local(self) -> bool:
            return local(self.headers.get("Host", ""), self.headers.get("Origin"))

        def do_GET(self):
            if not self._local():
                return self.send_error(403)
            if self.path == "/state":
                return self._send(session.state())
            return super().do_GET()

        def do_POST(self):
            if not self._local() or self.headers.get_content_type() != "application/json":
                return self.send_error(403)
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            if self.path == "/ask":
                session.ask(str(body.get("question") or "Was that last move legal?")[:500])
            elif self.path == "/name":
                session.names[int(body["speaker"])] = str(body["name"])[:30]
            else:
                return self.send_error(404)
            return self._send({"ok": True})

        def _send(self, value):
            data = json.dumps(value).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    print(f"Rules Lawyer is on http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--history", help="a text file of earlier sessions, one 'Name: words' line each")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--no-mic", action="store_true", help="type questions only")
    args = parser.parse_args()
    history = Path(args.history).read_text(encoding="utf-8").splitlines() if args.history else []
    session = Session(history)
    if not args.no_mic:
        from . import listen
        listen.microphone(session.heard)
        print("Listening. Say 'Judge, ...' to ask.", flush=True)
    serve(session, args.port)


if __name__ == "__main__":
    main()
