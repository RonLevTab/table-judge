"""A made-up campaign, long enough to matter, where code knows how everything stands.

Code plays the table: it only ever does legal things, keeps count, and writes down what is said. At chosen moments
it asks questions whose answers follow from its own counts and from the rulebook.

There are two ways of talking. The tidy table announces everything the same way ("I cast Web."). The natural one says
it as people do ("You know what? Web."), mentions spells without casting them, and states its house rule in its own
words. Both are the same game underneath.
"""

from __future__ import annotations

import random
from datetime import datetime, timedelta

from . import rules

SLOTS = {1: 4, 2: 3, 3: 2}  # a level 5 cleric or wizard
ORDINAL = {1: "first", 2: "second", 3: "third"}
CLERIC = ["Bless", "Guiding Bolt", "Healing Word", "Cure Wounds", "Spiritual Weapon", "Aid", "Hold Person",
          "Spirit Guardians"]
WIZARD = ["Magic Missile", "Sleep", "Misty Step", "Web", "Mirror Image", "Fireball", "Haste", "Fly"]
ITEMS = ["Cloak of Protection", "Boots of Elvenkind", "Amulet of Health", "Ring of Warmth", "Goggles of Night",
         "Bracers of Archery"]
HOUSE_RULE = ("Before we start, one house rule. At this table, drinking a potion takes your whole action, "
              "not a bonus action.")
PLACES = ["the crypt", "the old mill", "the flooded mine", "the watchtower", "the salt road", "the lantern market",
          "the chapel cellar", "the reed marsh", "the collapsed bridge", "the archive"]
FOES = ["skeletons", "goblins", "cultists", "giant spiders", "bandits", "ghouls", "wolves", "animated armours"]
SIGHTS = ["smells of wet stone", "is darker than you expected", "has claw marks along one wall",
          "is silent except for dripping water", "is littered with broken crates", "glows faintly green",
          "has a door that will not quite close", "is colder than the night outside"]
THINGS = ["lever", "painting", "well", "statue", "bookshelf", "trapdoor", "fireplace", "banner", "chest", "map"]
PEOPLE = ["innkeeper", "ferryman", "sexton", "toll keeper", "herbalist", "captain", "beggar", "scribe"]
TALK = [
    "I want to look behind the {thing} before we go on.", "Can we ask the {person} about the {thing}?",
    "I really do not trust that {person}.", "Who wrote down the name of the {person}?",
    "I am drawing a map of this.", "Pass the crisps, please.", "What did the {person} say about the {thing}?",
    "My character would definitely poke the {thing}.", "Let us not split up this time.",
    "Is there anything odd about the {thing}?", "I keep watch while the others search.",
    "Remind me, was the {person} the one with the limp?", "I listen at the door.", "That {thing} is a trap, obviously.",
]

# How people actually put it.
NATURAL_HOUSE_RULE = ("Oh, and before I forget: at my table nobody takes a quick sip mid-fight. If you want to knock "
                      "back a vial of anything, that is your whole action gone.")
NATURAL_CAST = ["{name}. Do it.", "Alright, I am throwing {name} at them.", "You know what? {name}.", "{name} time.",
                "I will go with {name}, straight at the big one.", "Give me {name}, please."]
NATURAL_UPCAST = ["{name}, and I will burn a {level} level on it.", "Putting {name} up at {level} level for this one."]
NATURAL_LONG_REST = ["Right, you sleep the whole night through and wake up fresh.",
                     "Eight quiet hours later the sun is up and every one of you is properly rested."]
NATURAL_SHORT_REST = ["You take an hour to eat and patch yourselves up.",
                      "An hour passes while you sit on the stairs and catch your breath."]
SPELL_TALK = ["Should I have used {spell} there?", "I am saving {spell} for the big one.",
              "Remember when {spell} got us out of that mess?", "Would {spell} even work down here?",
              "Do not let me waste {spell} on these."]


class Table:
    def __init__(self, seed: int, natural: bool = False):
        self.natural = natural
        self.r = random.Random(seed)
        self.log: list[str] = []
        self.spells = {n: rules.spell(n) for n in CLERIC + WIZARD}
        self.slots = {"Mira": dict(SLOTS), "Theo": dict(SLOTS)}
        self.holding: dict[str, str | None] = {"Mira": None, "Theo": None}
        self.surge, self.wind = 1, 3
        self.attuned: list[str] = []
        self.conc_casts: dict[str, list[str]] = {"Mira": [], "Theo": []}

    def say(self, who: str, words: str) -> None:
        self.log.append(f"{who}: {words}")

    def chatter(self, lines: int) -> None:
        for _ in range(lines):
            if self.natural and self.r.random() < 0.07:
                who = self.r.choice(["Mira", "Theo"])
                book = CLERIC if who == "Mira" else WIZARD
                self.say(who, self.r.choice(SPELL_TALK).format(spell=self.r.choice(book)))
            elif self.r.random() < 0.45:
                self.say("DM", f"Past {self.r.choice(PLACES)}, the next room {self.r.choice(SIGHTS)}. "
                               f"You notice a {self.r.choice(THINGS)} and hear about a {self.r.choice(PEOPLE)}.")
            else:
                line = self.r.choice(TALK).format(thing=self.r.choice(THINGS), person=self.r.choice(PEOPLE))
                self.say(self.r.choice(["Mira", "Theo", "Bram"]), line)

    def cast(self, who: str) -> None:
        book = CLERIC if who == "Mira" else WIZARD
        choices = [s for s in book if any(self.slots[who][lv] for lv in range(self.spells[s]["level"], 4))]
        if not choices:
            self.say(who, "I am out of the good stuff. I hit it with my staff.")
            return
        name = self.r.choice(choices)
        base = self.spells[name]["level"]
        free = [lv for lv in range(base, 4) if self.slots[who][lv]]
        level = free[0] if self.r.random() < 0.8 else self.r.choice(free)
        self.slots[who][level] -= 1
        if self.natural:
            phrases = NATURAL_UPCAST if level > base else NATURAL_CAST
            self.say(who, self.r.choice(phrases).format(name=name, level=ORDINAL[level]))
        elif level > base:
            self.say(who, f"I cast {name} using a {ORDINAL[level]} level slot.")
        else:
            self.say(who, self.r.choice([f"I cast {name}.", f"Okay, {name} this time.", f"Let me use {name} here.",
                                         f"{name}, right on them."]))
        if self.spells[name]["concentration"]:
            self.holding[who] = name
            self.conc_casts[who].append(name)

    def hit(self, who: str) -> None:
        self.say("DM", f"{who}, you take {self.r.randint(3, 14)} damage.")
        if who in self.holding and self.holding[who]:
            self.say("DM", "Make a Constitution saving throw to keep your concentration.")
            if self.r.random() < 0.35:
                self.say(who, f"That is a {self.r.randint(2, 8)}. I fail it.")
                self.holding[who] = None
            else:
                self.say(who, f"{self.r.randint(13, 22)}. I keep it.")

    def fight(self) -> None:
        foe = self.r.choice(FOES)
        self.say("DM", f"{self.r.randint(2, 6)} {foe} come at you in {self.r.choice(PLACES)}. Roll initiative.")
        for turn in range(1, self.r.randint(2, 4) + 1):
            for who in self.r.sample(["Mira", "Theo", "Bram"], 3):
                self.say("DM", f"Round {turn}. {who}, you are up.")
                if who == "Bram":
                    if self.surge and self.r.random() < 0.12:
                        self.say(who, self.r.choice(["Action Surge! I swing again.", "I will use my Action Surge."]))
                        self.surge = 0
                    elif self.wind and self.r.random() < 0.15:
                        self.say(who, self.r.choice(["Second Wind as a bonus action.", "I catch my breath with Second Wind."]))
                        self.wind -= 1
                    else:
                        self.say(who, "I attack with my longsword, then attack again.")
                elif self.r.random() < 0.3:
                    self.cast(who)
                else:
                    self.say(who, self.r.choice(["I take the Dodge action.", "I move up behind cover and use a cantrip.",
                                                 "I use a cantrip on the nearest one."]))
                self.say("DM", f"Got it. {self.r.choice(['That lands.', 'That misses.', 'It staggers.', 'Nice.'])}")
                if self.r.random() < 0.22:
                    self.hit(who)
        self.say("DM", f"The last of the {foe} falls. The fight is over.")

    def rest(self, long: bool) -> None:
        if long:
            self.say("DM", self.r.choice(NATURAL_LONG_REST) if self.natural else "You make camp, and you all finish a Long Rest.")
            self.slots = {"Mira": dict(SLOTS), "Theo": dict(SLOTS)}
            self.surge, self.wind = 1, 3
            self.holding = {"Mira": None, "Theo": None}
        else:
            self.say("DM", self.r.choice(NATURAL_SHORT_REST) if self.natural else "You barricade the door and finish a Short Rest.")
            self.surge, self.wind = 1, min(3, self.wind + 1)

    def find_item(self) -> None:
        spare = [i for i in ITEMS if i not in self.attuned]
        if len(self.attuned) < 3 and spare:
            item = self.r.choice(spare)
            self.say("DM", f"Among the loot is a {item}.")
            self.say("Bram", f"That is mine. I spend the time and attune to the {item}.")
            self.attuned.append(item)

    def questions(self) -> list[dict]:
        """Every question worth asking at this moment, with the answer code worked out."""
        out = []

        def ask(kind: str, text: str, yes: bool) -> None:
            out.append({"kind": kind, "question": text, "truth": "yes" if yes else "no", "at": len(self.log)})

        for who in ("Mira", "Theo"):
            for level in (1, 2, 3):
                ask("slots", f"Does {who} still have a level {level} spell slot to spend?", self.slots[who][level] > 0)
            for name in list(dict.fromkeys(reversed(self.conc_casts[who])))[:2]:  # the last two they held
                text = (f"Leaving its time limit aside, has {who} kept concentration on {name}?" if self.natural
                        else f"Is {who}'s {name} still up, as far as concentration goes?")
                ask("concentration", text, self.holding[who] == name)
        ask("feature", "Can Bram use Action Surge right now?", self.surge > 0)
        ask("feature", "Can Bram use Second Wind right now?", self.wind > 0)
        ask("house", "Can Bram drink a healing potion as a bonus action?", False)
        ask("attune", "Can Bram attune to one more magic item without giving one up?", len(self.attuned) < 3)
        return out


def stamped(log: list[str], first: datetime = datetime(2026, 9, 3, 19, 0)) -> list[str]:
    """The log with made-up times, as the app would save it: one game night a week, a line every few seconds."""
    out, night, at, begun = [], first, first, False
    for line in log:
        if "Right, everyone, session" in line:
            if begun:
                night += timedelta(days=7)
                at = night
            begun = True
        out.append(f"[{at:%Y-%m-%d %H:%M}] {line}")
        at += timedelta(seconds=14)
    return out


def build(seed: int = 7, sessions: int = 10, fights: int = 7, chatter: int = 150, per_point: int = 4,
          natural: bool = False) -> tuple[list[str], list[dict]]:
    """The campaign log, and questions asked part way through the later sessions."""
    table, asked = Table(seed, natural), []
    table.say("DM", NATURAL_HOUSE_RULE if natural else HOUSE_RULE)
    for session in range(1, sessions + 1):
        table.say("DM", f"Right, everyone, session {session}. Where were we?")
        for fight in range(1, fights + 1):
            table.chatter(table.r.randint(chatter // 2, chatter))
            if fight == 2 and session <= 5:
                table.find_item()
            table.fight()
            if session >= 5 and fight == fights - 1:
                table.chatter(12)
                pool = table.questions()
                table.r.shuffle(pool)
                picked: list[dict] = []
                for want in ["no", "yes"] * len(pool):  # as many of each answer as there are to be had
                    found = next((q for q in pool if q["truth"] == want and q not in picked
                                  and sum(p["kind"] == q["kind"] for p in picked) < 2), None)
                    if found and len(picked) < per_point:
                        picked.append(found)
                asked += picked
            if fight % 3 == 0:
                table.rest(long=False)
        if session % 2 == 0:
            table.rest(long=True)
        table.say("DM", "Let us stop there for tonight.")
    return table.log, asked
