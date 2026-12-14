"""The rulebook: the free D&D System Reference Document 5.2.1, as plain text with page markers.

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC,
available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0
International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

`python -m lawyer.rules data/SRD_CC_v5.2.1.pdf` rebuilds data/srd-5.2.1.txt (needs pdftotext).
"""

from __future__ import annotations

import re
import subprocess
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

TEXT = Path(__file__).resolve().parent.parent / "data" / "srd-5.2.1.txt"
ATTRIBUTION = __doc__.split("\n\n")[1].replace("\n", " ")
FOOTER = re.compile(r"(?m)^\s*\d{1,3}\s+System Reference Document 5\.2\.1\s*$\n?")


def prepare(pdf: str) -> None:
    raw = subprocess.run(["pdftotext", "-enc", "UTF-8", pdf, "-"], capture_output=True, check=True).stdout
    pages = [FOOTER.sub("", p).strip() for p in raw.decode("utf-8").replace("\r", "").split("\f")]
    body = "\n".join(f"[page {n}]\n{p}" for n, p in enumerate(pages, 1) if p)
    TEXT.write_text(f"{ATTRIBUTION}\nText extracted from the PDF; page markers added.\n\n{body}\n", encoding="utf-8", newline="\n")


@lru_cache
def text() -> str:
    return TEXT.read_text(encoding="utf-8")


def flatten(value: str) -> str:
    """Lower case, straight quotes, one space: so that a copied sentence can be found again."""
    value = unicodedata.normalize("NFKC", value).replace("­", "")
    value = value.translate(str.maketrans("‘’“”–—−", "''\"\"---"))
    value = re.sub(r"-\n(?=[a-z])", "", value)
    return re.sub(r"\s+", " ", value).strip().lower()


@lru_cache
def _flat_pages() -> tuple[str, list[tuple[int, int]]]:
    parts = re.split(r"(?m)^\[page (\d+)\]\n", text())[1:]
    joined, starts = "", []
    for number, page in zip(parts[::2], parts[1::2]):
        starts.append((len(joined), int(number)))
        joined += flatten(page) + " "
    return joined, starts


def find_quote(quote: str) -> int | None:
    """The page a quoted sentence is on, or None if the rules do not say it."""
    joined, starts = _flat_pages()
    wanted = flatten(quote).strip(" \"'.")
    if len(wanted) < 12:
        return None
    at = joined.find(wanted)
    if at < 0:
        return None
    return max((s for s in starts if s[0] <= at), key=lambda s: s[0])[1]


def spell(name: str) -> dict:
    """Level, casting time and concentration of a spell, read from its own entry."""
    entry = re.search(rf"(?m)^{re.escape(name)}\s*\n+Level (\d) \w+ \([^)]*\)", text())
    if not entry:
        raise KeyError(name)
    after = flatten(text()[entry.end():entry.end() + 600])
    return {"name": name, "level": int(entry.group(1)),
            "bonus": after.split("casting time:")[1].strip().startswith("bonus action"),
            "reaction": after.split("casting time:")[1].strip().startswith("reaction"),
            "concentration": after.split("duration:")[1].strip().startswith("concentration")}


if __name__ == "__main__":
    prepare(sys.argv[1])
    print(f"{TEXT}: {len(text())} characters")
