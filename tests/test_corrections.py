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
    "It was actually 5 dollars.",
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
    "You have two choices, no three choices.",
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


@pytest.mark.parametrize("said, typed", [
    ("We open at 8. Sorry, we open at 7 on weekdays.", "We open at 7 on weekdays."),
    ("The class starts at 6. Sorry, starts at 7, in the gym.", "The class starts at 7, in the gym."),
    ("The game is on March 4th. Sorry, March 5th, because of the rain.", "The game is on March 5th, because of the rain."),
    ("Your refund is due June third sorry, June thirteenth.", "Your refund is due June 13th."),
    ("The dentist is Monday at 2. Sorry, two thirty, and bring your card.", "The dentist is Monday at 2:30, and bring your card."),
    ("The dentist is at 2 p.m. Sorry 230. Bring your card.", "The dentist is at 2:30 p.m. Bring your card."),
    ("The dentist is at 2 p.m. Sorry, two thirty. Bring your card.", "The dentist is at 2:30 p.m. Bring your card."),
    ("We shipped 300 boxes. Sorry, no, 280 boxes, and the rest goes out Monday.", "We shipped 280 boxes, and the rest goes out Monday."),
    ("We shipped 4,300 pounds sorry, no. 4,100 pounds, and the rest goes out Monday.", "We shipped 4,100 pounds, and the rest goes out Monday."),
    ("It broke in version 3.7, wait 3.8. Can you check?", "It broke in version 3.8. Can you check?"),
    ("Raise the limit from 5 to 10, no 15, and restart the server.", "Raise the limit from 5 to 15, and restart the server."),
    ("Raise the timeout from 30 to 60, no 90 and restart it.", "Raise the timeout from 30 to 90 and restart it."),
    ("I'll drop it off tonight. I mean, tomorrow morning, before work.", "I'll drop it off tomorrow morning, before work."),
    ("I'll call you today. I mean tomorrow, after lunch.", "I'll call you tomorrow after lunch."),
    ("He gets here Thursday the 9th no wait, Friday the 10th to fix the sink.", "He gets here Friday the 10th to fix the sink."),
    ("He gets here Thursday the 9th. No, wait, Friday the 10th to fix the sink.", "He gets here Friday the 10th to fix the sink."),
    ("It's in the red box sorry, the blue one next to the door.", "It's in the blue one next to the door."),
    ("It's in the red box. Sorry, the blue one next to the door.", "It's in the blue one next to the door."),
    ("I put the keys on the kitchen counter. Sorry, in the top drawer, next to the stamps.", "I put the keys in the top drawer, next to the stamps."),
    ("I left the package at the front office. Sorry, with my manager downstairs.", "I left the package with my manager downstairs."),
    ("We're meeting in the small conference room this week. No, sorry, the training room on the second floor.", "We're meeting in the training room on the second floor this week."),
    ("I returned the drill to my neighbor. Actually, it was the ladder, not the drill. He said thanks.", "I returned the ladder to my neighbor. He said thanks."),
    ("Invite Tom and Lisa, sorry, Tom and Karen, to the call.", "Invite Tom and Karen, to the call."),
    ("Email Anna and Ben, no wait, Anna and Paul, about the trip.", "Email Anna and Paul, about the trip."),
    ("The total is twelve thousand sorry, thirteen thousand and that includes tax.", "The total is 13,000 and that includes tax."),
    ("Move the review to Wednesday. No, Thursday.", "Move the review to Thursday."),
    ("The rent is $900. Sorry, $950, starting in May.", "The rent is $950 starting in May."),
    ("My extension is 204. Wait, no, 214.", "My extension is 214."),
    ("It takes about 20 minutes. Sorry, 30 minutes.", "It takes about 30 minutes."),
    ("The meeting is on Tuesday. Wait, no, it's on Wednesday.", "The meeting is on Wednesday."),
    ("Give it to the nurse. Sorry, to the doctor.", "Give it to the doctor."),
    ("It was my brother. No, my sister.", "It was my sister."),
    ("Open the door. Sorry, open the window.", "Open the window."),
    ("The code is 4 4 0 2. Sorry, 4 4 2 0.", "The code is 4 4 2 0."),
    ("It was 4,200 pounds sorry, no. £3,900, and we want more.", "It was £3,900, and we want more."),
    ("The dentist is at 10 a.m., sorry, 11. Bring your card.", "The dentist is at 11 a.m. Bring your card."),
])
def test_a_correction_after_a_full_stop_or_without_a_pause(said, typed):
    """People stop before they correct themselves: the speech model writes a full stop there, or nothing at all."""
    assert clean(said).text == typed


@pytest.mark.parametrize("said", [
    "We open at 8. Sorry, 10 people are already waiting.",
    "It ended at 9. Sorry, I forgot to call.",
    "I have 3 dogs. Sorry, 2 of them bark a lot.",
    "We need this by Friday. Sorry, Monday is a holiday, so there is no time.",
    "I was late to the meeting. Sorry, for the trouble.",
    "I waited until 10, wait 5 more minutes and then leave.",
    "It is on page 3, no 2 pages are the same.",
    "The score was 3 to 2. Sorry, Tom, you lost.",
    "She lives in room 12. Wait, 12 is the kitchen.",
    "I'll do it tonight. I mean, tomorrow is a holiday.",
    "The party is on Saturday. Sorry, Sunday doesn't work for me.",
    "I asked for 5, no 6 was fine too.",
    "We went to the store. Sorry, in the car I forgot to call you.",
    "I called Tom and Lisa. Sorry, Tom and Karen are out.",
    "The shop opens in May. Sorry, June is when the cafe opens.",
    "I sat in the front row. Sorry, the back row was full.",
    "I bought the red car. Wait, the red car was yours.",
    "It costs 20 dollars. Sorry, 5 dollars is all I have.",
    "I found the key. Actually, it was the neighbor, not the police, who called.",
    "He is at the office. Sorry, at the moment he is busy.",
    "The train leaves at 10. Wait, 10 minutes is not enough.",
    "We have two cars. Sorry, two is all we have.",
    "I was sorry June left.",
    "My phone died at 4. Sorry, 4 missed calls from you.",
    "There were 40 guests. No, 40 was the limit.",
    "She was born in 1990. Sorry, 30 candles are not enough.",
    "I'm at the bank. Wait, with my card I can pay online.",
    "Turn left at the light. No, the light on Main Street is out.",
    "He won in 2019. Sorry, 2020 was canceled.",
    "I got it on Monday. I mean, Monday was fine.",
    "He took my coat. Sorry, my mistake.",
    "It is 5 miles. Sorry, 5 miles is far.",
    "The journal is volume 2, no. 1, pages 67 to 80.",
    "We meet in room 5. Sorry, 5 of us can't come.",
])
def test_a_new_sentence_after_sorry_is_no_correction(said):
    assert clean(said).text == said
