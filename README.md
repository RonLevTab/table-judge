# Table Judge

**A judge for your tabletop game that listens. Say "Judge, was that legal?"**

SubQ Savant reads the whole rulebook and everything said at the table: up to 3.5M tokens in one request in testing, with
no chunking and no retrieval.

![Table Judge in the browser: the game and its players, the microphone, what was said, and the judge answering No, with the house rule that decides it](docs/images/app.png)

Halfway through a session someone casts a spell, and nobody can remember whether they still had a slot left, or what
house rule you agreed on weeks ago. Table Judge has been listening. It answers **Yes**, **No** or **Can't tell**,
says why, quotes the rule with its page number, and points to the moments in your own game that decide it.

Built for the SubQ Contextmaxxing contest. Plays with Dungeons & Dragons' free rules (SRD 5.2.1).

## What it can do

- **Knows who is who.** Each player says one sentence and their voice is learnt, so the log says who said what.
  Saying "I am Theo, the wizard" during play works too.
- **Answers when you call it.** Start a sentence with "Judge," and it rules, with the microphone on and nobody typing.
- **Shows its proof.** The rule and its page, or the moment at your table that decides it, and the code checks that the
  quoted words are really there.
- **Remembers your table.** A house rule said nights ago still beats the printed one.
- **Keeps the fun.** Badges for the winner, the most aggressive, the best spell and the most healing, and a report of
  the night you can save as a PDF.
- **Takes your game.** D&D's free rules are built in; add another rulebook or your earlier sessions.

SubQ Savant does the thinking: every ruling, the badges, the report and, when a game outgrows its memory, the notes on
older sessions.

## Why it needs a long context

- **Everything goes in one request:** the whole 364-page rulebook and every line said at your table. No search, no
  chunking, no RAG.
- **3.5M tokens in our longest test:** 156 game nights, and the judge found a house rule said once, on the first night.
- **Reading everything caught what search missed:** in our test, the same model with only a search box got a house rule
  wrong all three times it was asked. The judge got it right all three times.

[The numbers, and where long context did not help](#does-it-need-the-long-context-measured-not-assumed).

## Other games, and your earlier sessions

D&D's free rules are built in. In the app you can also:

- **Use another game's rulebook:** choose a PDF or text file, or paste a link to a web page. Only that one page is
  read, not the pages it links to. Scanned books cannot be read. Each game keeps its own log, and **Change game**
  brings any of them back. PDFs need `pdftotext` (part of Poppler; Git for Windows includes it).
- **Add an earlier session:** a text file with one `Name: words` line for each thing said. **Save the log** after a game
  and add it next time.
  The saved log keeps the time each line was said, so a ruling can show when its proof happened. The log is kept only while the app is running, so save it before you close.

The test results below are for D&D only. Other games have not been measured.

## A tour of the page

The pictures are of the app itself; the one at the top shows the first two parts. The numbers, badges and report in the
other pictures are sample data made up to show the page, not SubQ Savant's answers. Its measured results are further down.

| Part of the page | What SubQ Savant does there |
| --- | --- |
| Game and players | No question yet: what you choose here is what gets sent with each one |
| At the table | Reads the rulebook and the whole log, and rules on your question |
| Rules for tonight | Reads written and spoken house rules, and lists those it finds in the log |
| Latest | Nothing: built from the log and the rulings already made |
| Badges | Picks who earned what, from the whole game |
| The game in numbers, and game memory | Writes notes on older sessions when the game grows too long to send whole |
| Game report | Reads everything and writes the night up |

### Game and players

**Change game** switches between your games and adds another from its rulebook. Here you also bring in earlier sessions,
and add each player and their character. Adding a player then asks them to say one sentence, and the voice that says it
takes their name. A player who says who they are during play ("I am Theo, the wizard") is matched the same way.

**SubQ:** no question is asked from here. The chosen rulebook goes into every later request, and the player list is put
after the log, so the judge knows who plays what. With the microphone on, changing game has the new one read ahead.

### At the table

Press the microphone, and Moonshine writes down who said what, on your computer. Say "Judge, ...?" or type the question. The answer is
**Yes**, **No** or **Can't tell**, with the reason, the sentence that decides it and the moments in your game behind it.

**SubQ:** one request to `subq-savant-1.4`, holding the whole rulebook, every line of the log with its number, and the
question. It answers in a fixed JSON shape: `verdict`, `why`, `quote` and `lines`. The code then checks that the quote
is really in the rulebook, or was really said at the table, before the page highlights it. The rulebook and log come
first in the request, so SubQ reads them once and then takes them from its cache. That first reading is the slow one
(about 80 seconds and 5 US cents for the 508K tokens of the demonstration game), so the app has it done as soon as the
microphone goes on. Questions on a game already read took us 8 to 46 seconds and under 1 cent. Audio never leaves your
computer.

### Rules for tonight

![House rules, written down or heard at the table](docs/images/rules.png)

Write a house rule, or just say it while playing. A house rule beats the printed one.

**SubQ:** a written rule is added to the log, where Savant reads it like one said aloud. Rules said at the table are
listed here once a game report has found them.

### Latest

![A band running the latest moves and rulings](docs/images/latest.png)

The last moves and rulings run across the page, so someone who stepped out can catch up.

**SubQ:** no request. The app builds it from the log; the words of a ruling are the ones Savant already gave.

### Badges

![Awards Savant handed out, each with who earned it and why](docs/images/badges.png)

Awards from your own game, picked by Savant: **Winner** (in a game nobody wins, whoever did the most for the table),
**Most aggressive**, **Best spell**, **Most healing**, and a few of its own to fit the game. Each says who earned it and
why, and often quotes what that player said.

**SubQ:** the badges come with the game report, in the same request; **Hand out the badges** writes it. Savant reads the
whole game, not only tonight, and counts what it compares before naming a winner. A quote is shown only if the code finds
those words in the log. The badges are Savant's opinion: code does not check the counts behind them.

### The game in numbers, and game memory

![Game nights, hours, lines written down, who talked, how the judge ruled, and a meter of what Savant reads](docs/images/numbers.png)

**Load the demo game** puts the made-up campaign back in memory, with the answers SubQ Savant gave about it, and
**Clear memory** empties the game being played. Both ask first when there is something to lose.

Under the ruling counts, each question of the night is listed with what decided it: the rulebook (with its page), a house
rule, or something else said at your table. Below that, **Game memory** shows how much of Savant's 4M-token window the
next question will take, split into the rulebook, earlier sessions and tonight.

**SubQ:** the counts need no request. Past 90% full, and before the next question, Savant writes notes on the older
sessions: house rules in their own words, everything each character has used up, and open threads. The notes are then
sent in place of those lines. The latest two game nights are always sent word for word, and the whole log is still
kept and saved. You can also do it by hand with **Summarize older sessions now**, and go back with **Send the whole log
again**. Notes can lose detail, so the app does this only when it has to. In a test on the demonstration game, notes
replaced 6,133 lines (508K tokens became 399K), and both questions asked afterwards, about the wizard's last spell slot
and the potion house rule, were answered correctly. Two questions are a check, not a measurement.

### Game report

![The report: each player's highlight, and what each character has left](docs/images/report.png)

A summary of where the game stands, each player's highlight and what their character has left. **Download as PDF** gives the whole night as a document with charts (who did the talking, how the judge ruled, lines
written down night by night), the rulings, the characters, the badges and the house rules. Chrome or Edge on your
computer prints it; without them it opens as a page you can print to PDF. `TABLEJUDGE_BROWSER` names another browser.

**SubQ:** one request with the same rulebook and log, asking for a fixed JSON shape and more reasoning than a ruling
gets. It is told what the judge already ruled tonight, and to list every spell and feature used before counting what is
left. On the demonstration game it read 508K tokens;
our runs took 100 to 340 seconds, and cost about 1 US cent with the rules and log already in SubQ's cache (about 6
cents without). The last run's spell slot, feature and magic item counts matched the campaign's own records. An earlier
version of the instructions got a count wrong, so check what matters.

## How it works

1. **It listens on your computer.** [Moonshine Voice](https://github.com/moonshine-ai/moonshine) turns speech into
   lines of text and tells the voices apart. Say who you are once ("Mira here, I'm playing the cleric") and it puts
   names on the lines. No audio is saved or sent anywhere.
2. **It keeps the log** of the whole game, this session and earlier ones.
3. **You ask.** Say "Judge, ...?" or type the question.
4. **SubQ Savant reads everything at once:** the whole rulebook and the whole game log, in one request.
5. **The code checks the answer.** The quoted rule must be in the rulebook word for word, or the page says it is not.

## How SubQ Savant is used

Every question goes to `subq-savant-1.4` as **one request of about half a million tokens**: the 364-page rulebook (1.4 million
characters) plus every line said so far (about 750,000 characters in the tests). Nothing is searched or ranked
beforehand, and nothing is summarized until a game has filled 90% of the 4M-token window. An answer such as "you have no third-level slot left" comes from counting what was used since
the last time you slept, somewhere among thousands of lines, and a house rule said once on the first night has to
beat the printed rule.

The rulebook and earlier lines come first and never change, so they are cached: after the first question of a
session (about 5 US cents), each one costs under a cent.

### Three years of play in one request

We also made up a campaign of 156 weekly game nights (157,000 lines) and added one more evening on top. With the
rulebook that is **3.5M tokens**, sent whole.

- **The ruling was right.** A player drank a potion as a bonus action. The judge said no and quoted a house rule said
  once, on the first night, 156 game nights earlier. It took 304 seconds and cost about 32 US cents, with only the
  rulebook cached.
- **The report's highlights, badges and house rules arrived** (409 seconds, about 31 US cents).
- **The counting did not hold up.** The report could not say how many spell slots or feature uses the three characters
  had left, although the log records every one. It said it was not sure. At half a million tokens the same report
  counted them correctly. On a long campaign, check counts yourself.

This is one ruling and one report: a check, not a measurement. `python -m tablejudge.demo long 156` writes the log.

## Does it need the long context? Measured, not assumed

Code invents a campaign and keeps the true count of everything. The same questions then go to Savant two ways: with
the whole rulebook and log, and to the same model with only a search box (keyword search and a line reader, up to 25
tool calls). Code does the scoring.

| | The judge: whole rulebook and log | Same model with a search box |
|---|---|---|
| Tidy log (`I cast Web.`) | 21 of 24 | 21 of 24 |
| Natural talk (`You know what? Web.`) | **22 of 24** | 19 of 24 |
| Typical wait | about 40 seconds | about 70 seconds |
| Cost per question | under 1 US cent | about half a cent |

On the tidy log the two tie. The second test was added after that tie: the same kind of game, told the way people
talk. Spells are named without "I cast", players mention spells they are not using, and rests and the house rule are
put in other words. The questions about concentration now say to leave time limits aside, and the only change to
either method's instructions was how the judge words its explanation.

Two limits. The test's spellcasters are level 5, which its log never states, so both methods had to assume it to
answer the spell slot questions. And both were measured before a later change to which sentence the judge quotes.

**The whole difference is one house rule**, asked about at three different moments. The table agreed that "if you want
to knock back a vial of anything, that is your whole action gone". Asked whether a healing potion is a bonus action,
the judge said no all three times. Search said yes all three times: the rulebook says bonus action, and nothing in the
question leads to a line about vials. On the other 21 questions both got 19.

So the long context earns its place when what decides a call was said in words nobody would think to search for. For
counting spell slots, search does as well, only more slowly. The judge's own mistakes were in long counts (a spell
missed or given to the wrong player, or not knowing how many slots a character has), plus one that was the test's
fault: a spell had run past its time limit, which the judge noticed and the test did not.

Both logs are machine-written games, not recordings of real tables. Every answer is saved in `runs/eval*/`.

## Run it

```bash
python -m venv .venv
.venv/Scripts/pip install -r requirements.txt        # .venv/bin/pip on macOS and Linux
cp .env.example .env                                  # then put your own SubQ key in .env
.venv/Scripts/python -m tablejudge.app --demo
```

Open http://127.0.0.1:8770. The first run downloads Moonshine's English models. `--demo` starts with the
demonstration game, and `--history yourfile.txt` with your own earlier sessions; leave both out to start a new campaign.

**Only looking?** `python -m tablejudge.app --demo --no-mic` needs no key and no microphone, and sends nothing: the
rulings, badges and report on the page are answers SubQ Savant gave about the demonstration game earlier. Asking
something new needs your own key.

Your key is read on your own computer and sent only to SubQ. Git ignores `.env`, so it cannot be published by
accident. The app stops after $1.90 of use; set `TABLEJUDGE_BUDGET` to change that.

- Test the code: `pip install pytest`, then `python -m pytest tests`
- Repeat the measurement: `python -m tablejudge.run judge`, `python -m tablejudge.run search`, then the same with `talk`

## Know before you use it

- **Tell your table it is listening**, and get everyone's agreement. The written log goes to SubQ when you ask a
  question, and already when you turn the microphone on, so it can be read ahead. SubQ may keep requests for up to
  60 days.
- **A rulebook you load goes to SubQ too,** with every question. Use only books you are allowed to share this way.
- **Rulings are written by AI and can be wrong.** Your game master decides.
- **It is not instant.** A ruling usually takes half a minute to a minute, sometimes longer. With years of play in the log, expect about five minutes.
- **Hearing is not perfect.** Words get misheard and two similar voices can be taken for one.
- The demonstration game is made up. No real person was recorded.

## Credits

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC,
available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0
International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Speech recognition and speaker identification: Moonshine Voice by Moonshine AI (MIT licence). The app also uses httpx
and NumPy (BSD licences) and python-sounddevice (MIT licence). Not affiliated
with or endorsed by Wizards of the Coast, Moonshine AI or Subquadratic. Code: MIT licence. The app's page uses the
Anton and Onest fonts (SIL Open Font License), loaded from Google Fonts.
