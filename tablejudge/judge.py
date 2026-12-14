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


def ask(client, log: list[str], question: str, *, effort: str = "low", tag: str = "judge",
        book: rules.Book | None = None) -> dict:
    book = book or rules.dnd()
    key = hashlib.sha256(book.text[:2000].encode()).hexdigest()[:24]
    out = client.chat(messages(log, question, book), tag=tag, response_format=SCHEMA, effort=effort,
                      max_tokens=32000, cache_key=f"tablejudge-{key}")
    try:
        ruling = json.loads(out["content"])
    except json.JSONDecodeError:
        ruling = {"verdict": "unclear", "why": "The answer could not be read.", "quote": "", "lines": []}
    return check(ruling, log, book) | {"seconds": out["seconds"], "usage": out["usage"]}
