"""The test game is the same every run, and both ways of talking describe the same kind of game."""

from tablejudge import campaign, search


def test_the_tidy_test_is_repeatable():
    log, questions = campaign.build()
    again, _ = campaign.build()
    assert log == again and len(questions) == 24
    assert log[0] == f"DM: {campaign.HOUSE_RULE}"
    assert all(q["truth"] == "no" for q in questions if q["kind"] == "house")
    assert all(0 < q["at"] <= len(log) for q in questions)


def test_natural_talk_does_not_announce_casts_the_same_way():
    log, questions = campaign.build(seed=11, natural=True)
    assert len(questions) == 24
    assert log[0] == f"DM: {campaign.NATURAL_HOUSE_RULE}"
    assert not any("I cast " in line for line in log)
    assert not any("Long Rest" in line for line in log)


def test_search_finds_lines_and_reads_them_back_with_numbers():
    index = search.Index(["Mira: I cast Aid.", "DM: You finish a Long Rest.", "Theo: I cast Web."])
    assert index.search("long rest").startswith("2. DM:")
    assert index.search("cast", after=1) == "3. Theo: I cast Web."
    assert index.read(2, 5).splitlines()[0].startswith("2. ")
    assert index.search("dragon") == "No match."
