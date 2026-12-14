"""Rulebooks: D&D's free rules are built in, and you can load another game's from a PDF, text file or web page.

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC,
available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0
International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

`python -m tablejudge.rules data/SRD_CC_v5.2.1.pdf` rebuilds data/srd-5.2.1.txt (needs pdftotext).
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from functools import cached_property, lru_cache
from html.parser import HTMLParser
from pathlib import Path

import httpx

TEXT = Path(__file__).resolve().parent.parent / "data" / "srd-5.2.1.txt"
ATTRIBUTION = __doc__.split("\n\n")[1].replace("\n", " ")
FOOTER = re.compile(r"(?m)^\s*\d{1,3}\s+System Reference Document 5\.2\.1\s*$\n?")
LIMIT = 4_000_000  # characters of rules, about a thousand pages: everything goes into every question
MOST_BYTES = 30_000_000  # the biggest file or web page that is read


@dataclass(frozen=True)
class Book:
    title: str
    text: str  # with "[page n]" lines when the source had pages
    builtin: bool = False

    @cached_property
    def _flat(self) -> tuple[str, list[tuple[int, int]]]:
        parts = re.split(r"(?m)^\[page (\d+)\]\n", self.text)
        if len(parts) == 1:
            return flatten(self.text), []
        joined, starts = "", []
        for number, page in zip(parts[1::2], parts[2::2]):
            starts.append((len(joined), int(number)))
            joined += flatten(page) + " "
        return joined, starts

    def find(self, quote: str) -> tuple[bool, int | None]:
        """Whether the book says this sentence, and on which page if it has pages."""
        joined, starts = self._flat
        wanted = flatten(quote).strip(" \"'.")
        if len(wanted) < 12 or (at := joined.find(wanted)) < 0:
            return False, None
        return True, max((s for s in starts if s[0] <= at), key=lambda s: s[0])[1] if starts else None


@lru_cache
def dnd() -> Book:
    return Book("Dungeons & Dragons", TEXT.read_text(encoding="utf-8"), builtin=True)


def text() -> str:
    return dnd().text


def flatten(value: str) -> str:
    """Lower case, straight quotes, one space: so that a copied sentence can be found again."""
    value = unicodedata.normalize("NFKC", value).replace("­", "")
    value = value.translate(str.maketrans("‘’“”–—−", "''\"\"---"))
    value = re.sub(r"-\n(?=[a-z])", "", value)
    return re.sub(r"\s+", " ", value).strip().lower()


def find_quote(quote: str) -> int | None:
    """The page of D&D's rules a quoted sentence is on, or None if they do not say it."""
    return dnd().find(quote)[1]


def pdftotext() -> str:
    if found := shutil.which("pdftotext"):
        return found
    if git := shutil.which("git"):  # Git for Windows ships it, but does not put it on PowerShell's path
        bundled = Path(git).resolve().parent.parent / "mingw64" / "bin" / "pdftotext.exe"
        if bundled.exists():
            return str(bundled)
    raise ValueError("To read a PDF, install pdftotext (part of Poppler), or use a text file instead.")


def from_pdf(data: bytes) -> str:
    with tempfile.TemporaryDirectory() as folder:
        source = Path(folder) / "rules.pdf"
        source.write_bytes(data)
        done = subprocess.run([pdftotext(), "-enc", "UTF-8", str(source), "-"], capture_output=True, timeout=120)
    if done.returncode:
        raise ValueError("That PDF could not be read.")
    pages = done.stdout.decode("utf-8", "replace").replace("\r", "").split("\f")
    return "\n".join(f"[page {n}]\n{p.strip()}" for n, p in enumerate(pages, 1) if p.strip())


class _Page(HTMLParser):
    """The readable words of a web page, without its menus and scripts, and its title."""

    SKIP = {"script", "style", "nav", "header", "footer", "aside", "form", "noscript", "svg", "button"}
    BREAK = {"p", "div", "li", "br", "h1", "h2", "h3", "h4", "h5", "h6", "tr", "section", "article", "table"}

    def __init__(self):
        super().__init__()
        self.words: list[str] = []
        self.title = ""
        self._skipped = 0
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        self._skipped += tag in self.SKIP
        self._in_title = tag == "title"
        if tag in self.BREAK:
            self.words.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._skipped:
            self._skipped -= 1
        self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skipped:
            self.words.append(data)


def load(name: str, data: bytes, content_type: str = "") -> Book:
    """A rulebook from the bytes of a PDF, a web page or a plain text file."""
    title = Path(name).stem.replace("-", " ").replace("_", " ").strip() or "Your game"
    if title.islower():  # "lantern-run.txt" is Lantern Run
        title = title.title()
    start = data[:300].lstrip().lower()
    if data.startswith(b"%PDF-"):
        words = from_pdf(data)
    elif "html" in content_type or name.lower().endswith((".html", ".htm")) or start.startswith((b"<!doctype html", b"<html")):
        page = _Page()
        page.feed(data.decode("utf-8", "replace"))
        words = re.sub(r"\n\s*\n+", "\n", re.sub(r"[ \t]+", " ", "".join(page.words)))
        title = page.title.strip() or title
    else:
        words = data.decode("utf-8-sig", "replace").replace("\r", "")
    words = words.strip()
    if len(words) < 200:
        raise ValueError("Hardly any text was found there. A rulebook needs at least a few paragraphs, and scanned pages cannot be read.")
    if len(words) > LIMIT:
        raise ValueError(f"That is too long: {len(words):,} characters, and the limit is {LIMIT:,}.")
    return Book(title[:80], words)


def fetch(url: str) -> Book:
    """A rulebook from one web page or PDF on the web. Only that page is read, not the pages it links to."""
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError("The link must start with http:// or https://")
    try:
        with httpx.stream("GET", url, follow_redirects=True, timeout=30, headers={"User-Agent": "table-judge/0.1"}) as r:
            r.raise_for_status()
            data = bytearray()
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MOST_BYTES:
                    raise ValueError("That file is too big.")
    except httpx.HTTPStatusError as exc:
        raise ValueError(f"The link could not be opened: the site answered with error {exc.response.status_code}.") from exc
    except httpx.HTTPError as exc:
        raise ValueError("The link could not be opened. Check the address and your internet connection.") from exc
    name = url.split("?")[0].rstrip("/").rsplit("/", 1)[-1]
    return load(name, bytes(data), r.headers.get("content-type", ""))


def prepare(pdf: str) -> None:
    raw = subprocess.run([pdftotext(), "-enc", "UTF-8", pdf, "-"], capture_output=True, check=True).stdout
    pages = [FOOTER.sub("", p).strip() for p in raw.decode("utf-8").replace("\r", "").split("\f")]
    body = "\n".join(f"[page {n}]\n{p}" for n, p in enumerate(pages, 1) if p)
    TEXT.write_text(f"{ATTRIBUTION}\nText extracted from the PDF; page markers added.\n\n{body}\n", encoding="utf-8", newline="\n")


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
    print(f"{TEXT}: {TEXT.stat().st_size} bytes")
