"""One request: the whole rulebook, the whole game log, and the question."""

from __future__ import annotations

import hashlib
import json

from . import rules

SYSTEM = """You are the rules judge at a table playing Dungeons & Dragons. Below are the rules (System Reference \
Document 5.2.1), and after them the log of the campaign, oldest line first. The log was written down by speech \
recognition, so a name or a word may be slightly wrong.

When asked a question, work out how things stand right now from the whole log: spell slots and features already \
spent since the rest that gives them back, what a caster is concentrating on, conditions, attuned items, and any \
house rule the table agreed. A house rule beats the written rule.

Answer with JSON:
verdict: "yes", "no" or "unclear";
why: one or two short, plain sentences that sound right read aloud to the players, saying what happened earlier \
that matters. No line numbers here; they go in "lines";
quote: the one sentence that decides it, copied word for word: from the rules, or, when a house rule is what \
decides it, the log line where the table agreed that rule;
lines: the numbers of the log lines that decide it (at most 8)."""

# The same judge for any other game: only the words that are about D&D are swapped.
ANY_GAME = SYSTEM.replace(
    "playing Dungeons & Dragons. Below are the rules (System Reference Document 5.2.1), and after them the log of the campaign",
    "playing a game. Below are its rules, and after them the log of the game").replace(
    "spell slots and features already spent since the rest that gives them back, what a caster is concentrating on, "
    "conditions, attuned items, and any house rule the table agreed",
    "what has been used up or spent, what is in play or still in effect, whose turn it is, and any house rule the "
    "table agreed")

SCHEMA = {"type": "json_schema", "json_schema": {"name": "ruling", "strict": True, "schema": {
    "type": "object", "additionalProperties": False, "required": ["verdict", "why", "quote", "lines"],
    "properties": {"verdict": {"type": "string", "enum": ["yes", "no", "unclear"]}, "why": {"type": "string"},
                   "quote": {"type": "string"}, "lines": {"type": "array", "items": {"type": "integer"}}}}}}


# The report is asked after the same rules and log as a ruling, so that it reads them from the cache.
REPORT = """=== REPORT, asked now ===
This time it is not a ruling. Write the game report for the table. Tonight is everything from log line {first} on; \
what comes before is earlier play. Say only what the log and the rules support, and where they do not settle \
something, say so instead of guessing. Work out what each character has left from the whole log, counting only \
what was used since the rest that gives it back.

Answer with JSON:
summary: three or four plain sentences: where the game stands and what happened tonight;
tonight: what happened tonight, in order, one short sentence each (at most 8);
players: each player character, with "name", "highlight" (their best or most memorable moment, from tonight if \
they had one and otherwise from earlier play, one vivid sentence), "did" (what they did tonight, one sentence), \
"spent" (one short entry for every single use of something that runs out, since it was last restored, in log order: \
a thing used three times is three entries; first find the latest rest or refill that gives it back, and list nothing \
from before it) and "left" (what remains after everything in "spent": spell slots, \
features, items and conditions as they stand now, one or two sentences);
badges: five to seven badges for the player characters, from what really happened over the whole log, not only \
tonight. Start with these, titled exactly so and in this order, each only if the log supports it: "Winner" (who won; in \
a game nobody wins, who did the most for the table), "Most aggressive", "Best spell" (name the spell in "why"), "Most \
healing". Then add up to three of your own that fit this game. Give every player character at least one. Each has \
"title" (two or three words), "tally" (for a badge that compares the players, first write what you counted for each of \
them, then name the winner from those counts; otherwise empty), "who", "why" (one plain sentence saying what earned it, \
without numbers), "icon" (crown for winning, sword for fighting, wand for a spell, heart for healing only, shield for \
protecting others, star for a standout moment, speech for something said, dice for a risk or a gamble) and "quote" \
(words that player said, copied exactly from one log line, or empty);
house_rules: the house rules in force, one sentence each.
No line numbers in any of the text."""

ANY_GAME_REPORT = REPORT.replace(
    "counting only what was used since the rest that gives it back", "counting what has been used up").replace(
    "spell slots, features, items and conditions", "what they hold, what they have used up and what affects them").replace(
    '"Best spell" (name the spell in "why"), "Most healing"', '"Best move"')

_STRINGS = {"type": "array", "items": {"type": "string"}}
def _each(*keys: str, lists: tuple[str, ...] = ()) -> dict:
    return {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": list(keys),
                                       "properties": {key: _STRINGS if key in lists else {"type": "string"} for key in keys}}}


ICONS = ["crown", "sword", "wand", "heart", "shield", "star", "speech", "dice"]
_BADGE = _each("title", "tally", "who", "why", "icon", "quote")
_BADGE["items"]["properties"]["icon"] = {"type": "string", "enum": ICONS}

REPORT_SCHEMA = {"type": "json_schema", "json_schema": {"name": "report", "strict": True, "schema": {
    "type": "object", "additionalProperties": False,
    "required": ["summary", "tonight", "players", "badges", "house_rules"],
    "properties": {"summary": {"type": "string"}, "tonight": _STRINGS, "players": _each("name", "highlight", "did", "spent", "left", lists=("spent",)),
                   "badges": _BADGE, "house_rules": _STRINGS}}}}


# Asked when a game has grown too long to send whole: the notes then stand in for the older part.
SUMMARY = """=== NOTES, asked now ===
This time it is not a ruling. The log above is getting too long to carry. Write the notes that will replace it, so \
that every later question can still be answered from your notes and the lines that follow them.

Answer with JSON:
lines: one self-contained note each, saying how things stand after the last line above. The game goes on after that \
line, so do not call it the end. Never mention line numbers, which will change. Leave out what no later question could \
depend on, such as uses that a rest has since restored:
- every house rule the table agreed, with the words that agreed it copied exactly;
- for each player character, every use of something that runs out, since it was last restored, counted out one by \
one, and what is left;
- what each character holds, is attuned to, concentrates on or is affected by;
- the story facts and open threads a later question could depend on.
Say only what the log supports."""

SUMMARY_SCHEMA = {"type": "json_schema", "json_schema": {"name": "notes", "strict": True, "schema": {
    "type": "object", "additionalProperties": False, "required": ["lines"],
    "properties": {"lines": {"type": "array", "items": {"type": "string"}}}}}}


def numbered(log: list[str]) -> str:
    return "\n".join(f"{n}. {line}" for n, line in enumerate(log, 1))


def messages(log: list[str], question: str, book: rules.Book) -> list[dict]:
    # Rules first and the log next, both only ever appended to, so that later questions read them from cache.
    return [{"role": "system", "content": f"{SYSTEM if book.builtin else ANY_GAME}\n\n=== THE RULES ===\n{book.text}"},
            {"role": "user", "content": f"=== THE LOG ===\n{numbered(log)}"},
            {"role": "user", "content": f"=== QUESTION, asked now ===\n{question}"}]


def check(ruling: dict, log: list[str], book: rules.Book | None = None) -> dict:
    """Code checks what can be checked: the quoted words are in the book or were said at the table, and the
    log lines exist."""
    quote = ruling.get("quote", "")
    found, page = (book or rules.dnd()).find(quote)
    ruling["page"], ruling["quoted"] = page, found
    wanted = rules.flatten(quote).strip(" \"'.")
    ruling["said_at"] = None
    if not found and len(wanted) >= 12:  # a house rule, for instance
        ruling["said_at"] = next((n for n, line in enumerate(log, 1) if wanted in rules.flatten(line)), None)
    ruling["lines"] = [n for n in ruling.get("lines", []) if 0 < n <= len(log)]
    return ruling


def _cache(book: rules.Book) -> str:
    return f"tablejudge-{hashlib.sha256(book.text[:2000].encode()).hexdigest()[:24]}"


def report(client, log: list[str], first: int, book: rules.Book | None = None, *, effort: str = "medium") -> dict:
    """The game so far, told by the model that has read all of it. Raises ValueError if it cannot be read."""
    book = book or rules.dnd()
    asked = (REPORT if book.builtin else ANY_GAME_REPORT).replace("{first}", str(first))
    out = client.chat([*messages(log, "", book)[:2], {"role": "user", "content": asked}], tag="report",
                      response_format=REPORT_SCHEMA, effort=effort, max_tokens=32000, cache_key=_cache(book))
    try:
        written = json.loads(out["content"])
    except json.JSONDecodeError as exc:
        raise ValueError("the answer could not be read") from exc
    lines = [rules.flatten(line) for line in log]
    for badge in written.get("badges", []):  # a quote is shown only if the table really said it
        quote = badge.get("quote", "").strip(" \"'\u201c\u201d")
        wanted = rules.flatten(quote).strip(" .")
        badge["quote"] = quote if len(wanted) >= 8 and any(wanted in line for line in lines) else ""
    return written | {"seconds": out["seconds"], "tokens": out["usage"].get("prompt_tokens")}


def summarize(client, log: list[str], book: rules.Book | None = None, *, effort: str = "medium") -> list[str]:
    """Notes that stand in for these lines of the log. Raises ValueError if they cannot be read."""
    book = book or rules.dnd()
    out = client.chat([*messages(log, "", book)[:2], {"role": "user", "content": SUMMARY}], tag="summary",
                      response_format=SUMMARY_SCHEMA, effort=effort, max_tokens=32000, cache_key=_cache(book))
    try:
        return [" ".join(line.split()) for line in json.loads(out["content"])["lines"] if line.strip()]
    except (json.JSONDecodeError, KeyError) as exc:
        raise ValueError("the notes could not be read") from exc


def ask(client, log: list[str], question: str, *, effort: str = "low", tag: str = "judge",
        book: rules.Book | None = None) -> dict:
    book = book or rules.dnd()
    out = client.chat(messages(log, question, book), tag=tag, response_format=SCHEMA, effort=effort,
                      max_tokens=32000, cache_key=_cache(book))
    try:
        ruling = json.loads(out["content"])
    except json.JSONDecodeError:
        ruling = {"verdict": "unclear", "why": "The answer could not be read.", "quote": "", "lines": []}
    return check(ruling, log, book) | {"seconds": out["seconds"], "usage": out["usage"]}
