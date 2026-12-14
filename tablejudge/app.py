"""The table: what has been said, who said it, and what the judge ruled.

    python -m tablejudge.app                              # listen on the microphone
    python -m tablejudge.app --history data/campaign.txt  # with earlier sessions already known
    python -m tablejudge.app --rules mygame.pdf           # another game: a PDF, text file or web link

Open http://127.0.0.1:8770. The key stays in this program; the page never sees it.
"""

from __future__ import annotations

import argparse
import base64
import difflib
import json
import re
import threading
import time
from collections import Counter
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import judge, pdf, rules
from .subq import SubQ

WEB = Path(__file__).resolve().parent.parent / "web"
DEMO = WEB.parent / "data"  # the demonstration game and the answers saved with it
# Moonshine often corrects who spoke about a second after a line ends, so a spoken question waits this long.
SETTLE = 1.5
CALL = re.compile(r"^\W*(?:hey |okay |ok |so )?judge\b[\s,.:!?-]*(.*)$", re.IGNORECASE)

# How a player introduces themselves at the start: "Mira here", "I am Theo, the wizard", "I am the Dungeon Master".
CLASSES = "barbarian|bard|cleric|druid|fighter|monk|paladin|ranger|rogue|sorcerer|warlock|warrior|wizard"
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


CREDITS = (f"{rules.ATTRIBUTION}\n\nSpeech recognition and speaker identification: Moonshine Voice by Moonshine AI "
           "(MIT licence).\nNot affiliated with or endorsed by Wizards of the Coast, Moonshine AI or Subquadratic.\n")
RULE = "Table rule"  # who a rule written down by hand is from, in the log
CHARS_PER_TOKEN = 3.73  # measured on the demonstration's requests, from 0.5M to 3.5M tokens
WINDOW = 4_000_000  # tokens SubQ Savant reads in one request (docs.subq.ai, models)
FULL = 0.9  # past this share of the window, older sessions are summarized before the next question
KEPT_NIGHTS = 2  # the latest game nights are never summarized
HISTORY_LIMIT = 3 * rules.LIMIT  # characters of earlier sessions that can be added to one game
CHUNK = 2 * rules.LIMIT  # characters summarized in one request, so that rules and lines fit the window

SEAT = "At the table: "  # how a saved log names a player: "At the table: Theo, wizard"


def seated(lines: list[str]) -> tuple[list[str], list[dict]]:
    """A saved log's lines, and apart from them the players it names."""
    said, players = [], []
    for line in lines:
        if line.startswith(SEAT):
            name, _, role = line[len(SEAT):].partition(", ")
            players.append({"name": name, "role": role})
        else:
            said.append(line)
    return said, players


def short(text: str, most: int = 90) -> str:
    """The start of what was said, for the ticker: whole sentences while they fit."""
    out = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        if len(out) + len(sentence) > most:
            break
        out += f"{sentence} "
    return out.strip() or text[:most].rsplit(" ", 1)[0] + "…"


def chunks(lines: list[str], most: int) -> list[list[str]]:
    """The lines in pieces of at most this many characters."""
    out, size = [[]], 0
    for line in lines:
        if out[-1] and size + len(line) > most:
            out.append([])
            size = 0
        out[-1].append(line)
        size += len(line)
    return out


def speakers_in(lines: list[str]) -> set[str]:
    return {line.split(":", 1)[0] for line in lines if ":" in line} - {RULE}


def amount(tokens: float) -> str:
    if tokens >= 1_000_000:
        return f"{tokens / 1_000_000:.1f}M"
    return f"{tokens / 1000:.0f}K" if tokens >= 1000 else f"{tokens:.0f}"


def played(times: list[str | None]) -> tuple[int, int]:
    """Game nights in these times, and the minutes played: each night from its first line to its last."""
    nights: dict[str, list[int]] = {}
    for when in times:
        if when:
            nights.setdefault(when[:10], []).append(int(when[11:13]) * 60 + int(when[14:16]))
    return len(nights), sum(max(x) - min(x) for x in nights.values())


# A saved log keeps when each line was said, in front of it: "[2026-12-14 20:14] Theo: I cast Web."
STAMP = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d)\]\s*")


def unstamped(lines: list[str]) -> tuple[list[str], list[str | None]]:
    """What was said, and when (None for a line without a time). The judge is sent only what was said."""
    found = [STAMP.match(line) for line in lines]
    return ([line[m.end():] if m else line for line, m in zip(lines, found)],
            [m.group(1) if m else None for m in found])


def now() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


class Session:
    def __init__(self, history: list[str], book: rules.Book | None = None):
        self.book = book or rules.dnd()
        history, self.roster = seated(history)
        self.history, self.when = unstamped(history)
        # Players already named in earlier sessions, to catch a misheard name ("Bran" for Bram).
        self.known = speakers_in(self.history)
        self.live: list[dict] = []  # {id, speaker, text, when}
        self.names: dict[int, str] = {}  # names typed in by hand
        self.rulings: list[dict] = []
        self.report: dict | None = None
        self.books = {b.title: b for b in (rules.dnd(), self.book)}  # every game loaded, for the menu
        self.mic = None  # Moonshine's microphone, once it has been turned on
        self.starting, self.mic_error = False, ""
        self.enrolling, self.enrolled = None, 0  # the player whose voice is being learnt
        self.warm_done, self.warmed_at = threading.Event(), float("-inf")  # reading ahead for the next question
        self.warm_done.set()
        self.written = 0  # rules written by hand, to number them
        self.counted: tuple = (None,)  # what has been counted in the earlier sessions, see earlier()
        self.summary: dict | None = None  # {lines, covers}: notes sent in place of the oldest lines
        self.shrinking, self.shrink_error = False, ""
        self.shrink_lock = threading.Lock()
        self.shelf: dict[str, tuple] = {}  # the games put away, so that switching back loses nothing
        self.lock = threading.Lock()
        self.client = None
        self.listening = False  # true once the microphone is on, so the page can say so
        self.level = 0.0  # how loud the microphone is right now, 0 to 1
        self.saying = ""  # the words of a line that is still being spoken

    def use(self, book: rules.Book) -> None:
        """Change games. Each game keeps its own log; a game not seen before starts with an empty one."""
        with self.lock:
            self.shelf[self.book.title] = (self.history, self.live, self.names, self.rulings, self.known, self.when,
                                           self.report, self.roster, self.summary)
            self.books[book.title] = book
            self.book = book
            (self.history, self.live, self.names, self.rulings, self.known, self.when, self.report,
             self.roster, self.summary) = self.shelf.pop(book.title, ([], [], {}, [], set(), [], None, [], None))
            self.enrolling, self.warmed_at = None, float("-inf")
        if self.listening:
            self.warm()

    def clear(self) -> None:
        """Forget the game being played: what was said, the rulings, the report and the players. Other games stay."""
        with self.lock:
            self.history, self.when, self.live, self.names, self.rulings = [], [], [], {}, []
            self.known, self.report, self.roster, self.summary = set(), None, [], None
            self.enrolling, self.warmed_at, self.written = None, float("-inf"), 0

    def load_demo(self) -> None:
        """Put the demonstration game in memory: a made-up campaign, one recorded scene, and what SubQ Savant
        answered about them earlier, all from data/. Nothing is sent, and no key is needed to look."""
        history = (DEMO / "demo-history.txt").read_text(encoding="utf-8")
        scene = json.loads((DEMO / "demo.json").read_text(encoding="utf-8"))
        report = json.loads((DEMO / "demo-report.json").read_text(encoding="utf-8"))
        if self.book.title != rules.dnd().title:
            self.use(rules.dnd())
        self.clear()
        self.add_session(history)
        for name, role in (("Theo", "wizard"), ("Bram", "fighter"), ("Mira", "cleric")):
            self.add_player(name, role)
        start = time.time() - 20 * len(scene["heard"])
        stamp = lambda t: time.strftime("%Y-%m-%d %H:%M", time.localtime(t))
        earlier = len(self.history)
        with self.lock:
            # One example house rule, written down before the scene. Negative numbers cannot clash with the microphone's.
            self.written = 1
            self.live = [{"id": -1, "speaker": None, "who": RULE, "when": stamp(start - 60),
                          "text": "Flanking an enemy gives you advantage on melee attacks."}]
            self.live += [{"id": -100 - i, "speaker": x["speaker"], "text": x["text"], "when": stamp(start + 20 * i)}
                          for i, x in enumerate(scene["heard"])]
        times = self.times()
        moved = lambda n: n + (n > earlier)  # the rule put the scene's lines one further down
        for r in scene["rulings"]:
            evidence = [e | {"n": moved(e["n"]), "when": times[moved(e["n"]) - 1]} for e in r["evidence"]]
            shown = r | {"after": r["after"] + 1, "lines": [moved(n) for n in r["lines"]], "evidence": evidence}
            if r.get("said_at"):
                shown["said_when"] = times[r["said_at"] - 1]
            self.rulings.append(shown)
        self.report = report
        if self.listening:
            self.warm()

    def add_session(self, text: str) -> int:
        """Lines of an earlier session, one 'Name: words' each, placed before what has been said today."""
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            raise ValueError("That file has no lines in it.")
        lines, players = seated(lines)
        for player in players:
            self.add_player(player["name"], player["role"])
        said, when = unstamped(lines)
        with self.lock:
            if sum(map(len, self.history)) + sum(map(len, said)) > HISTORY_LIMIT:
                raise ValueError("That is more than one game can hold.")
            self.history = self.history + said
            self.when = self.when + when
            self.known = self.known | speakers_in(said)
        return len(lines)

    def switch_mic(self, on: bool) -> None:
        """Turn the listening on or off. The first time, Moonshine's models are loaded, which takes a while."""
        with self.lock:
            if self.starting or on == self.listening:
                return
            self.starting, self.mic_error = on, ""
        if not on:
            self.mic.pause()
            self.listening, self.level, self.saying = False, 0.0, ""
            return

        def work() -> None:
            try:
                if self.mic is None:
                    from . import listen
                    self.mic = listen.microphone(self.heard, saying=self.hearing, level=self.loud)
                else:
                    self.mic.resume()
                self.listening = True
                self.warm()
            except Exception as exc:
                self.mic_error = f"The microphone could not be started: {exc}"[:200]
            finally:
                self.starting = False

        threading.Thread(target=work, daemon=True).start()

    def warm(self) -> None:
        """Have SubQ read the rules and the log before anyone asks, so that the first answer is quick.

        It is the reading the first question would have done and paid for; after it, that part is in SubQ's cache."""
        with self.lock:
            if not self.warm_done.is_set() or time.monotonic() - self.warmed_at < 300:
                return
            self.warm_done.clear()
        book = self.book

        def work() -> None:
            try:
                self.client = self.client or SubQ(idle_s=180, total_s=600)
                kept = self.sent(self.log(), self.times())[0]
                judge.ask(self.client, kept + self.table_note(), "Nothing is asked yet. Answer 'unclear'.", book=book, tag="warm")
                self.warmed_at = time.monotonic()
            except Exception:
                pass  # the first question does the reading instead, and says what is wrong
            finally:
                self.warm_done.set()

        threading.Thread(target=work, daemon=True).start()

    def enroll(self, name: str) -> int:
        """Learn a listed player's voice: the next full sentence heard is theirs. An empty name stops waiting."""
        name = " ".join(name.split()).replace(",", "")[:30]
        with self.lock:
            if not name:
                if self.enrolling and not self.enrolling["done"]:
                    self.enrolling = None
                return 0
            player = next((p for p in self.roster if p["name"].casefold() == name.casefold()), None)
            if not player:
                raise ValueError("Add the player first.")
            self.enrolled += 1
            self.enrolling = {"id": self.enrolled, "name": player["name"], "before": {x["id"] for x in self.live},
                              "line": None, "voice": None, "heard": "", "done": False}
        if not self.listening:
            self.switch_mic(True)
        return self.enrolled

    def learn(self, line_id: int, speaker: int | None, text: str) -> None:
        """While a voice is being learnt, the first full sentence said gives that voice the player's name."""
        lesson = self.enrolling
        if (not lesson or speaker is None or line_id in lesson["before"] or lesson["line"] not in (None, line_id)
                or len(text.split()) < 3):
            return
        if lesson["voice"] not in (None, speaker) and self.names.get(lesson["voice"]) == lesson["name"]:
            del self.names[lesson["voice"]]  # who spoke was corrected a moment after the sentence ended
        self.names[speaker] = lesson["name"]
        lesson.update(line=line_id, voice=speaker, heard=text, done=True)

    def players(self) -> list[dict]:
        """Whose voices have been heard tonight."""
        lines = Counter(x["speaker"] for x in list(self.live) if x["speaker"] is not None)
        return [{"speaker": s, "name": self.name(s), "lines": n} for s, n in sorted(lines.items())]

    def add_player(self, name: str, role: str = "") -> None:
        """Put a player on the list. Adding the same name again corrects the character."""
        name, role = " ".join(name.split()).replace(",", "")[:30], " ".join(role.split())[:40]
        if not name:
            raise ValueError("Write the player's name first.")
        with self.lock:
            others = [p for p in self.roster if p["name"].casefold() != name.casefold()]
            self.roster = [*others, {"name": name, "role": role}]

    def remove_player(self, name: str) -> None:
        with self.lock:
            self.roster = [p for p in self.roster if p["name"] != name]

    def table_note(self) -> list[str]:
        """The player list as the judge is told it, after the log so that no line number moves."""
        listed = ", ".join(f"{p['name']} ({p['role']})" if p["role"] else p["name"] for p in self.roster)
        return [f"{SEAT}{listed}."] if listed else []

    def ruled_note(self) -> list[str]:
        """What the judge has ruled tonight, so that the report does not call it open."""
        with self.lock:
            done = [r for r in self.rulings if not r.get("waiting") and "lines" in r]
        return [f"The judge ruled '{r['verdict']}' on \"{r['question']}\": {r['why']}" for r in done]

    def news(self) -> list[dict]:
        """The last things that happened: tonight's moves and rulings, or else how the last night ended."""
        history, items = self.history, []
        with self.lock:
            live, rulings = list(self.live), list(self.rulings)
        for i, x in enumerate(live):
            n = len(history) + i + 1
            if not CALL.match(x["text"]) and not introduced(x["text"]):
                who = "New rule" if x.get("who") == RULE else self.who(x)
                items.append({"who": who, "text": short(x["text"]), "when": x["when"], "verdict": ""})
            items += [{"who": "Judge", "text": short(r["why"]), "when": x["when"], "verdict": r["verdict"]}
                      for r in rulings if r.get("after") == n and not r.get("waiting")]
        if not items:
            for line, when in zip(history[-12:], self.when[-12:]):
                who, colon, said = line.partition(": ")
                if colon and not introduced(said):
                    items.append({"who": who, "text": short(said), "when": when, "verdict": ""})
        return items[-8:]

    def sent(self, log: list[str], times: list[str | None]) -> tuple[list[str], list[str | None], int, int]:
        """The log as the judge is sent it, and when each line was said. Also how many notes stand at its start,
        and how many lines of the whole log they replace."""
        if not self.summary:
            return log, times, 0, 0
        notes, covers = self.summary["lines"], self.summary["covers"]
        return notes + log[covers:], [None] * len(notes) + times[covers:], len(notes), covers

    def parts(self) -> dict[str, int]:
        """About how many tokens of the next question each part takes."""
        s = self.summary
        old = self.history[s["covers"]:] if s else self.history
        live = list(self.live)
        number = len(str(len(self.history) + len(live))) + 2  # every line is sent with its number: "123456. "
        characters = {"rules": len(self.book.text),
                      "summary": sum(map(len, s["lines"])) + number * len(s["lines"]) if s else 0,
                      "earlier": sum(map(len, old)) + number * len(old),
                      "tonight": sum(len(x["text"]) for x in live) + number * len(live)}
        return {part: round(n / CHARS_PER_TOKEN) for part, n in characters.items()}

    def earlier(self) -> tuple[Counter, int, tuple[int, int], list[dict]]:
        """Of the earlier sessions: words said by each, where the latest nights begin, time played, rules written."""
        history = self.history
        if self.counted[0] is not history:  # they change rarely and are long: count them once
            words = Counter()
            for line in history:
                who, colon, said = line.partition(": ")
                if colon:
                    words[who] += len(said.split())
            dates = sorted({w[:10] for w in self.when if w})
            if not dates:  # no times: keep the last quarter
                cut = len(history) * 3 // 4
            elif len(dates) <= KEPT_NIGHTS:
                cut = 0
            else:
                cut = next(i for i, w in enumerate(self.when) if w and w[:10] >= dates[-KEPT_NIGHTS])
            rules_said = [{"text": line.partition(": ")[2], "when": when}
                          for line, when in zip(history, self.when) if line.startswith(f"{RULE}: ")]
            self.counted = (history, words, cut, played(self.when), rules_said)
        return self.counted[1:]

    def can_summarize(self) -> bool:
        return self.earlier()[1] > (self.summary or {}).get("covers", 0)

    def summarize(self) -> None:
        """Have SubQ write notes to send in place of all but the latest nights. The whole log is kept."""
        with self.shrink_lock:
            book, history, before, cut = self.book, self.history, self.summary, self.earlier()[1]
            covers = before["covers"] if before else 0
            if cut <= covers:
                return
            self.client = self.client or SubQ(idle_s=180, total_s=600)
            old = (before["lines"] if before else []) + history[covers:cut]
            notes = [note for piece in chunks(old, CHUNK) for note in judge.summarize(self.client, piece, book)]
            if not notes:
                raise ValueError("the notes came back empty")
            if self.book is book:
                self.summary = {"lines": [f"Earlier play: {note}" for note in notes], "covers": cut}

    def make_room(self) -> None:
        """Before a question: summarize if the game has nearly filled what can be read."""
        if sum(self.parts().values()) > FULL * WINDOW and self.can_summarize():
            self.shrinking = True
            try:
                self.summarize()
            finally:
                self.shrinking = False

    def shorten(self, undo: bool = False) -> None:
        """Summarize the older sessions when asked to, or go back to sending the whole log."""
        if undo:
            whole = sum(map(len, self.history)) + 8 * len(self.history) + len(self.book.text)
            if whole / CHARS_PER_TOKEN > FULL * WINDOW:
                raise ValueError("The whole log no longer fits.")
            self.summary = None
            return
        if self.shrinking:
            return
        if not self.can_summarize():
            raise ValueError("There is nothing old enough to summarize: the last two game nights are always kept.")
        self.shrinking, self.shrink_error = True, ""

        def work() -> None:
            try:
                self.summarize()
            except Exception as exc:
                self.shrink_error = f"The summary could not be written: {exc}"[:200]
            finally:
                self.shrinking = False

        threading.Thread(target=work, daemon=True).start()

    def memory(self) -> dict:
        """How full the next question is, for the meter."""
        s = self.summary
        return {"window": WINDOW, "full": FULL, "parts": self.parts(), "busy": self.shrinking,
                "error": self.shrink_error, "can": self.can_summarize(),
                "summarized": {"notes": len(s["lines"]), "replaced": s["covers"]} if s else None}

    def add_rule(self, text: str) -> None:
        """A house rule written down by hand. It goes into the log, where the judge reads it like one said aloud."""
        text = " ".join(text.split())[:300]
        if not text:
            raise ValueError("Write the rule first.")
        with self.lock:
            self.written += 1
            self.live.append({"id": -self.written, "speaker": None, "who": RULE, "text": text, "when": now()})

    def rules_written(self) -> list[dict]:
        return self.earlier()[3] + [{"text": x["text"], "when": x["when"]} for x in self.live if x.get("who") == RULE]

    def who(self, x: dict) -> str:
        return x.get("who") or self.name(x["speaker"])

    def name(self, speaker: int | None) -> str:
        if speaker is None:
            return "Someone"
        if speaker in self.names:
            return self.names[speaker]
        # Read off the lines as they stand now: who is speaking gets revised as more of each voice is heard.
        for x in self.live:
            if x["speaker"] == speaker and (who := introduced(x["text"])):
                known = self.known | {p["name"] for p in self.roster}
                return next(iter(difflib.get_close_matches(who, known, n=1, cutoff=0.7)), who)
        return f"Speaker {speaker + 1}"

    def log(self) -> list[str]:
        with self.lock:
            return self.history + [f"{self.who(x)}: {x['text']}" for x in self.live]

    def times(self) -> list[str | None]:
        """When each line of the log was said, where that is known."""
        with self.lock:
            return self.when + [x["when"] for x in self.live]

    def saved(self) -> list[str]:
        """The log as it goes into a file, each line with its time."""
        seats = [SEAT + ", ".join(filter(None, (p["name"], p["role"]))) for p in self.roster]
        return [f"[{when}] {line}" if when else line for line, when in zip(self.log(), self.times())] + seats

    def loud(self, level: float) -> None:
        self.level = level

    def hearing(self, words: str) -> None:
        self.saying = words

    def ears(self) -> dict:
        """What the page asks for many times a second, to show the voice as it comes in."""
        return {"level": round(self.level, 3), "words": self.saying}

    def heard(self, line_id: int, speaker: int | None, text: str) -> None:
        with self.lock:
            if any(x["id"] == line_id for game in self.shelf.values() for x in game[1]):
                return  # a late correction to a line of a game that has been put away
            line = next((x for x in self.live if x["id"] == line_id), None)
            if line:
                line["speaker"], line["text"] = speaker, text
            else:
                self.live.append({"id": line_id, "speaker": speaker, "text": text, "when": now()})
            self.learn(line_id, speaker, text)
            if line:
                return
        if called := CALL.match(text):  # "Judge, was that legal?"
            said = re.sub(r"^'s\b", "Is", called.group(1))  # "Judge's Bram allowed" is "Judge, is Bram allowed"
            self.ask(said or "Was that last move legal?", line_id)

    def worded(self, line_id: int, said: str) -> str:
        """A spoken question, under the name its speaker has now."""
        return f"{self.name(next((x['speaker'] for x in self.live if x['id'] == line_id), None))} asks: {said}"

    def ask(self, question: str, line_id: int | None = None) -> None:
        """Put a question to the judge. A spoken one also names the line that asked it."""
        log, when, book = self.log(), self.times(), self.book
        ruling = {"question": question, "waiting": True, "after": len(log)}
        if line_id is not None:
            ruling.update(question=self.worded(line_id, question), line=line_id, said=question)
        with self.lock:
            self.rulings.append(ruling)

        def work() -> None:
            try:
                self.warm_done.wait(150)  # the rules are being read already: asking alongside would read them twice
                heard_log, times = log, when
                if line_id is not None:
                    time.sleep(SETTLE)
                    if self.book is book:  # still the same game: take the names as they are now
                        heard_log, times = self.log()[:len(log)], self.times()[:len(log)]
                        ruling["question"] = self.worded(line_id, question)
                self.client = self.client or SubQ(idle_s=180, total_s=600)
                asked = ("Judge the question below. If it asks whether a move was allowed, 'yes' means allowed.\n"
                         + ruling["question"])
                kept, notes, covers = heard_log, 0, 0
                if self.book is book:
                    self.make_room()
                    kept, times, notes, covers = self.sent(heard_log, times)
                result = judge.ask(self.client, kept + self.table_note(), asked, book=book)
                result["tokens"] = result.pop("usage", {}).get("prompt_tokens")
                # Line numbers as in the whole log. A note standing in for older lines has none (0).
                result["evidence"] = [{"n": n - notes + covers if n > notes else 0, "text": kept[n - 1], "when": times[n - 1]}
                                      for n in result["lines"] if n <= len(kept)]
                result["lines"] = [e["n"] for e in result["evidence"] if e["n"]]
                if (said_at := result.get("said_at")) and said_at <= len(kept):
                    result["said_when"] = times[said_at - 1]
                ruling.update(result, waiting=False)
            except Exception as exc:
                ruling.update(waiting=False, verdict="unclear", why=f"The judge could not be reached: {exc}"[:200])

        threading.Thread(target=work, daemon=True).start()

    def stats(self) -> dict:
        """What code can count about the game itself."""
        live = list(self.live)
        words = self.earlier()[0].copy()
        for x in live:
            words[self.who(x)] += len(x["text"].split())
        del words[RULE]
        total = sum(words.values()) or 1
        top = words.most_common(5)
        if len(words) > 5:
            top.append(("Others", total - sum(n for _, n in top)))
        nights, earlier = self.earlier()[2]
        return {"nights": nights, "earlier_minutes": earlier, "tonight_minutes": played([x["when"] for x in live])[1],
                "lines": len(self.history) + len(live),
                "tokens": sum(self.parts().values()),
                "talk": [{"who": who, "share": n / total} for who, n in top],
                "rulings": Counter(r["verdict"] for r in self.rulings if not r.get("waiting"))}

    def write_report(self) -> None:
        """Ask SubQ to read the whole game and say where it stands."""
        log, book = self.log(), self.book
        if not log:
            raise ValueError("Nothing has been played yet.")
        if self.report and self.report.get("waiting"):
            return
        first = len(self.history) + 1  # where tonight begins
        if not self.live:  # nothing said tonight: report on the last night of earlier play
            last = next((w for w in reversed(self.when) if w), None)
            first = next((i + 1 for i, w in enumerate(self.when) if last and w and w[:10] == last[:10]), 1)
        report = self.report = {"waiting": True, "badges": (self.report or {}).get("badges", [])}
        notes = self.table_note() + self.ruled_note()  # after the log, so that no line number moves

        def work() -> None:
            try:
                self.client = self.client or SubQ(idle_s=180, total_s=600)
                kept, start = log, first
                if self.book is book:
                    self.make_room()
                    kept, _, noted, covers = self.sent(log, log)
                    start = max(noted + 1, first - covers + noted)
                report.update(judge.report(self.client, kept + notes, start, book), waiting=False)
            except Exception as exc:
                report.update(waiting=False, error=f"The report could not be written: {exc}"[:200])

        threading.Thread(target=work, daemon=True).start()

    def report_facts(self) -> dict:
        """What goes into the report file: the words Savant wrote, and the counts code makes itself."""
        r, stats, state = self.report or {}, self.stats(), self.state()
        said = [w for w in self.times() if w]
        per_night = Counter(w[:10] for w in said)
        day = lambda date: f"{time.strptime(date, '%Y-%m-%d').tm_mday} {time.strftime('%b %Y', time.strptime(date, '%Y-%m-%d'))}"
        minutes = stats["earlier_minutes"] + stats["tonight_minutes"]
        nights = stats["nights"] + bool(stats["tonight_minutes"] or state["lines"])
        rulings = [x for x in state["rulings"] if not x.get("waiting")]
        return {"title": self.book.title, "date": f"Written on {day(time.strftime('%Y-%m-%d'))}",
                "stats": [(nights, "Game nights"), (round(minutes / 60) if minutes >= 90 else f"{minutes / 60:.1f}", "Hours of play"),
                          (f"{stats['lines']:,}", "Lines written down"), (len(rulings), "Questions tonight")],
                "talk": [(t["who"], t["share"]) for t in stats["talk"]], "rulings": rulings,
                "per_night": [(day(date), n) for date, n in sorted(per_night.items())],
                "colours": {x["who"].casefold(): pdf.COLOURS[x["speaker"] % len(pdf.COLOURS)]
                            for x in state["lines"] if x["speaker"] is not None},
                "summary": r.get("summary", ""), "players": r.get("players", []), "badges": r.get("badges", []),
                "house_rules": r.get("house_rules", []), "tonight": r.get("tonight", []),
                "credits": rules.ATTRIBUTION if self.book.builtin else ""}

    def report_file(self) -> tuple[str, bytes | None]:
        """The report as a page, and as a PDF where this computer can print one."""
        r = self.report or {}
        page = pdf.page(self.report_facts())
        data = pdf.printed(page)
        # Kept in the file's properties, not shown on any page.
        note = f"tokens read: {r.get('tokens', 0)}; seconds taken: {round(r.get('seconds') or 0)}"
        return page, data and pdf.with_keywords(data, note)

    def state(self) -> dict:
        with self.lock:
            live = [{"n": len(self.history) + i + 1, "speaker": x["speaker"], "who": self.who(x),
                     "text": x["text"], "when": x["when"]} for i, x in enumerate(self.live)]
            spoken = {x["id"] for x in self.live}
            house = [x["text"] for x in self.rules_written()] + list((self.report or {}).get("house_rules", []))
            rulings = [r | {"question": self.worded(r["line"], r["said"])} if r.get("line") in spoken else r
                       for r in self.rulings]
            rulings = [r if r.get("waiting") else r | {"basis": basis(r, house)} for r in rulings]
        return {"book": {"title": self.book.title, "builtin": self.book.builtin}, "history": len(self.history),
                "lines": live, "rulings": rulings, "listening": self.listening,
                "characters": len(self.book.text) + sum(map(len, self.history)),
                "games": list(self.books), "rules": self.rules_written(), "stats": self.stats(),
                "roster": list(self.roster), "news": self.news(), "memory": self.memory(),
                "starting": self.starting, "mic_error": self.mic_error, "players": self.players(),
                "warming": not self.warm_done.is_set(),
                "enrolling": self.enrolling and {k: self.enrolling[k] for k in ("id", "name", "heard", "done")},
                "report": self.report.copy() if self.report else None}


def basis(ruling: dict, house: list[str]) -> str:
    """What a ruling rests on, in a few words."""
    if ruling.get("quoted"):
        return f"Rulebook, page {ruling['page']}" if ruling.get("page") else "The rulebook"
    if not ruling.get("said_at"):
        return "No matching sentence"
    words = lambda text: set(re.findall(r"[a-z0-9]+", text.lower())) - {"a", "an", "the", "you", "your", "at", "this", "table"}
    quote = words(ruling.get("quote", ""))
    # A rule is recognised in what was said even when the report words it a little differently.
    # "One house rule" is often said just before the words quoted, so the whole line they came from counts too.
    around = [ruling.get("quote", "")] + [x["text"] for x in ruling.get("evidence", []) if quote <= words(x["text"])]
    ruled = any("house rule" in text.lower() for text in around)
    if ruled or any(len(words(h) & quote) >= 0.8 * len(words(h)) for h in house if words(h)):
        return "A house rule"
    return "Said at your table"


def local(host: str, origin: str | None) -> bool:
    """Is this our own page talking? Refuses other sites reaching the server through the visitor's browser."""
    return host.rsplit(":", 1)[0] in ("127.0.0.1", "localhost") and (not origin or origin == f"http://{host}")


def change(session: Session, path: str, body: dict) -> str:
    """Carry out one request from the page, and say what happened."""
    if path == "/ask":
        session.ask(str(body.get("question") or "Was that last move legal?")[:500])
        return ""
    if path == "/name":
        session.names[int(body["speaker"])] = str(body["name"])[:30]
        return ""
    if path == "/player":
        if body.get("remove"):
            session.remove_player(str(body["remove"]))
            return ""
        session.add_player(str(body.get("name") or ""), str(body.get("role") or ""))
        return ""
    if path == "/summarize":
        session.shorten(undo=bool(body.get("undo")))
        return "Sending the whole log again." if body.get("undo") else ""
    if path == "/demo":
        session.load_demo()
        return "Demo game loaded: a made-up campaign. Its rulings, badges and report are answers SubQ Savant gave earlier."
    if path == "/clear":
        session.clear()
        return "Memory cleared. Other games are kept."
    if path == "/enroll":
        return str(session.enroll(str(body.get("name") or "")))
    if path == "/mic":
        session.switch_mic(bool(body.get("on")))
        return ""
    if path == "/rule":
        session.add_rule(str(body.get("text") or ""))
        return "Rule added for this session."
    if path == "/report":
        session.write_report()
        return ""
    if path == "/session":
        before = len(session.history)
        session.add_session(str(body.get("text", "")))
        minutes = played(session.when[before:])[1]
        size = f"about {amount(sum(map(len, session.history[before:])) / CHARS_PER_TOKEN)} tokens"
        return f"Added {minutes / 60:.1f} hours of play ({size})." if minutes else f"Added that session ({size})."
    if path == "/rules":
        if body.get("title"):  # a game already loaded, picked in the menu
            if not (book := session.books.get(str(body["title"]))):
                raise ValueError("That game is not loaded.")
        elif body.get("builtin"):
            book = rules.dnd()
        elif body.get("url"):
            book = rules.fetch(str(body["url"]).strip())
        else:
            book = rules.load(str(body.get("name", "rules")), base64.b64decode(body.get("data", ""), validate=True))
        session.use(book)
        return f"Now using this rulebook: {book.title}."
    raise LookupError(path)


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
            if self.path == "/ears":
                return self._send(session.ears())
            if self.path == "/log":
                return self._reply(200, "text/plain; charset=utf-8", ("\n".join(session.saved()) + "\n").encode("utf-8"),
                                   {"Content-Disposition": 'attachment; filename="table-judge-log.txt"'})
            if self.path == "/credits":
                return self._reply(200, "text/plain; charset=utf-8", CREDITS.encode("utf-8"))
            if self.path == "/report":
                if not (session.report or {}).get("summary"):
                    return self._reply(200, "text/plain; charset=utf-8", b"No report has been written yet.\n")
                page, data = session.report_file()
                if data:
                    return self._reply(200, "application/pdf", data,
                                       {"Content-Disposition": 'attachment; filename="table-judge-report.pdf"'})
                return self._reply(200, "text/html; charset=utf-8", page.encode("utf-8"))  # print it from the browser
            return super().do_GET()

        def do_POST(self):
            if not self._local() or self.headers.get_content_type() != "application/json":
                return self.send_error(403)
            length = int(self.headers.get("Content-Length", 0))
            if length > rules.MOST_BYTES * 4 // 3 + 10_000:
                return self.send_error(413)
            try:
                done = change(session, self.path, json.loads(self.rfile.read(length) or b"{}"))
            except LookupError:
                return self.send_error(404)
            except ValueError as exc:  # a file or link that could not be used: say why
                return self._send({"error": str(exc)}, 400)
            return self._send({"done": done})

        def _send(self, value, status: int = 200):
            self._reply(status, "application/json", json.dumps(value).encode("utf-8"))

        def _reply(self, status: int, kind: str, data: bytes, headers: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(data)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    print(f"Table Judge is on http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--history", help="a text file of earlier sessions, one 'Name: words' line each")
    parser.add_argument("--rules", help="another game's rulebook: a PDF, text file or web link (D&D is built in)")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--no-mic", action="store_true", help="type questions only")
    parser.add_argument("--demo", action="store_true", help="start with the demonstration game and its saved answers")
    args = parser.parse_args()
    history = Path(args.history).read_text(encoding="utf-8").splitlines() if args.history else []
    book = None
    if args.rules:
        book = rules.fetch(args.rules) if "://" in args.rules else rules.load(args.rules, Path(args.rules).read_bytes())
    session = Session(history, book)
    if args.demo:
        session.load_demo()
    if not args.no_mic:
        from . import listen
        session.mic = listen.microphone(session.heard, saying=session.hearing, level=session.loud)
        session.listening = True
        session.warm()
        print("Listening. Say 'Judge, ...' to ask.", flush=True)
    serve(session, args.port)


if __name__ == "__main__":
    main()
