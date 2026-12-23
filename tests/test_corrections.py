"""Self-corrections by rules: cut what is replaced, and nothing else."""
from __future__ import annotations

import copy

import pytest

from localflow import cleanup
from localflow.config import DEFAULTS


def clean(text, **kw):
    return cleanup.clean(text, copy.deepcopy(DEFAULTS["cleanup"]), **kw)


@pytest.mark.parametrize("said, typed", [
    ("The flight is on the 5th, no, the 6th.", "The flight is on the 6th."),
    ("I'd like two, sorry, three tickets for the show.", "I'd like three tickets for the show."),
    ("My number is 555-0123, no, 555-0132.", "My number is 555-0132."),
    ("Can we do 4:30, I mean 5:30?", "Can we do 5:30?"),
    ("It costs $40, no wait, $45.", "It costs $45."),
    ("Tell Mike, I mean Steve, that the parts are here.", "Tell Steve that the parts are here."),
    ("We should paint it white, no, gray.", "We should paint it gray."),
    ("Turn left, I mean right, at the light.", "Turn right at the light."),
    ("Meet me at the library, scratch that, at the cafe.", "Meet me at the cafe."),
    ("Invite John Smith, no, John Baker, to the call.", "Invite John Baker to the call."),
    ("Let's fly to New York, no wait, Boston.", "Let's fly to Boston."),
    ("Ship it Monday, actually Tuesday, and send me the number.", "Ship it Tuesday, and send me the number."),
    ("I'll be there in ten, no, fifteen minutes.", "I'll be there in fifteen minutes."),
    ("Open the first file. Scratch that. Open the second file.", "Open the second file."),
    ("Send the invoice to Mark on Friday, no wait, to Sarah.", "Send the invoice to Sarah on Friday."),
    ("Let's meet Tuesday at 3, no, Wednesday.", "Let's meet Wednesday at 3."),
    ("We need 5 boxes of paper, no, 6.", "We need 6 boxes of paper."),
    ("The report is due Friday. Correction. Monday.", "The report is due Monday."),
    ("Cut 5 inches off the left side. Sorry, 6 inches.", "Cut 6 inches off the left side."),
    ("Book it for Monday at 9, no, Tuesday at 10.", "Book it for Tuesday at 10."),
    ("Get a ticket for me, I mean for us, please.", "Get a ticket for us, please."),
    ("We sold 40, no, more like 45 units.", "We sold more like 45 units."),
    ("The answer is yes, I mean no.", "The answer is no."),
    ("Buy apples, no wait, oranges.", "Buy oranges."),
    ("He was born in 1984, sorry, 1985, in Texas.", "He was born in 1985 in Texas."),
    ("I think the answer is five. No, six.", "I think the answer is six."),
    ("Please call Anna. No wait, call Peter.", "Please call Peter."),
    ("This whole idea is bad. Scratch that.", ""),
    ("Lock the door. The key is under the mat. Scratch that.", "Lock the door."),
    ("You have two choices, no three choices.", "You have three choices."),
    ("Send a report to Mark. No, no, wait. I meant to say CC. I mean, I meant to say send it to Sarah and CC me.",
     "Send it to Sarah and CC me."),
    ("Let's go ahead and send no, I mean to say let's get the car washed.", "Let's get the car washed."),
    ("call bob no no call alice", "Call alice"),
    ("one two three scratch that", ""),
])
def test_a_clear_correction_replaces_only_what_it_corrects(said, typed):
    assert clean(said).text == typed


@pytest.mark.parametrize("said", [
    "I have to say no, thank you.",
    "No, no, that's fine.",
    "No, wait for me.",
    "Wait 10 minutes and try again.",
    "Is he there? No, he left at 5.",
    "I said no, and I meant it.",
    "There are two problems. No, really.",
    "Actually, Tuesday works.",
    "It was actually five dollars.",
    "I meant to call you yesterday.",
    "I'm sorry, Tuesday doesn't work.",
    "We went on Monday. Sorry, I forgot to tell you.",
    "Do you want coffee, no sugar?",
    "Oops, I did it again.",
    "I made a correction in chapter 3.",
    "She said wait, I'm coming.",
    "There's no way he finished by Monday, no chance.",
    "I don't like it, I mean I don't hate it.",
    "I walked to the park, I mean the weather was great.",
    "We stood in line with no wait at all.",
    "Can you scratch that itch for me?",
    "I'd rather go on Sunday.",
    "Yes, no, maybe.",
    "I can come at 5. No wait, I have to pick up the kids.",
    "Oh no, not again.",
    "Sorry, Mark, I can't make it.",
    "I told Mark no, Sarah should do it.",
    "It's Monday, no doubt about it.",
    "On Monday, no one was there.",
    "At 5, no later.",
    "Between 5 and 6, no more than 7 people came.",
    "I live in Ohio, actually in Dayton.",
    "He is tall, I mean seriously tall.",
    "We won 3 to 2, I mean what a game.",
    "On Friday, sorry to say, 3 people were sick.",
    "Send Mark, no matter what, the final version.",
])
def test_in_doubt_every_word_stays(said):
    assert clean(said).text == said


def test_corrections_can_be_switched_off_and_extended():
    cfg = copy.deepcopy(DEFAULTS["cleanup"])
    cfg["backtrack"] = False
    assert cleanup.clean("Call Bob, no wait, call Alice.", cfg).text == "Call Bob, no wait, call Alice."
    cfg.update(backtrack=True, backtrack_strong=["zap that"])
    assert cleanup.clean("Call Bob. Zap that. Call Alice.", cfg).text == "Call Alice."


def test_corrections_are_counted():
    r = clean("Call Bob, no wait, call Alice. Come on Monday, no, Tuesday.")
    assert (r.text, r.backtracks) == ("Call Alice. Come on Tuesday.", 2)
