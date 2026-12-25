"""Second look at corrections and times: what a sentence that only looks like a correction may not lose, and times without a colon."""
from __future__ import annotations

import copy

import pytest

from localflow import cleanup
from localflow.config import DEFAULTS


def clean(said):
    return cleanup.clean(said, copy.deepcopy(DEFAULTS["cleanup"])).text


@pytest.mark.parametrize("said, typed", [
    ("Hand me the blue plates. No, the yellow ones.", "Hand me the yellow plates."),
    ("Hand me the blue plates, no, the yellow ones.", "Hand me the yellow plates."),
    ("The gym opens at 6. No, the gym opens at 7.", "The gym opens at 7."),
    ("Pay with my old card. Sorry, with my new business card.", "Pay with my new business card."),
    ("We moved here last year. No, three years ago.", "We moved here three years ago."),
    ("I saw him yesterday. Sorry, two days ago.", "I saw him two days ago."),
    ("The party is in June. July, sorry.", "The party is in July."),
    ("The move is in April. May, sorry.", "The move is in May."),
    ("Get butter. Sorry, cheese.", "Get cheese."),
    ("The lamp is behind the couch. Sorry, next to the bed.", "The lamp is next to the bed."),
    ("I need a plumber. No, an electrician, I mean.", "I need an electrician."),
    ("The bus leaves at 9 15.", "The bus leaves at 9:15."),
    ("Let's meet at 4 45 on Friday.", "Let's meet at 4:45 on Friday."),
    ("The train goes at 1040.", "The train goes at 10:40."),
    ("Be there at 1040.", "Be there at 10:40."),
    ("We moved it from 9 15 to 10 45.", "We moved it from 9:15 to 10:45."),
    ("Take the 7 20 train.", "Take the 7:20 train."),
    ("It was 12 30 when he called.", "It was 12:30 when he called."),
    ("Wake me at eleven o' five.", "Wake me at 11:05."),
    ("We start at eleven oh five.", "We start at 11:05."),
    ("The call is at seven o five tomorrow.", "The call is at 7:05 tomorrow."),
    ("She woke up at 5 52.", "She woke up at 5:52."),
    ("The pedantic model rejects empty strings.", "The Pydantic model rejects empty strings."),
    ("I rebust my branch on main.", "I rebased my branch on main."),
    ("Run P-test in the backend.", "Run pytest in the backend."),
    ("Restart Nyx on the web server.", "Restart nginx on the web server."),
    ("Can we do 2 30 instead of 3 15?", "Can we do 2:30 instead of 3:15?"),
    ("The dinner is around 6 30, I think.", "The dinner is around 6:30, I think."),
    ("Everybody has to be out by 11 45.", "Everybody has to be out by 11:45."),
])
def test_corrections_times_and_words(said, typed):
    assert clean(said) == typed


@pytest.mark.parametrize("said", [
    "Hand me the blue plates? No, the yellow ones.",
    "We ship on Tuesday. Sorry, on Tuesday we are away.",
    "We ship on Tuesday. Sorry, on Wednesday we are away.",
    "The front door is locked. No, the back door is open.",
    "My car is small. No, his car is big.",
    "The first test is easy. Sorry, the last test is hard.",
    "The gym opens at 6. No, the pool opens at 7.",
    "I'm late. Sorry, traffic.",
    "I ran late. Sorry, traffic.",
    "I live at 1040 Main Street.",
    "At 9 15 people were waiting.",
    "We counted 9 15 inch screws.",
    "The stock closed at 1040.",
    "Fill in the 1040 form.",
    "I have it from 9 20 year old men.",
    "The score was 9 15 at half time.",
    "Open to page 9 15 lines down.",
    "Wrong number. Sorry. Bye.",
    "The kitchen is done. No, the bathroom is not.",
    "Your brother is tall. No, my brother is short.",
    "The soup is hot. Sorry, the bread is cold.",
    "Tom likes coffee. I mean, Tom drinks a lot of it.",
    "We won the first game. No, we lost the second game.",
    "The north gate is closed. Sorry, the south gate is open.",
    "I love summer. No, I love winter more.",
    "He has two dogs. She has two cats, I mean.",
    "I can't come. Sorry, I can't call either.",
    "The blue car is mine. The red car is hers.",
    "Do it now. No, do it later, there's time.",
    "My mother cooks. No, my father bakes.",
    "The first bus is full. No, the second bus is empty.",
    "We start on Monday. Actually, on Monday it's a holiday.",
    "At noon we eat. No, at one we leave.",
    "The lights are on. Sorry, the doors are open.",
    "I sent the letter. No, you sent the letter.",
    "Bread is cheap. No, butter is expensive.",
    "She's in the office. Sorry, in the office we don't smoke.",
    "I'm fine. No, I'm good, thanks.",
    "You take the car. No, you take the bus and I take the car.",
    "This is my book. No, that is your book.",
    "I like tea. Sorry, no coffee for me.",
    "Read page 4. No, page 5 is blank.",
    "The old phone works. No, the new phone is broken.",
])
def test_nothing_is_lost_or_turned_into_a_time(said):
    assert clean(said) == said


@pytest.mark.parametrize("said, typed", [
    ("I woke up at 5.52.", "I woke up at 5:52."),
    ("Dinner is at 6.30 at the new place.", "Dinner is at 6:30 at the new place."),
    ("Take the 720 train.", "Take the 7:20 train."),
    ("The alarm is set for 6.40.", "The alarm is set for 6:40."),
    ("The kids have to be in bed by 8.15.", "The kids have to be in bed by 8:15."),
    ("Our reservation is for 745.", "Our reservation is for 7:45."),
    ("It was 12.30 when he called.", "It was 12:30 when he called."),
    ("It was twelve thirty when he called.", "It was 12:30 when he called."),
    ("Can she pick me up at 3.20?", "Can she pick me up at 3:20?"),
    ("We finish by 5.45 and then we eat.", "We finish by 5:45 and then we eat."),
    ("Practice ends at 7.15.", "Practice ends at 7:15."),
    ("We bought it at 3.50.", "We bought it at 3.50."),
    ("We bought gas at 3.15.", "We bought gas at 3.15."),
    ("He paid me at 9.50 per hour.", "He paid me at 9.50 per hour."),
    ("Her GPA is at 3.50.", "Her GPA is at 3.50."),
    ("They sold it at 4.20 a share.", "They sold it at 4.20 a share."),
    ("The rate stands at 5.25.", "The rate stands at 5.25."),
    ("We are at 4.15 percent.", "We are at 4.15 percent."),
    ("She ran it in 9.15.", "She ran it in 9.15."),
    ("The river is at 7.30 feet.", "The river is at 7.30 feet."),
    ("We upgraded to 3.10 last week.", "We upgraded to 3.10 last week."),
    ("I set the price at 8.15.", "I set the price at 8.15."),
    ("We are on version 4.30.", "We are on version 4.30."),
    ("I need 2.30 meters of rope.", "I need 2.30 meters of rope."),
    ("He took the 720 bus.", "He took the 720 bus."),
    ("The Boeing 747 landed.", "The Boeing 747 landed."),
    ("The total came to 6.30.", "The total came to 6.30."),
    ("I bid at 7.50.", "I bid at 7.50."),
    ("Our house is at 730 Elm Street.", "Our house is at 730 Elm Street."),
    ("He finished with 9.15 points.", "He finished with 9.15 points."),
    ("My sugar was at 7.10.", "My sugar was at 7.10."),
    ("We listed the bike at 7.50.", "We listed the bike at 7.50."),
])
def test_a_dot_between_hours_and_minutes(said, typed):
    assert clean(said) == typed


@pytest.mark.parametrize("said, typed", [
    ("We eat at noon on Sunday. Sorry, on Sunday nobody cooks here.", "We eat at noon on Sunday. Sorry, on Sunday nobody cooks here."),
    ("We painted the first room. No, the second room needs more work.", "We painted the first room. No, the second room needs more work."),
    ("The office opens at eight. Sorry, at eight nobody answers the phone.", "The office opens at eight. Sorry, at eight nobody answers the phone."),
    ("I called on Friday. No, on Friday I slept all day.", "I called on Friday. No, on Friday I slept all day."),
    ("She lives in the old house. Sorry, the old house belongs to her aunt.", "She lives in the old house. Sorry, the old house belongs to her aunt."),
    ("We play on Tuesday. Sorry, on Wednesday the hall stays closed.", "We play on Tuesday. Sorry, on Wednesday the hall stays closed."),
    ("The race starts at seven. No, at seven they hand out the numbers.", "The race starts at seven. No, at seven they hand out the numbers."),
    ("The shop closes at five. No, half past five.", "The shop closes at half past five."),
    ("We leave at quarter to nine. Sorry, quarter past nine.", "We leave at quarter past nine."),
    ("Fly with Southwest. Sorry, with Alaska, on the third.", "Fly with Alaska, on the third."),
    ("The room is under Baker. Sorry, under Barker.", "The room is under Barker."),
    ("It takes one hour. One and a half hours, sorry.", "It takes one and a half hours."),
    ("It takes two hours. Sorry, two and a half hours.", "It takes two and a half hours."),
    ("How about 415?", "How about 4:15?"),
    ("Is 630 okay?", "Is 6:30 okay?"),
    ("See you Sunday, 8 15.", "See you Sunday, 8:15."),
    ("Saturday, 9.30, at the pool.", "Saturday, 9:30, at the pool."),
    ("My sister is coming at 6 45.", "My sister is coming at 6:45."),
    ("It's already ten forty.", "It's already 10:40."),
    ("It's already 10.40.", "It's already 10:40."),
    ("The road is closed from 8 to 1130.", "The road is closed from 8 to 11:30."),
    ("We'll land around 615.", "We'll land around 6:15."),
    ("There were 415 people.", "There were 415 people."),
    ("Room 415 is free.", "Room 415 is free."),
    ("Is 630 enough?", "Is 630 enough?"),
    ("He weighs 215.", "He weighs 215."),
    ("The readies server is down.", "The Redis server is down."),
    ("The browser shows a course error for the API.", "The browser shows a CORS error for the API."),
    ("I found a course error in the syllabus.", "I found a course error in the syllabus."),
])
def test_two_sentences_never_run_into_one_and_more_times(said, typed):
    assert clean(said) == typed
