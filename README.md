# Table Judge

**A judge for your tabletop game that listens. Say "Judge, was that legal?"**

Halfway through a session someone casts a spell, and nobody can remember whether they still had a slot left, or what
house rule you agreed on weeks ago. Table Judge has been listening. It answers **Yes**, **No** or **Can't tell**,
says why, quotes the rule with its page number, and points to the moments in your own game that decide it.

**[Watch the two-minute demo (voices: elevenlabs.io)](web/media/table-judge.mp4)** (sound on; every voice is AI-generated).

Built for the SubQ Contextmaxxing contest. Plays with Dungeons & Dragons' free rules (SRD 5.2.1).

## Other games, and your earlier sessions

D&D's free rules are built in. In the app you can also:

- **Use another game's rulebook:** choose a PDF or text file, or paste a link to a web page. Only that one page is
  read, not the pages it links to. Scanned books cannot be read. Each game keeps its own log, and "Back to D&D" brings
  yours back. PDFs need `pdftotext` (part of Poppler; Git for Windows includes it).
- **Add an earlier session:** a text file with one `Name: words` line for each thing said. **Save the log** after a game
  and add it next time.
  The saved log keeps the time each line was said, so a ruling can show when its proof happened. The log is kept only while the app is running, so save it before you close.

The test results below are for D&D only. Other games have not been measured.

## On the page

- **Game and players first:** change the game or upload its rulebook.
- **Rules for tonight:** write a house rule under the table. It goes into the log, where the judge reads it like one
  said aloud.
- **Players:** add each player and their character. When a player says who they are, their voice is matched to
  that name; click it to correct it.
- **At the table:** turn the microphone on or off. It is the computer's default microphone, one for the whole
  table. A band under the table runs the latest moves and rulings.
- **The game in numbers:** game nights, hours of play, tokens read for each question, who did the talking and how
  the judge ruled.
- **Game report:** SubQ Savant reads the whole game and writes what happened, each player's highlight, the stars it
  picks and what each character has left, and you can download it. A star's quote is shown only if those words are in
  the log. On the demonstration game it read 508K tokens in 101 seconds, for
  about 5 US cents. Its spell slot, feature and magic item counts matched the campaign's own; it could not name one
  spell a player was still concentrating on. That is one run, not a measurement.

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
characters) plus every line said so far (about 750,000 characters in the tests). Nothing is searched, ranked or
summarised beforehand. An answer such as "you have no third-level slot left" comes from counting what was used since
the last time you slept, somewhere among thousands of lines, and a house rule said once on the first night has to
beat the printed rule.

The rulebook and earlier lines come first and never change, so they are cached: after the first question of a
session (about 5 US cents), each one costs under a cent.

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
.venv/Scripts/python -m tablejudge.app --history data/demo-history.txt
```

Open http://127.0.0.1:8770. The first run downloads Moonshine's English models. `--no-mic` lets you type questions
without a microphone. Leave out `--history` to start a new campaign.

Your key is read on your own computer and sent only to SubQ. Git ignores `.env`, so it cannot be published by
accident. The app stops after $1.90 of use; set `TABLEJUDGE_BUDGET` to change that.

- Test the code: `pip install pytest`, then `python -m pytest tests`
- Repeat the measurement: `python -m tablejudge.run judge`, `python -m tablejudge.run search`, then the same with `talk`
- Rebuild the demo: `python -m tablejudge.demo speak`, `python -m tablejudge.demo rule`, `python -m tablejudge.video plan`.
  The frames are then drawn in a browser by `web/video.html`, collected by `tools/frames_in.py` and joined with
  ffmpeg. The voices are free Kokoro ones unless you set `TABLEJUDGE_VOICES=elevenlabs` and `ELEVENLABS_API_KEY`.

## Know before you use it

- **Tell your table it is listening**, and get everyone's agreement. When you ask a question, the written log goes to
  SubQ, which may keep requests for up to 60 days.
- **A rulebook you load goes to SubQ too,** with every question. Use only books you are allowed to share this way.
- **Rulings are written by AI and can be wrong.** Your game master decides.
- **It is not instant.** A ruling usually takes half a minute to a minute, sometimes longer.
- **Hearing is not perfect.** Words get misheard and two similar voices can be taken for one.
- Every voice in the demo video is **AI-generated**; no person was recorded. They are ElevenLabs voices
  (elevenlabs.io), made on the free plan for non-commercial use, so the code licence does not cover them. The replay
  page in `site/` is silent. The app itself speaks with a free Kokoro voice through Moonshine.

## Credits

This work includes material from the System Reference Document 5.2.1 ("SRD 5.2.1") by Wizards of the Coast LLC,
available at https://www.dndbeyond.com/srd. The SRD 5.2.1 is licensed under the Creative Commons Attribution 4.0
International License, available at https://creativecommons.org/licenses/by/4.0/legalcode.

Speech recognition, speaker identification and voices: Moonshine Voice by Moonshine AI (MIT licence). Not affiliated
with or endorsed by Wizards of the Coast, Moonshine AI or Subquadratic. Code: MIT licence. The app's page uses the
Anton and Onest fonts (SIL Open Font License), loaded from Google Fonts.
