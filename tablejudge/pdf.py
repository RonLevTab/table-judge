"""The game report as a PDF: a page in the app's own look, with charts, printed by Chrome or Edge.

Without one of those browsers the page itself is shown, to be saved as a PDF from its print window."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from html import escape
from pathlib import Path

# The page's colours, and a player's colour in the order the voices were first heard.
COLOURS = ("#3a45f0", "#a86b00", "#d03b8a", "#007d5c")
ACCENT, GOLD, INK = "#3a45f0", "#ffc93c", "#0c0e1f"
VERDICTS = {"yes": ("Yes", "#13795b", "M13 25l8 8 14-16"), "no": ("No", "#c02f26", "M16 16l16 16M32 16L16 32"),
            "unclear": ("Can't tell", "#94590a", "M17 19c0-4 3-7 7-7s7 2.5 7 6.5c0 5-7 5-7 10M24 36v1")}
# The badges' pictures, the same shapes as on the page.
ICONS = {
    "crown": "M3 8l5 4 4-7 4 7 5-4-2 11H5z",
    "sword": "M20 4v3.5L10.5 17 7 13.5 16.5 4zM4.5 12l7.5 7.5M8.5 15.5L4 20",
    "wand": "M4 20L15 9M17 3v4M15 5h4M20 11v3M18.5 12.5h3M9 3v3M7.5 4.5h3",
    "heart": "M12 20S3 14.5 3 8.5A4.5 4.5 0 0 1 12 6a4.5 4.5 0 0 1 9 2.5C21 14.5 12 20 12 20z",
    "shield": "M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z",
    "star": "M12 3l2.7 5.6 6.1.8-4.5 4.3 1.1 6.1L12 17l-5.4 2.8 1.1-6.1-4.5-4.3 6.1-.8z",
    "speech": "M4 5h16v11H10l-5 4v-4H4z",
    "dice": "M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM8.5 8.5h.01M12 12h.01M15.5 15.5h.01",
}

STYLE = """
@page { size: A4; margin: 12mm 12mm 14mm; }
* { box-sizing: border-box; margin: 0; padding: 0; }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font: 10pt/1.45 "Onest", "Segoe UI", system-ui, sans-serif; color: #0c0e1f; max-width: 186mm; margin: 0 auto; }
h1, h2, h3, .num { font-family: "Anton", Impact, "Arial Narrow", sans-serif; font-weight: 400; text-transform: uppercase; }
header { background: #3a45f0; color: #fff; padding: 20px 24px; }
header h1 { font-size: 34pt; line-height: 1.05; margin-top: 4px; }
.eyebrow { font-size: 8pt; font-weight: 600; letter-spacing: .18em; text-transform: uppercase; }
.rule { height: 5px; background: linear-gradient(90deg, #3a45f0, #7b3ff2 38%, #d03b8a 68%, #ffc93c); margin-top: 4px; }
h2 { font-size: 16pt; margin: 20px 0 9px; break-after: avoid; }
h2::before { content: ""; display: inline-block; width: 8px; height: 8px; background: #ffc93c; margin: 0 8px 2px 0; }
.stats { display: grid; grid-template-columns: repeat(4, 1fr); border-bottom: 1px solid #dcdde6; margin-top: 4px; }
.stats div { padding: 10px 14px; border-left: 1px solid #dcdde6; }
.stats div:first-child { border-left: 0; }
.num { display: block; font-size: 24pt; line-height: 1.15; }
.stats small, .label { font-size: 7.5pt; letter-spacing: .14em; text-transform: uppercase; color: #6d7191; }
.summary { font-size: 12pt; line-height: 1.55; margin-top: 14px; }
.two { display: grid; grid-template-columns: 1fr 1fr; gap: 26px; break-inside: avoid; }
.bar { display: grid; grid-template-columns: 74px 1fr 34px; align-items: center; gap: 8px; padding: 5px 0; }
.bar i { display: block; height: 9px; background: #3a45f0; min-width: 0; }
.bar .track { background: #eef0fb; }
.bar b { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.bar span:last-child { text-align: right; font-variant-numeric: tabular-nums; }
.bar.verdict { grid-template-columns: 18px 66px 1fr 34px; }
svg.mark { width: 16px; height: 16px; display: block; }
figure { break-inside: avoid; }
.players, .badges { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.card { border: 1px solid #dcdde6; break-inside: avoid; }
.card h3 { font-size: 14pt; color: #fff; padding: 7px 11px; }
.card .in { padding: 9px 11px 11px; }
.card .in > * + * { margin-top: 7px; }
.strong { font-weight: 600; }
.badge { padding: 11px; }
.badge .icon { width: 30px; height: 30px; background: #ffc93c; display: grid; place-items: center; }
.badge .icon svg { width: 18px; height: 18px; }
.badge h3 { font-size: 12.5pt; color: #0c0e1f; padding: 8px 0 5px; }
.who { display: inline-block; color: #fff; font-size: 8pt; font-weight: 600; padding: 1px 7px; margin-bottom: 5px; }
.said { color: #4c5070; font-weight: 600; font-size: 9pt; margin-top: 5px; }
.asked { list-style: none; }
.asked li { display: grid; grid-template-columns: 18px 1fr; gap: 10px; padding: 8px 0; border-bottom: 1px solid #dcdde6; break-inside: avoid; }
.asked small { display: block; color: #6d7191; }
ol, ul.plain { padding-left: 18px; }
li { break-inside: avoid; }
ol li, ul.plain li { padding: 2px 0; }
footer { margin-top: 22px; border-top: 1px solid #dcdde6; padding-top: 9px; font-size: 8pt; color: #6d7191; break-inside: avoid; }
.howto { background: #fff1c2; padding: 9px 12px; margin-bottom: 12px; }
@media screen { body { padding: 18px 12px; } }
@media print { .howto { display: none; } }
"""


def mark(verdict: str) -> str:
    _, colour, path = VERDICTS.get(verdict, VERDICTS["unclear"])
    return (f'<svg class="mark" viewBox="0 0 48 48"><rect width="48" height="48" fill="{colour}"/>'
            f'<path d="{path}" fill="none" stroke="#fff" stroke-width="5" stroke-linecap="square"/></svg>')


def nightly(per_night: list[tuple[str, int]]) -> str:
    """Lines written down on each game night, as columns. The last night is the one in gold."""
    wide, tall, left, floor = 700, 150, 42, 126
    most = max(n for _, n in per_night)
    unit = 10 ** (len(str(most)) - 1)
    top = next(x * unit for x in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if x * unit >= most)  # a round number above
    step = (wide - left) / len(per_night)
    bar = min(22.0, max(1.5, step * 0.72))
    out = [f'<svg viewBox="0 0 {wide} {tall}" width="100%" font-size="10" fill="#6d7191">']
    for value in (0, top / 2, top):
        y = floor - value / top * (floor - 8)
        out.append(f'<line x1="{left}" x2="{wide}" y1="{y:.1f}" y2="{y:.1f}" stroke="#dcdde6"/>'
                   f'<text x="{left - 6}" y="{y + 3.5:.1f}" text-anchor="end">{value:,.0f}</text>')
    for i, (_, count) in enumerate(per_night):
        high = max(1.0, count / top * (floor - 8))
        fill = GOLD if i == len(per_night) - 1 else ACCENT
        out.append(f'<rect x="{left + i * step + (step - bar) / 2:.2f}" y="{floor - high:.1f}" width="{bar:.2f}" '
                   f'height="{high:.1f}" fill="{fill}"/>')
    out.append(f'<text x="{left}" y="{tall - 6}">{escape(per_night[0][0])}</text>'
               f'<text x="{wide}" y="{tall - 6}" text-anchor="end">{escape(per_night[-1][0])} (the latest night, in gold)</text></svg>')
    return "".join(out)


def page(facts: dict) -> str:
    """The whole report as one page of HTML. Everything that was written or said is escaped."""
    e = lambda value: escape(str(value or ""))
    colour = lambda name: facts["colours"].get(str(name).casefold(), ACCENT)
    stats = "".join(f'<div><span class="num">{e(value)}</span><small>{e(label)}</small></div>' for value, label in facts["stats"])

    most = max((share for _, share in facts["talk"]), default=0) or 1
    talk = "".join(f'<div class="bar"><b>{e(who)}</b><span class="track"><i style="width:{share / most:.0%}"></i></span>'
                   f'<span>{share:.0%}</span></div>' for who, share in facts["talk"])
    counts = {v: sum(r["verdict"] == v for r in facts["rulings"]) for v in VERDICTS}
    highest = max(counts.values()) or 1
    calls = "".join(f'<div class="bar verdict">{mark(v)}<b>{e(word)}</b><span class="track">'
                    f'<i style="width:{counts[v] / highest:.0%};background:{shade}"></i></span><span>{counts[v]}</span></div>'
                    for v, (word, shade, _) in VERDICTS.items())

    body = [f'<header><p class="eyebrow">Table Judge · Game report</p><h1>{e(facts["title"])}</h1><p>{e(facts["date"])}</p></header>',
            '<div class="rule"></div>', f'<div class="stats">{stats}</div>', f'<p class="summary">{e(facts["summary"])}</p>',
            f'<div class="two"><figure><h2>Who did the talking</h2>{talk}<p class="label">Share of all the words said</p></figure>'
            f'<figure><h2>How the judge ruled</h2>{calls}<p class="label">Questions asked tonight</p></figure></div>']
    if len(facts["per_night"]) > 1:
        body.append(f'<figure><h2>Lines written down, night by night</h2>{nightly(facts["per_night"])}</figure>')
    if facts["rulings"]:
        rows = "".join(f'<li>{mark(r["verdict"])}<div><p class="strong">{e(r["question"])}</p><p>{e(r.get("why"))}</p>'
                       f'<small>Decided by: {e(r.get("basis"))}</small></div></li>' for r in facts["rulings"])
        body.append(f'<h2>What the judge ruled tonight</h2><ul class="asked">{rows}</ul>')

    cards = []
    for p in facts["players"]:
        spent = f'<p><span class="label">Used so far</span><br>{e("; ".join(p["spent"]))}</p>' if p.get("spent") else ""
        cards.append(f'<div class="card"><h3 style="background:{colour(p["name"])}">{e(p["name"])}</h3><div class="in">'
                     f'<p class="strong">{e(p.get("highlight"))}</p><p>{e(p.get("did"))}</p>'
                     f'<p><span class="label">Has left</span><br>{e(p.get("left"))}</p>{spent}</div></div>')
    if cards:
        body.append(f'<h2>The characters</h2><div class="players">{"".join(cards)}</div>')

    badges = []
    for b in facts["badges"]:
        said = f'<p class="said">“{e(b["quote"])}”</p>' if b.get("quote") else ""
        badges.append(f'<div class="card badge"><div class="icon"><svg viewBox="0 0 24 24" fill="none" stroke="{INK}" '
                      f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="{ICONS.get(b.get("icon"), ICONS["star"])}"/></svg></div>'
                      f'<h3>{e(b["title"])}</h3><span class="who" style="background:{colour(b["who"])}">{e(b["who"])}</span>'
                      f'<p>{e(b["why"])}</p>{said}</div>')
    if badges:
        body.append(f'<h2>Badges</h2><div class="badges">{"".join(badges)}</div>')

    if facts["house_rules"]:
        body.append(f'<h2>House rules</h2><ol>{"".join(f"<li>{e(x)}</li>" for x in facts["house_rules"])}</ol>')
    if facts["tonight"]:
        body.append(f'<h2>Tonight, in order</h2><ul class="plain">{"".join(f"<li>{e(x)}</li>" for x in facts["tonight"])}</ul>')
    body.append(f'<footer><p>Written by SubQ Savant from the whole game log; the counts and charts are made by Table Judge. '
                f'AI writing can be wrong: check what matters.</p><p>{e(facts["credits"])}</p></footer>')

    return ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\' '
            'https://fonts.googleapis.com; font-src https://fonts.gstatic.com">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{e(facts["title"])}: game report</title>'
            '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Anton&amp;family=Onest:wght@400;600&amp;display=block">'
            f'<style>{STYLE}</style></head><body>'
            '<p class="howto">To keep this as a PDF, press Ctrl+P (⌘P on a Mac) and choose “Save as PDF”.</p>'
            f'{"".join(body)}</body></html>')


def browser() -> str | None:
    """Chrome or Edge on this computer, to print with. TABLEJUDGE_BROWSER names another, or none if empty."""
    if (named := os.environ.get("TABLEJUDGE_BROWSER")) is not None:
        return named or None
    for name in ("chrome", "google-chrome", "chromium", "chromium-browser", "msedge", "microsoft-edge"):
        if found := shutil.which(name):
            return found
    roots = [os.environ.get(k) for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    places = [Path(root) / p for root in roots if root
              for p in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")]
    places += [Path(f"/Applications/{n}.app/Contents/MacOS/{n}") for n in ("Google Chrome", "Microsoft Edge")]
    return next((str(p) for p in places if p.exists()), None)


def printed(html: str) -> bytes | None:
    """The page as a PDF, or None if there is no browser here that can make one."""
    if not (program := browser()):
        return None
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        source, target = Path(folder, "report.html"), Path(folder, "report.pdf")
        source.write_text(html, encoding="utf-8")
        try:
            subprocess.run([program, "--headless", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer",
                            f"--user-data-dir={Path(folder, 'profile')}", "--virtual-time-budget=10000",
                            f"--print-to-pdf={target}", source.as_uri()], capture_output=True, timeout=90, check=False)
            return target.read_bytes()
        except (OSError, subprocess.SubprocessError):
            return None


def with_keywords(data: bytes, keywords: str) -> bytes:
    """The same PDF with these words among its document properties, added as an update at its end."""
    try:
        info, size, root, before = (re.findall(pattern, data)[-1] for pattern in
                                    (rb"/Info (\d+) 0 R", rb"/Size (\d+)", rb"/Root (\d+ \d+ R)", rb"startxref\s+(\d+)"))
        held = re.search(rb"(?<!\d)" + info + rb" 0 obj\s*<<(.*?)>>\s*endobj", data, re.S).group(1)
    except (IndexError, AttributeError):  # not laid out as expected: leave it alone
        return data
    safe = keywords.encode("ascii", "replace").replace(b"\\", b"\\\\").replace(b"(", rb"\(").replace(b")", rb"\)")
    entry = b"%s 0 obj\n<<%s\n/Keywords (%s)>>\nendobj\n" % (info, held, safe)
    table = len(data) + 1 + len(entry)
    return (data + b"\n" + entry + b"xref\n%s 1\n%010d 00000 n \n" % (info, len(data) + 1)
            + b"trailer\n<</Size %s\n/Root %s\n/Info %s 0 R\n/Prev %s>>\nstartxref\n%d\n%%%%EOF\n"
            % (size, root, info, before, table))
