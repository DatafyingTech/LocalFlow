"""Headings and their items in the ways the speech models write them, and sentences that only begin like one."""
from __future__ import annotations

import copy

import pytest

from localflow import cleanup, headings
from localflow.config import DEFAULTS


def clean(said):
    return cleanup.clean(said, copy.deepcopy(DEFAULTS["cleanup"])).text


def up(text):
    return text[0].upper() + text[1:]


HEADINGS = [
    ("Jobs list for the farm", ["mend the gate", "feed the goats", "stack the hay"]),
    ("Recipe for apple cake", ["3 apples", "a cup of sugar", "2 eggs"]),
    ("Packing list for Oslo", ["wool socks", "rain jacket", "headlamp"]),
    ("Agenda for the board meeting", ["budget update", "new hires", "open questions"]),
    ("Steps for closing the kitchen", ["count the plates", "empty the trash", "lock the back door"]),
    ("Topics for the interview", ["her first job", "the move to Chile", "the new book"]),
    ("Things to bring", ["warm jacket", "good shoes", "a flashlight"]),
    ("Symptoms", ["sore throat", "mild fever", "headache"]),
    ("Requirements for the studio", ["two windows", "a sink", "fast internet"]),
    ("Repairs for the van", ["two new tires", "an oil change", "a left mirror"]),
    ("To do list for Monday", ["call the plumber", "pay the water bill", "mail the forms"]),
]


@pytest.mark.parametrize("heading, items", HEADINGS)
def test_a_heading_with_a_mark_or_without(heading, items):
    wanted = heading + ":\n- " + "\n- ".join(up(i) for i in items)
    listed = ", ".join(items[:-1]) + ", and " + items[-1] + "."
    sentences = " ".join(up(i) + "." for i in items)
    for said in [f"{heading}. {sentences}", f"{heading}. {up(listed)}", f"{heading}, {listed}", f"{heading}: {listed}",
                 f"{heading} {up(listed)}", f"{heading} {sentences}"]:
        assert clean(said) == wanted, said


@pytest.mark.parametrize("said", [
    "Pros of the apartment quiet street, low rent, and a big kitchen.",
    "Menu for the garden wedding smoked trout, cold soup, and berries.",
])
def test_no_list_when_the_first_item_cannot_be_told_from_the_heading(said):
    assert clean(said) == said


@pytest.mark.parametrize("said", [
    "Tasks for the intern include sorting the mail, scanning contracts, and ordering pens.",
    "Recipe books, old maps, and postcards covered the desk.",
    "Symptoms usually start with a sore throat, a mild fever, and a headache.",
    "Ingredients matter, technique matters, and patience matters most.",
    "Goals win games, defense wins titles, and luck wins both.",
    "Guests for the party arrived early, stayed late, and ate everything.",
    "Drinks for the party cost more than the food, the music, and the hall.",
    "Good questions. I will ask him. He knows the answer. Give me a day.",
    "To do this well. Call the bank. Pay the rent. Pick up the kids.",
    "I'd like a room with a view, a quiet floor, and a late checkout, if that is possible.",
    "I'd like a coffee, a bagel, and a banana, please.",
    "We need a map, a compass, a rope, and some water, because the trail is not marked.",
])
def test_ordinary_sentences_that_begin_like_a_heading(said):
    assert clean(said) == said


@pytest.mark.parametrize("said, wanted", [
    ("Tasks for the intern Sort the mail, scan the contracts", ("Tasks for the intern", "Sort the mail, scan the contracts")),
    ("Recipe for pancakes 2 cups of flour, 2 eggs", ("Recipe for pancakes", "2 cups of flour, 2 eggs")),
    ("Shopping list. Milk.", ("Shopping list", "Milk.")),
    ("Itinerary for the coast road harbor stop, a museum", headings.UNSURE),
    ("The weather is fine.", None),
])
def test_where_the_heading_ends(said, wanted):
    assert headings.split(said) == wanted


@pytest.mark.parametrize("said, wanted", [
    ("Wake me at 5.45, please.", "Wake me at 5:45, please."),
    ("See you at 8.30.", "See you at 8:30."),
    ("I'm free between 1.15 and 2.30.", "I'm free between 1:15 and 2:30."),
    ("Between 1.30 and 2.45", "Between 1:30 and 2:45"),
    ("The ferry leaves at 6 50.", "The ferry leaves at 6:50."),
])
def test_more_times(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said", [
    "The house is at 645 Pine Street.",
    "Between 1.30 and 2.45 million people live there.",
    "It costs between 1.30 and 2.45 per pound.",
    "The ratio is between 1.30 and 2.45.",
    "The new version is 7.30.",
    "Please start a new paragraph here, said the teacher.",
    "New paragraph styles are listed in the manual.",
    "New line cooks start on Monday.",
    "Bullet points help readers.",
])
def test_numbers_and_command_words_that_stay(said):
    assert clean(said) == said


def test_a_paragraph_does_not_end_after_the_sentence_that_sets_the_scene():
    said = ("The trip was a mixed bag. We left on Friday right after work and hit every traffic jam on the way. We got to the house at midnight and the "
            "key was not where they said. On Saturday the weather was perfect. We walked along the beach for hours and had fish by the harbor. The "
            "kids found a crab and named it Steve. On Sunday it rained the whole day. We played cards and watched two old movies. Nobody minded, "
            "to be honest. The house itself was fine, but the beds were too soft for my back. I slept on the couch.")
    got = clean(said)
    assert got.replace("\n\n", " ") == said and "\n\nOn Sunday it rained the whole day. We played cards" in got


@pytest.mark.parametrize("heading, items", [
    ("Points for the parents' evening", ["the new timetable", "lunch money", "the class trip"]),
    ("Evening routine for the baby", ["warm bath", "clean pajamas", "one short story", "lights out"]),
    ("What to pack", ["rain boots", "a towel", "dry clothes"]),
    ("Who is coming", ["Grandma", "the Lopez family", "two friends from work"]),
    ("Three reasons to move", ["cheaper rent", "shorter commute", "better schools"]),
    ("Weak spots in the essay", ["thin introduction", "no sources", "rushed ending"]),
    ("Damage to the car", ["cracked bumper", "broken headlight", "two dents in the door"]),
    ("Next to paint", ["the fence", "the front door", "both benches"]),
])
def test_a_heading_that_names_no_list(heading, items):
    wanted = heading + ":\n- " + "\n- ".join(up(i) for i in items)
    listed = ", ".join(items[:-1]) + ", and " + items[-1] + "."
    for said in [heading + ". " + " ".join(up(i) + "." for i in items), f"{heading}. {up(listed)}", f"{heading}, {listed}", f"{heading} {up(listed)}"]:
        assert clean(said) == wanted, said


@pytest.mark.parametrize("said", [
    "Points for the home team, a late goal, and then the whistle.",
    "Cold night. Clear sky. No wind. Empty road.",
    "Cold drinks, warm bread, good company, and music.",
    "Rain in the morning, sun at noon, hail at night, and fog in between.",
    "Winner of two awards, author of nine books, and a fine cook, he lives in Ohio.",
    "Three days, two nights, and one very long bus ride.",
    "Three reasons, she said, and then she named only two.",
    "Exercises for the knee helped, the pills did not, and the brace broke.",
    "What is missing from the box is a charger, a cable, and the manual.",
    "Where to look for help, who to call, and what to say are all in the guide.",
    "Long story. He lied. She left. We laughed.",
    "Good morning. Bad coffee. Long day. Send help.",
    "Thanks for the flowers, the card, the cake, and the wine.",
    "Remember to ask Paul for the keys, the code, and the parking pass.",
    "Contributors grant every user the right to study, change and share their work.",
])
def test_fragments_that_are_no_heading(said):
    assert clean(said) == said


def test_an_announced_step_starts_a_paragraph():
    parts = [
        "We walked through the flat this morning and a few things are open. The kitchen is fine. The stove is old but it works, and the fridge stays. "
        "One of the drawers is broken, and the landlord said he would replace it.",
        "The second thing is the bathroom. There is a dark spot above the shower that looks like mold to me. I took pictures and sent them to him. "
        "He wants to send somebody on Tuesday, and I would wait for that.",
        "On the money side, the rent is a bit higher than in the ad. He says the ad was from last year. I think we can talk him down a little if we "
        "take the flat for two years.",
        "Finally, the neighbors. We met the woman from the third floor and she was very kind. She told us that the house is quiet."]
    assert clean(" ".join(parts)) == "\n\n".join(parts)


@pytest.mark.parametrize("said", [
    "Colors for the nursery pale yellow, mint green, soft gray, white, and a light blue.",
    "Evening routine for the baby warm bath, clean pajamas, one short story, and lights out.",
    "What to pack rain boots, a towel, dry clothes, and a spare rope.",
    "Allergies in the group peanuts, shellfish, bee stings, and pollen.",
    "Sounds to record rain on the roof, a train, footsteps on gravel, and a bell.",
    "Rules for the pool, the gym, the sauna, and the roof are posted at the desk.",
    "Topics for the interview, the book, and the tour were sent last week.",
])
def test_no_list_when_the_heading_may_hold_the_first_item(said):
    """Without a pause nobody can tell where the heading ends: the sentence stays."""
    assert clean(said) == said


def test_the_first_one_starts_no_paragraph():
    text = ("We looked at three dogs in the shelter on Saturday and the kids loved all of them. The first one was very good with Tim, but he pulled on the leash "
            "the whole way. The second one was friendly and slept on my feet. The third one barked at the mailman and at a bus. We could not decide, and we drove "
            "home without a dog. The kids were sad, and we promised to come back on Wednesday after school. The shelter is open until six on that day, and the "
            "lady at the desk said that she would keep the first two for us until then.")
    assert "\n\nThe first one" not in clean(text) and "\n\nThe second one" not in clean(text)
