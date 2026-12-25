"""How people really dictate: plans and orders in sentences, times without a colon, letters without a name, long texts."""
from __future__ import annotations

import copy

import pytest

from localflow import cleanup
from localflow.config import DEFAULTS


def clean(said):
    return cleanup.clean(said, copy.deepcopy(DEFAULTS["cleanup"])).text


@pytest.mark.parametrize("said, wanted", [
    ("Agenda for the team lunch. Welcome the new interns. Go over the summer schedule. Decide on the picnic date and collect ideas for the raffle.",
     "Agenda for the team lunch:\n- Welcome the new interns\n- Go over the summer schedule\n- Decide on the picnic date\n- Collect ideas for the raffle"),
    ("Study plan for the driving test. Read the handbook, practice parking, take two mock tests, and book a lesson.",
     "Study plan for the driving test:\n- Read the handbook\n- Practice parking\n- Take two mock tests\n- Book a lesson"),
    ("Packing plan for the hike. Fill the bottles. They are in the shed. Then check the weather and print the map. Thanks.",
     "Packing plan for the hike:\n- Fill the bottles. They are in the shed\n- Check the weather\n- Print the map\n\nThanks."),
    ("Goals for this week finish the budget, call the two suppliers, and clean out the storage room.",
     "Goals for this week:\n- Finish the budget\n- Call the two suppliers\n- Clean out the storage room"),
    ("We're down to six boxes of gloves, four bottles of bleach, and two rolls of tape. Order more on Monday.",
     "We're down to:\n- Six boxes of gloves\n- Four bottles of bleach\n- Two rolls of tape\n\nOrder more on Monday."),
    ("The leaflet should explain how to register, where to park, what to bring, and who to call in an emergency.",
     "The leaflet should explain:\n- How to register\n- Where to park\n- What to bring\n- Who to call in an emergency"),
    ("Study plan for the nursing exam, review the drug charts, redo the practice test, and make flash cards.",
     "Study plan for the nursing exam:\n- Review the drug charts\n- Redo the practice test\n- Make flash cards"),
    ("Stock check, eight bags of beans, three tins of cocoa, two cases of oat milk.",
     "Stock check:\n- Eight bags of beans\n- Three tins of cocoa\n- Two cases of oat milk"),
    ("Can you make a checklist for the open house? Clean the windows, trim the hedge, bake something, and hide the laundry.",
     "Can you make a checklist for the open house?\n- Clean the windows\n- Trim the hedge\n- Bake something\n- Hide the laundry"),
    ("I want a long table by the window, six chairs that match, something green for the corner, and a lamp with a warm light.",
     "I want:\n- A long table by the window\n- Six chairs that match\n- Something green for the corner\n- A lamp with a warm light"),
    ("Suggest three games for the car: one that needs no paper, one that works with a toddler, and one that teaches geography.",
     "Suggest three games for the car:\n- One that needs no paper\n- One that works with a toddler\n- One that teaches geography"),
    ("Pancake recipe: two eggs, a cup of flour, a cup of milk, a pinch of salt, and fry them on medium heat.",
     "Pancake recipe:\n- Two eggs\n- A cup of flour\n- A cup of milk\n- A pinch of salt\n\nFry them on medium heat."),
])
def test_plans_and_announced_lists(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said", [
    "I need to get up, get dressed, and get going.",
    "We have two dogs, three cats, and a parrot.",
    "There are two brothers in Texas, three sisters in Ohio, and an uncle in Maine.",
    "Tell me what you saw, what you did, and why.",
    "I know who called, when they called, and why they called.",
    "I want peace, quiet, and a long nap.",
    "He gave three reasons: the price, the noise, and the distance.",
    "The plan is simple. We drive up on Friday. We come back on Sunday. Nobody works.",
    "I have a box of pens, a stack of paper, and a pair of scissors.",
    "The plan for Monday, the plan for Tuesday, and the plan for Wednesday are done.",
    "Recap from the game was on at nine. We missed it. Too bad. Next time.",
    "Schedule for Monday. We open at nine. Lunch is at noon. We close at five.",
    "Plan for the worst. Hope for the best. Sleep well.",
    "Before you go, turn off the lights, lock the door, and leave the key.",
    "Can you check the oil, fill the tank, and wash the car?",
    "What I need from the hardware store half inch screws, some paint, and rope.",
    "Start a new paragraph after the introduction.",
    "Don't cry, don't cry he whispered.",
])
def test_ordinary_sentences_stay(said):
    assert clean(said) == said


@pytest.mark.parametrize("said, wanted", [
    ("Let's meet at 7.30 on Friday.", "Let's meet at 7:30 on Friday."),
    ("The train leaves at 14.45 tomorrow.", "The train leaves at 14:45 tomorrow."),
    ("She lands around 6.15 on Tuesday.", "She lands around 6:15 on Tuesday."),
    ("Dinner is at 3.30 p.m. in the garden.", "Dinner is at 3:30 p.m. in the garden."),
    ("The meeting starts at 1030 on Monday.", "The meeting starts at 10:30 on Monday."),
    ("Pick me up at 630 tomorrow.", "Pick me up at 6:30 tomorrow."),
    ("Our flight lands at five twenty at Heathrow.", "Our flight lands at 5:20 at Heathrow."),
    ("The call is at 10:30 a.m.. Please be there.", "The call is at 10:30 a.m. Please be there."),
    ("We grew in Q3 and even more in Q four.", "We grew in Q3 and even more in Q4."),
    ("Roast it at four fifty for half an hour.", "Roast it at 450 for half an hour."),
])
def test_times(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said", [
    "The shirt costs 7.30 and the hat 6.15.",
    "Version 3.30 came out on Friday.",
    "The euro stood at 1.15 on Tuesday.",
    "Our score went from 7.30 to 7.45 in one month.",
    "The road at 1030 Elm Street is closed on Monday.",
    "The plane flew at 1030 miles an hour on Tuesday.",
    "The class of 2025 meets at 2025 Oak Street.",
    "Flight 630 leaves on Monday.",
    "We counted around 120 on Monday.",
])
def test_no_times(said):
    assert clean(said) == said


def test_a_letter_may_end_with_thanks_and_no_name():
    said = ("Hi Lena. The painter was here this morning and finished the hallway. He needs one more day for the kitchen. "
            "The bill will come next week. Thanks for letting him in.")
    assert clean(said) == ("Hi Lena,\n\nThe painter was here this morning and finished the hallway. He needs one more day for the kitchen. "
                           "The bill will come next week.\n\nThanks for letting him in.")
    for chat in ["Hey Lena, are you coming tonight? I'll bring the wine. Thanks for the invite.",
                 "Hi Sam, the parts came in today. I'll fit them tomorrow.",
                 "Thanks for everything. Seriously."]:
        assert clean(chat) == chat


LONG = ("The move went better than I expected. The truck was on time and the crew was careful with the piano. Nothing broke, and we were done by four. "
        "As for the old house, the cleaners come on Tuesday and the keys go back on Wednesday. The landlord wants to walk through with us first. "
        "He was friendly on the phone, so I am not worried. If anyone still has boxes in the garage, please pick them up before the weekend. "
        "I will be there on Saturday morning with coffee. After that the door is locked for good. We also need to talk about the garden tools. "
        "Some of them belong to the neighbors, and I promised to bring them back.")


def test_a_long_dictation_gets_paragraphs():
    got = clean(LONG)
    assert got.replace("\n\n", " ") == LONG
    blocks = got.split("\n\n")
    assert 3 <= len(blocks) <= 4 and any(b.startswith("As for the old house") for b in blocks)
    assert min(len(b.split()) for b in blocks) > 15


def test_a_short_one_stays_in_one_piece():
    short = " ".join(LONG.split()[:55]).rstrip(",") + "."
    assert "\n" not in clean("The truck was on time and the crew was careful. " + "Nothing broke, and we were done by four. If anyone has boxes, pick them up.")
    assert clean(short).count("\n\n") <= 1
