"""What the app makes of what it hears, and what the quote check accepts."""

import threading
import time

import pytest

from tablejudge import app, judge, rules, subq
from tablejudge.app import CALL, Session, introduced, local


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
