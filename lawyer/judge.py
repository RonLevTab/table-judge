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
quote: the one sentence of the rules that decides it, copied word for word;
lines: the numbers of the log lines that decide it (at most 8)."""

SCHEMA = {"type": "json_schema", "json_schema": {"name": "ruling", "strict": True, "schema": {
    "type": "object", "additionalProperties": False, "required": ["verdict", "why", "quote", "lines"],
    "properties": {"verdict": {"type": "string", "enum": ["yes", "no", "unclear"]}, "why": {"type": "string"},
                   "quote": {"type": "string"}, "lines": {"type": "array", "items": {"type": "integer"}}}}}}


def numbered(log: list[str]) -> str:
    return "\n".join(f"{n}. {line}" for n, line in enumerate(log, 1))


def messages(log: list[str], question: str) -> list[dict]:
    # Rules first and the log next, both only ever appended to, so that later questions read them from cache.
    return [{"role": "system", "content": f"{SYSTEM}\n\n=== THE RULES ===\n{rules.text()}"},
            {"role": "user", "content": f"=== THE LOG ===\n{numbered(log)}"},
            {"role": "user", "content": f"=== QUESTION, asked now ===\n{question}"}]


def check(ruling: dict, log: list[str]) -> dict:
    """Code checks what can be checked: the quoted words are in the book or were said at the table, and the
    log lines exist."""
    quote = ruling.get("quote", "")
    page = rules.find_quote(quote)
    ruling["page"], ruling["quoted"] = page, page is not None
    wanted = rules.flatten(quote).strip(" \"'.")
    ruling["said_at"] = None
    if page is None and len(wanted) >= 12:  # a house rule, for instance
        ruling["said_at"] = next((n for n, line in enumerate(log, 1) if wanted in rules.flatten(line)), None)
    ruling["lines"] = [n for n in ruling.get("lines", []) if 0 < n <= len(log)]
    return ruling


def ask(client, log: list[str], question: str, *, effort: str = "low", tag: str = "judge") -> dict:
    key = hashlib.sha256(rules.text()[:2000].encode()).hexdigest()[:24]
    out = client.chat(messages(log, question), tag=tag, response_format=SCHEMA, effort=effort,
                      max_tokens=32000, cache_key=f"lawyer-{key}")
    try:
        ruling = json.loads(out["content"])
    except json.JSONDecodeError:
        ruling = {"verdict": "unclear", "why": "The answer could not be read.", "quote": "", "lines": []}
    return check(ruling, log) | {"seconds": out["seconds"], "usage": out["usage"]}
