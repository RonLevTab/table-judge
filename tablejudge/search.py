"""The other way to do it: the same model with a search box instead of the whole rulebook and log.

It gets the same question, keyword search and a line reader over both, never more than about 110K tokens at once,
and up to 25 tool calls.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict

from . import rules

MAX_STEPS = 25
MAX_CONTEXT_CHARS = 400_000
HITS = 40


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


class Index:
    def __init__(self, lines: list[str]):
        self.lines = lines
        self.postings: dict[str, list[tuple[int, int]]] = defaultdict(list)
        self.lengths = []
        for i, line in enumerate(lines):
            words = _words(line)
            self.lengths.append(len(words))
            for word, n in Counter(words).items():
                self.postings[word].append((i, n))
        self.average = sum(self.lengths) / max(1, len(self.lengths))

    def search(self, query: str, *, after: int = 0, newest: bool = False) -> str:
        scores: dict[int, float] = defaultdict(float)
        for word in set(_words(query)):
            found = self.postings.get(word, [])
            idf = math.log(1 + (len(self.lines) - len(found) + 0.5) / (len(found) + 0.5))
            for i, n in found:
                if i + 1 > after:
                    scores[i] += idf * n * 2.2 / (n + 1.2 * (0.25 + 0.75 * self.lengths[i] / self.average))
        if newest:  # of the lines that match well, the latest ones
            best = max(scores.values(), default=0)
            hits = sorted((i for i in scores if scores[i] >= best * 0.5), reverse=True)[:HITS]
        else:
            hits = sorted(scores, key=lambda i: (-scores[i], i))[:HITS]
        return "\n".join(self.read_line(i) for i in sorted(hits)) or "No match."

    def read_line(self, i: int) -> str:
        return f"{i + 1}. {self.lines[i]}"

    def read(self, start: int, count: int) -> str:
        start = max(1, min(start, len(self.lines)))
        return "\n".join(self.read_line(i) for i in range(start - 1, min(len(self.lines), start - 1 + min(count, 300))))


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description, "parameters": {
        "type": "object", "properties": properties, "required": required, "additionalProperties": False}}}


WHERE = {"type": "string", "enum": ["log", "rules"]}
TOOLS = [
    _tool("search", f"Keyword search. Returns up to {HITS} matching lines with their numbers, in order. "
                    "newest=true prefers the latest matches.",
          {"where": WHERE, "query": {"type": "string"}, "after_line": {"type": "integer"},
           "newest": {"type": "boolean"}}, ["where", "query"]),
    _tool("read", "Read up to 300 lines starting at a line number.",
          {"where": WHERE, "from_line": {"type": "integer"}, "count": {"type": "integer"}}, ["where", "from_line"]),
    _tool("submit", "Give your ruling.",
          {"verdict": {"type": "string", "enum": ["yes", "no", "unclear"]}, "why": {"type": "string"}},
          ["verdict", "why"]),
]


def investigate(client, log: list[str], question: str, *, effort: str = "low", tag: str = "search") -> dict:
    books = {"log": Index(log), "rules": Index(rules.text().split("\n"))}
    how = (f"You are the rules judge at a table playing Dungeons & Dragons (System Reference Document 5.2.1). You cannot "
           f"see everything at once. The campaign log has {len(log)} lines, oldest first, written down by speech "
           f"recognition; the rulebook has {len(books['rules'].lines)} lines. Use the tools to find how things stand "
           "right now: what was spent since the rest that gives it back, concentration, conditions, attuned items, and "
           "any house rule the table agreed, which beats the written rule. Then call `submit` once. "
           f"You have at most {MAX_STEPS} tool calls.")
    messages = [{"role": "system", "content": how},
                {"role": "user", "content": f"=== QUESTION, asked now (after log line {len(log)}) ===\n{question}"}]
    calls, steps, ruling = [], 0, {"verdict": "unclear", "why": ""}
    while True:
        spent = steps >= MAX_STEPS
        if spent:
            messages.append({"role": "user", "content": "You have used all your tool calls. Call submit now."})
        reply = client.chat(messages, tag=f"{tag}/{len(calls) + 1}", tools=TOOLS[-1:] if spent else TOOLS,
                            effort=effort, max_tokens=16000)
        calls.append({"seconds": reply["seconds"], **reply["usage"]})
        if not reply["tool_calls"]:
            found = re.search(r'"verdict"\s*:\s*"(yes|no|unclear)"', reply["content"])
            ruling = {"verdict": found.group(1) if found else "unclear", "why": reply["content"][:300]}
            break
        messages.append({"role": "assistant", "content": reply["content"] or None, "tool_calls": [
            {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}}
            for c in reply["tool_calls"]]})
        done = False
        for call in reply["tool_calls"]:
            steps += 1
            try:
                args = json.loads(call["arguments"] or "{}")
                book = books.get(args.get("where"), books["log"])
                if call["name"] == "submit":
                    ruling, done, result = {"verdict": args.get("verdict", "unclear"), "why": args.get("why", "")}, True, "Received."
                elif call["name"] == "search":
                    result = book.search(str(args.get("query", "")), after=int(args.get("after_line") or 0),
                                         newest=bool(args.get("newest")))
                elif call["name"] == "read":
                    result = book.read(int(args.get("from_line") or 1), int(args.get("count") or 150))
                else:
                    result = "No such tool."
            except (ValueError, TypeError, AttributeError):
                result = "The arguments were not valid."
            if MAX_STEPS - 5 <= steps and not done:
                result += f"\n({max(0, MAX_STEPS - steps)} tool calls left. Call submit before they run out.)"
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": result})
        if done or spent:
            break
        size = sum(len(str(m.get("content") or "")) for m in messages)
        for m in messages[2:]:
            if size > MAX_CONTEXT_CHARS and m["role"] == "tool" and len(m["content"]) > 100:
                size -= len(m["content"])
                m["content"] = "(dropped to save room; search again if needed)"
    return ruling | {"steps": steps, "calls": calls, "seconds": round(sum(c["seconds"] for c in calls), 1)}
