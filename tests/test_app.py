"""What the app makes of what it hears, and what the quote check accepts."""

import json
import sys
import threading
import time
import types

import pytest

import tablejudge
from tablejudge import app, judge, pdf, rules, subq
from tablejudge.app import CALL, Session, introduced, local, basis


def test_names_are_learned_from_introductions_only():
    assert introduced("Quick roll call before we go on I Am, the Dungeon Master.") == "DM"
    assert introduced("Mira here I am playing the cleric tonight.") == "Mira"
    assert introduced("I am Theo the wizard I brought snacks.") == "Theo"
    assert introduced("This is Bram, the fighter.") == "Bram"
    assert introduced("This is a trap, obviously.") is None
    assert introduced("I am out of spell slots.") is None


def test_saying_judge_asks_a_question():
    session, asked = Session([]), []
    session.ask = lambda said, line: asked.append((said, line))
    session.heard(1, 0, "I am Theo the wizard.")
    session.heard(2, 0, "Judge's Bram allowed to do that.")
    session.heard(3, 0, "The judge in town hates us.")
    assert asked == [("Is Bram allowed to do that.", 2)]
    assert CALL.match("Hey judge, can I?").group(1) == "can I?"


def test_words_show_while_they_are_spoken_and_voice_has_a_loudness():
    listen = pytest.importorskip("tablejudge.listen", reason="needs moonshine_voice")
    heard, saying = [], []
    on_event = listen._listener(lambda *line: heard.append(line), saying.append)
    line = type("Line", (), {"line_id": 7, "text": " Judge, was ", "speaker_spans": []})()
    on_event(type("LineTextChanged", (), {"line": line})())
    line.text = "Judge, was that legal?"
    on_event(type("LineCompleted", (), {"line": line})())
    on_event(type("LineSpeakersChanged", (), {"line": line})())
    assert saying == ["Judge, was", ""]
    assert heard == [(7, None, "Judge, was that legal?")] * 2
    assert listen.loudness([0.0] * 100) == 0.0
    assert 0.3 < listen.loudness([0.05, -0.05] * 50) < listen.loudness([0.2, -0.2] * 50) <= 1.0


def test_the_voice_bars_hear_every_block_the_microphone_gets(monkeypatch):
    listen = pytest.importorskip("tablejudge.listen", reason="needs moonshine_voice")
    levels, passed = [], []
    monkeypatch.setattr(listen.MicTranscriber, "_open_input_stream", lambda self, rate, callback: callback)
    callback = listen._Measured(levels.append)._open_input_stream(16000, lambda *block: passed.append(block))
    callback([0.2, -0.2], 2, None, None)
    assert levels == [listen.loudness([0.2, -0.2])] and passed == [([0.2, -0.2], 2, None, None)]


def test_a_revised_line_is_replaced_not_repeated():
    session = Session(["DM: earlier."])
    session.heard(1, None, "Fireball.")
    session.heard(1, 1, "Fireball!")
    assert session.log() == ["DM: earlier.", "Speaker 2: Fireball!"]


def test_a_corrected_speaker_renames_the_question_and_what_is_sent(monkeypatch):
    sent, done = [], threading.Event()

    def fake(client, log, question, book=None):
        sent.append((log[-1], question))
        done.set()
        return {"verdict": "no", "why": "", "quote": "", "lines": []}

    monkeypatch.setattr(judge, "ask", fake)
    monkeypatch.setattr(app, "SETTLE", 0.3)
    session = Session([])
    session.client = object()
    session.heard(1, 3, "I am Theo the wizard.")
    session.heard(2, 1, "This is Bram the fighter.")
    session.heard(3, 3, "Judge, can I do that?")  # first taken for Theo
    session.heard(3, 1, "Judge, can I do that?")  # then corrected to Bram
    assert done.wait(5)
    line, question = sent[0]
    assert line == "Bram: Judge, can I do that?"
    assert question.endswith("Bram asks: can I do that?")
    assert session.state()["rulings"][0]["question"] == "Bram asks: can I do that?"


def test_quotes_are_checked_against_the_book():
    assert rules.find_quote("On a turn, you can expend only one spell slot to cast a spell.") == 105
    assert rules.find_quote("On a turn, you can expend as many spell slots as you like.") is None


def test_names_follow_revised_speakers_and_known_players():
    session = Session(["Bram: I attack."])
    session.heard(1, 0, "This is Bran the fighter.")
    session.heard(2, 0, "My turn.")
    assert session.log()[-1] == "Bram: My turn."
    session.heard(1, 1, "This is Bran the fighter.")  # the first line turns out to be another voice
    assert session.log()[-2:] == ["Bram: This is Bran the fighter.", "Speaker 1: My turn."]


def test_only_the_local_page_is_served():
    assert local("127.0.0.1:8770", None) and local("localhost:8770", "http://localhost:8770")
    assert not local("localhost.example.com:8770", None)
    assert not local("127.0.0.1.example.com", None)
    assert not local("127.0.0.1:8770", "https://example.com")


def test_a_house_rule_is_shown_as_said_at_the_table():
    log = ["DM: One house rule. A potion takes your whole action."]
    ruling = judge.check({"quote": "A potion takes your whole action.", "lines": [1, 9]}, log)
    assert (ruling["quoted"], ruling["said_at"], ruling["lines"]) == (False, 1, [1])


def test_the_key_comes_from_env_and_an_empty_one_is_reported(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    monkeypatch.delenv("SUBQ_API_KEY", raising=False)
    monkeypatch.setenv("SUBQ_ENV_FILE", str(env))
    env.write_text("# a comment\nSUBQ_API_KEY=\n", encoding="utf-8")
    with pytest.raises(subq.SubQError, match="no API key"):
        subq.load_key()
    env.write_text("SUBQ_API_KEY=not-a-real-key\n", encoding="utf-8")
    assert subq.load_key() == "not-a-real-key"


PAGE = b"""<!doctype html><html><head><title>Lantern Run rules</title><script>var hidden = "script words";</script></head>
<body><nav>Menu Shop Login</nav><h1>Lantern Run</h1>
<p>Each player starts with three lanterns. A player may light only one lantern on their turn.</p>
<p>A lantern that has been lit stays lit until the storm card is drawn. The storm puts every lantern out.</p>
<footer>Copyright notice</footer></body></html>"""


def test_a_web_page_becomes_a_rulebook_without_its_menus():
    book = rules.load("lantern-run.html", PAGE, "text/html")
    assert book.title == "Lantern Run rules" and not book.builtin
    assert "Menu" not in book.text and "script words" not in book.text and "Copyright" not in book.text
    assert book.find("A player may light only one lantern on their turn.") == (True, None)
    assert book.find("A player may light two lanterns on their turn.") == (False, None)


def test_only_readable_rulebooks_and_web_links_are_taken():
    with pytest.raises(ValueError, match="Hardly any text"):
        rules.load("empty.txt", b"Too short.")
    with pytest.raises(ValueError, match="http"):
        rules.fetch("file:///C:/Windows/win.ini")


def test_other_games_get_a_judge_without_dnd_words():
    book = rules.load("lantern-run.html", PAGE, "text/html")
    other = judge.messages(["Ann: hello."], "May I?", book)[0]["content"]
    assert "Dungeons" not in judge.ANY_GAME and "spell slot" not in judge.ANY_GAME and "Lantern Run" in other
    built_in = judge.messages(["Ann: hello."], "May I?", rules.dnd())[0]["content"]
    assert built_in.startswith(judge.SYSTEM) and "playing Dungeons & Dragons" in built_in


def test_each_game_keeps_its_own_log():
    session = Session(["DM: earlier."])
    session.heard(1, 0, "I am Theo the wizard.")
    session.use(rules.load("lantern-run.html", PAGE, "text/html"))
    assert session.log() == [] and not session.state()["book"]["builtin"]
    session.heard(1, 0, "A late correction from the other game.")
    assert session.log() == []
    session.use(rules.dnd())
    assert session.log() == ["DM: earlier.", "Theo: I am Theo the wizard."]


def test_an_earlier_session_goes_before_today():
    session = Session([])
    session.heard(1, 0, "This is Bran the fighter.")
    assert session.add_session("Bram: I attack.\n\nDM: You miss.\n") == 2
    assert session.log() == ["Bram: I attack.", "DM: You miss.", "Bram: This is Bran the fighter."]
    with pytest.raises(ValueError):
        session.add_session("  \n")


def test_each_line_keeps_its_time_which_the_judge_is_not_sent(monkeypatch):
    sent, done = [], threading.Event()

    def fake(client, log, question, book=None):
        sent.append(log)
        done.set()
        return {"verdict": "no", "why": "", "quote": "", "lines": [1, 2], "said_at": 1}

    monkeypatch.setattr(judge, "ask", fake)
    session = Session(["[2026-09-03 19:00] DM: A house rule.", "Theo: No time on this one."])
    session.client = object()
    session.heard(1, 0, "I am Theo the wizard.")
    assert session.saved()[:2] == ["[2026-09-03 19:00] DM: A house rule.", "Theo: No time on this one."]
    again = Session(session.saved())
    assert again.log() == session.log() and again.times() == session.times()
    assert session.state()["lines"][0]["when"] == session.times()[2]
    session.ask("Was that allowed?")
    assert done.wait(5)
    assert sent[0][0] == "DM: A house rule."
    for _ in range(50):
        if not session.rulings[0]["waiting"]:
            break
        time.sleep(0.02)
    assert [e["when"] for e in session.rulings[0]["evidence"]] == ["2026-09-03 19:00", None]
    assert session.rulings[0]["said_when"] == "2026-09-03 19:00"


def test_the_dnd_pdf_reads_like_the_built_in_text():
    pdf = rules.TEXT.parent / "SRD_CC_v5.2.1.pdf"
    if not pdf.exists():
        pytest.skip("the PDF is not part of the repository")
    book = rules.load(pdf.name, pdf.read_bytes())
    assert book.find("On a turn, you can expend only one spell slot to cast a spell.") == (True, 105)


def test_a_written_house_rule_goes_into_the_log_and_is_not_a_player():
    session = Session(["[2026-09-03 19:00] Theo: I cast Web."])
    with pytest.raises(ValueError):
        session.add_rule("   ")
    session.add_rule("  Flanking   gives advantage. ")
    assert session.log()[-1] == "Table rule: Flanking gives advantage."
    assert [r["text"] for r in session.state()["rules"]] == ["Flanking gives advantage."]
    assert session.players() == []
    assert [t["who"] for t in session.stats()["talk"]] == ["Theo"]
    again = Session(session.saved())
    assert [r["text"] for r in again.rules_written()] == ["Flanking gives advantage."]
    assert "Table rule" not in again.known


def test_the_game_is_counted_in_nights_minutes_and_words():
    session = Session(["[2026-09-03 19:00] DM: one two three", "[2026-09-03 20:30] Theo: four",
                       "[2026-09-10 19:00] DM: five", "[2026-09-10 19:30] Bram: six"])
    stats = session.stats()
    assert (stats["nights"], stats["earlier_minutes"], stats["tonight_minutes"]) == (2, 120, 0)
    assert [(t["who"], round(t["share"], 2)) for t in stats["talk"]] == [("DM", 0.67), ("Theo", 0.17), ("Bram", 0.17)]


def test_the_report_is_asked_for_after_the_whole_log(monkeypatch):
    asked = []

    class Client:
        def chat(self, messages, **how):
            asked.append(messages)
            written = {"summary": "Fine.", "tonight": ["A fight."], "house_rules": [],
                       "players": [{"name": "Theo", "highlight": "The web.", "did": "Web.", "spent": ["Web", "Web"], "left": "Nothing."}],
                       "badges": [{"title": "Winner", "who": "DM", "why": "Short.", "quote": "\u201cLast night.\u201d"},
                                  {"title": "Best spell", "who": "Theo", "why": "Brave.", "quote": "I never said this."}]}
            return {"content": json.dumps(written), "seconds": 3.0, "usage": {"prompt_tokens": 1000}}

    with pytest.raises(ValueError):
        Session([]).write_report()
    session = Session(["[2026-09-03 19:00] DM: Old night.", "[2026-09-10 19:00] DM: Last night."])
    session.client = Client()
    session.rulings.append({"question": "Was that legal?", "verdict": "no", "why": "No slot.", "lines": [], "waiting": False})
    session.write_report()
    for _ in range(100):
        if not session.report["waiting"]:
            break
        time.sleep(0.02)
    assert session.report["summary"] == "Fine." and session.report["tokens"] == 1000
    assert "1. DM: Old night." in asked[0][1]["content"]
    assert "3. The judge ruled 'no' on \"Was that legal?\": No slot." in asked[0][1]["content"]
    assert "from log line 2 on" in asked[0][2]["content"]  # nothing said tonight: the last night is reported
    assert [b["quote"] for b in session.report["badges"]] == ["Last night.", ""]  # only words really said are quoted
    page = pdf.page(session.report_facts())
    assert ">Theo</h3>" in page and "The web." in page and "Web; Web" in page and "Winner" in page and "“Last night.”" in page
    assert "I never said this" not in page and "seconds" not in page  # the time taken is kept in the file, not shown


def test_the_report_file_keeps_its_cost_as_a_property_and_escapes_what_was_said():
    session = Session(["[2026-09-03 19:00] DM: A night."])
    session.report = {"waiting": False, "summary": "<script>alert(1)</script>", "tonight": [], "players": [], "badges": [],
                      "house_rules": [], "tokens": 1000, "seconds": 3.4}
    assert "<script" not in pdf.page(session.report_facts())
    plain = (b"%PDF-1.4\n3 0 obj\n<</Title (x)>>\nendobj\nxref\n0 1\ntrailer\n<</Size 4\n/Root 1 0 R\n/Info 3 0 R>>\n"
             b"startxref\n40\n%%EOF\n")
    kept = pdf.with_keywords(plain, "tokens read: 1000; seconds taken: 3")
    assert kept.startswith(plain) and b"/Title (x)\n/Keywords (tokens read: 1000; seconds taken: 3)>>" in kept and b"/Prev 40" in kept
    assert int(kept.rsplit(b"startxref\n", 1)[1].split()[0]) == kept.rindex(b"\nxref\n") + 1


def test_a_listed_player_gets_the_voice_that_says_the_next_full_sentence():
    session = Session([])
    session.listening = True
    with pytest.raises(ValueError):
        session.enroll("Ron")
    session.add_player("Ron", "warrior")
    session.heard(1, 0, "We are setting the table now.")  # said before the lesson
    number = session.enroll(" ron ")
    session.heard(1, 0, "We are setting the table now.")
    session.heard(2, 1, "Okay then.")  # too short to tell a voice by
    assert not session.enrolling["done"]
    session.heard(3, 1, "I am ready to roll the dice.")
    assert session.enrolling["done"] and session.enrolling["id"] == number and session.name(1) == "Ron"
    session.heard(3, 2, "I am ready to roll the dice.")  # who spoke is corrected: the name follows
    assert session.name(2) == "Ron" and session.name(1) != "Ron"
    session.enroll("")
    session.heard(4, 3, "Somebody else is talking now.")
    assert session.name(3) != "Ron"


def test_reading_ahead_happens_once_and_a_question_waits_for_it():
    asked = []

    class Client:
        def chat(self, messages, **how):
            if how["tag"] == "warm":
                time.sleep(0.3)
            asked.append(how["tag"])
            return {"content": json.dumps({"verdict": "unclear", "why": "", "quote": "", "lines": []}), "seconds": 1.0, "usage": {}}

    session = Session(["DM: A night."])
    session.client = Client()
    session.warm()
    session.warm()  # already reading
    session.ask("Was that legal?")
    for _ in range(200):
        if session.rulings and not session.rulings[0]["waiting"]:
            break
        time.sleep(0.02)
    session.warm()  # read a moment ago
    time.sleep(0.05)
    assert asked == ["warm", "judge"]


def test_the_demo_game_loads_with_its_saved_answers_and_can_be_cleared():
    session = Session([])
    session.add_player("Ron")
    session.load_demo()  # nothing is sent: there is no client
    state = session.state()
    assert [p["name"] for p in session.roster] == ["Theo", "Bram", "Mira"] and len(state["report"]["badges"]) == 7
    assert [r["basis"] for r in state["rulings"]] == ["Rulebook, page 32", "A house rule"]
    log = session.log()
    assert all(log[e["n"] - 1] == e["text"] for r in state["rulings"] for e in r["evidence"])  # proof still points right
    session.clear()
    assert session.log() == [] and session.rulings == [] and session.report is None and session.roster == []
    assert session.client is None


def test_a_ruling_says_what_decided_it():
    house = ["Drinking a potion takes your whole action, not a bonus action."]
    assert basis({"quoted": True, "page": 12}, house) == "Rulebook, page 12"
    assert basis({"said_at": 3, "quote": "At this table drinking a potion takes your whole action, not a bonus action."}, house) == "A house rule"
    assert basis({"said_at": 3, "quote": "I cast Fireball on all of them."}, house) == "Said at your table"
    assert basis({"quote": "Made up."}, house) == "No matching sentence"
    heard = [{"text": "DM: One house rule. A vial takes your action."}]
    assert basis({"said_at": 1, "quote": "A vial takes your action.", "evidence": heard}, []) == "A house rule"


def test_players_are_listed_beside_the_log_and_saved_with_it():
    session = Session(["[2026-09-03 19:00] DM: A night.", "At the table: Theo, wizard"])
    assert session.roster == [{"name": "Theo", "role": "wizard"}] and len(session.log()) == 1
    session.add_player(" Bram ", "fighter")
    session.add_player("bram", "Fighter")  # the same player again: the character is corrected
    with pytest.raises(ValueError):
        session.add_player("  ")
    assert [p["name"] for p in session.roster] == ["Theo", "bram"]
    assert session.table_note() == ["At the table: Theo (wizard), bram (Fighter)."]
    session.heard(1, 0, "I am Teo the wizard.")  # misheard, and snapped to the listed name
    assert session.players()[0]["name"] == "Theo"
    again = Session(session.saved())
    assert again.roster == session.roster and again.log() == session.log()
    session.remove_player("bram")
    assert [p["name"] for p in session.roster] == ["Theo"]


def test_the_ticker_runs_moves_and_rulings_not_questions_or_introductions():
    session = Session(["[2026-09-03 19:00] DM: The old night ended."])
    assert [x["text"] for x in session.news()] == ["The old night ended."]
    session.heard(1, 0, "I am Theo the wizard.")
    session.heard(2, 0, "Fireball on all of them.")
    session.add_rule("Flanking gives advantage.")
    session.rulings.append({"after": len(session.log()), "verdict": "no", "why": "No slot is left. It was used.", "waiting": False})
    session.heard(3, 0, "Then I run.")
    assert [(x["who"], x["verdict"]) for x in session.news()] == [("Theo", ""), ("New rule", ""), ("Judge", "no"), ("Theo", "")]
    assert app.short("One. " + "word " * 40) == "One."


def nights(*days):
    return [f"[2026-09-{day:02d} 19:00] Theo: Night {day}." for day in days]


def waited(done):
    for _ in range(200):
        if done():
            return
        time.sleep(0.02)
    raise AssertionError("took too long")


def test_notes_stand_in_for_all_but_the_latest_nights(monkeypatch):
    asked = []
    monkeypatch.setattr(judge, "summarize", lambda client, log, book: asked.append(log) or ["Theo has no slots."])
    session = Session(nights(1, 2, 3, 4))
    session.client = object()
    assert session.can_summarize() and session.memory()["summarized"] is None
    session.shorten()
    waited(lambda: not session.shrinking)
    assert asked == [["Theo: Night 1.", "Theo: Night 2."]] and len(session.log()) == 4  # the whole log is kept
    kept, times, notes, covers = session.sent(session.log(), session.times())
    assert kept == ["Earlier play: Theo has no slots.", "Theo: Night 3.", "Theo: Night 4."]
    assert times[0] is None and (notes, covers) == (1, 2)
    assert session.memory()["summarized"] == {"notes": 1, "replaced": 2} and not session.can_summarize()

    def fake(client, log, question, book):
        return {"verdict": "no", "why": "", "quote": "", "lines": [1, 3], "usage": {}, "said_at": None}

    monkeypatch.setattr(judge, "ask", fake)
    session.ask("Any slot left?")
    waited(lambda: not session.rulings[-1]["waiting"])
    # a note has no line of its own; the other line is numbered as in the whole log
    assert [e["n"] for e in session.rulings[-1]["evidence"]] == [0, 4] and session.rulings[-1]["lines"] == [4]
    session.shorten(undo=True)
    assert session.memory()["summarized"] is None


def test_a_nearly_full_game_is_summarized_before_the_next_question(monkeypatch):
    monkeypatch.setattr(judge, "summarize", lambda client, log, book: ["Short."])
    monkeypatch.setattr(app, "WINDOW", 100)
    session = Session(nights(1, 2, 3))
    session.client = object()
    session.make_room()
    assert session.summary["covers"] == 1 and not session.shrinking
    with pytest.raises(ValueError):
        session.shorten(undo=True)  # the whole log no longer fits
    assert app.chunks(["abc", "de", "f"], 4) == [["abc"], ["de", "f"]]


def test_badges_stay_up_while_the_report_is_written_again(monkeypatch):
    held = threading.Event()
    monkeypatch.setattr(judge, "report", lambda *a, **k: held.wait(5) and {"badges": []})
    session = Session(nights(1))
    session.client = object()
    session.report = {"badges": [{"title": "Winner", "who": "Theo"}], "waiting": False}
    session.write_report()
    assert session.state()["report"]["badges"] == [{"title": "Winner", "who": "Theo"}] and session.report["waiting"]
    held.set()
    waited(lambda: not session.report["waiting"])
    assert session.report["badges"] == []
    assert set(judge._BADGE["items"]["required"]) >= {"title", "who", "why", "quote", "icon", "tally"}


def test_the_microphone_can_be_turned_off_and_on(monkeypatch):
    calls = []

    class Mic:
        def pause(self):
            calls.append("pause")

        def resume(self):
            calls.append("resume")

    fake = types.SimpleNamespace(microphone=lambda heard, saying=None, level=None: calls.append("open") or Mic())
    monkeypatch.setitem(sys.modules, "tablejudge.listen", fake)
    monkeypatch.setattr(tablejudge, "listen", fake, raising=False)
    session = Session([])
    reads = []
    monkeypatch.setattr(session, "warm", lambda: reads.append("read ahead"))  # no request is made here

    def switch(on):
        session.switch_mic(on)
        for _ in range(100):
            if not session.starting:
                break
            time.sleep(0.02)

    switch(True)
    assert session.listening
    switch(False)
    switch(True)
    assert calls == ["open", "pause", "resume"] and session.listening


def test_pausing_lets_go_of_the_device(monkeypatch):
    listen = pytest.importorskip("tablejudge.listen")
    done = []
    stream = types.SimpleNamespace(stop=lambda: done.append("stop"), close=lambda: done.append("close"))
    mic = listen._Measured(lambda level: None)
    mic._sd_stream = stream
    mic.pause()
    assert done == ["stop", "close"] and mic._sd_stream is None
    monkeypatch.setattr(mic, "_start_listening", lambda: done.append("open"))
    mic.resume()
    assert done[-1] == "open" and mic._should_listen
