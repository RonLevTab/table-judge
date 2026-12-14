"""What the app makes of what it hears, and what the quote check accepts."""

import pytest

from lawyer import judge, rules, subq
from lawyer.app import CALL, Session, introduced, local


def test_names_are_learned_from_introductions_only():
    assert introduced("Quick roll call before we go on I Am, the Dungeon Master.") == "DM"
    assert introduced("Mira here I am playing the cleric tonight.") == "Mira"
    assert introduced("I am Theo the wizard I brought snacks.") == "Theo"
    assert introduced("This is Bram, the fighter.") == "Bram"
    assert introduced("This is a trap, obviously.") is None
    assert introduced("I am out of spell slots.") is None


def test_saying_judge_asks_a_question():
    session, asked = Session([]), []
    session.ask = asked.append
    session.heard(1, 0, "I am Theo the wizard.")
    session.heard(2, 0, "Judge's Bram allowed to do that.")
    session.heard(3, 0, "The judge in town hates us.")
    assert asked == ["Theo asks: Is Bram allowed to do that."]
    assert CALL.match("Hey judge, can I?").group(1) == "can I?"


def test_a_revised_line_is_replaced_not_repeated():
    session = Session(["DM: earlier."])
    session.heard(1, None, "Fireball.")
    session.heard(1, 1, "Fireball!")
    assert session.log() == ["DM: earlier.", "Speaker 2: Fireball!"]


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
