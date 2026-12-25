"""Numbers that the speech model wrote in words: digits where a reader expects them, words where they are words."""
from __future__ import annotations

import copy

import pytest

from localflow import cleanup
from localflow.config import DEFAULTS
from localflow.numerals import in_digits


def clean(said):
    return cleanup.clean(said, copy.deepcopy(DEFAULTS["cleanup"])).text


@pytest.mark.parametrize("said, wanted", [
    # phone numbers and codes
    ("My number is five five five, eight one two, four four zero nine.", "My number is 555-812-4409."),
    ("Call one eight hundred five five five one two one two.", "Call 1-800-555-1212."),
    ("Text me at five five five zero one two three.", "Text me at 555-0123."),
    ("The pin is one two three four.", "The pin is 1234."),
    ("My order number is eight eight three two zero one.", "My order number is 883201."),
    ("Dial extension two two seven.", "Dial extension 227."),
    ("We board at gate B twelve.", "We board at gate B12."),
    ("Then call nine one one.", "Then call 911."),
    # money
    ("It costs two hundred forty five dollars.", "It costs $245."),
    ("It was nineteen dollars and ninety nine cents.", "It was $19.99."),
    ("They want twelve hundred dollars.", "They want $1,200."),
    ("We raised a hundred and fifty thousand dollars.", "We raised $150,000."),
    ("The budget is three point five million dollars.", "The budget is $3.5 million."),
    ("It costs twenty to thirty dollars.", "It costs $20 to $30."),
    # percentages, times, dates, years
    ("We grew by twelve point five percent.", "We grew by 12.5 percent."),
    ("Let's meet at four thirty p.m. in the lobby.", "Let's meet at 4:30 p.m. in the lobby."),
    ("We are open from eight thirty to ten fifteen.", "We are open from 8:30 to 10:15."),
    ("The bus leaves at 7.45.", "The bus leaves at 7:45."),
    ("The meeting is on March twenty first at ten a.m.", "The meeting is on March 21st at 10 a.m."),
    ("She was born on August third, nineteen eighty seven.", "She was born on August 3rd, 1987."),
    ("The deadline is the fifteenth of October.", "The deadline is the 15th of October."),
    ("In twenty twenty four we moved.", "In 2024 we moved."),
    # houses, and any number of several words
    ("I live at fourteen twenty two Elm Street.", "I live at 1422 Elm Street."),
    ("Ship it to two hundred and eighteen Maple Avenue.", "Ship it to 218 Maple Avenue."),
    ("There were three hundred and forty people.", "There were 340 people."),
    ("The rent goes up to one thousand three hundred and fifty dollars.", "The rent goes up to $1,350."),
    ("Between nineteen ninety five and two thousand and four we lived in Ohio.", "Between 1995 and 2004 we lived in Ohio."),
    ("We need two hundred and fifty feet of cable and twelve boxes.", "We need 250 feet of cable and 12 boxes."),
    ("Bake it at three hundred seventy five degrees for forty minutes.", "Bake it at 375 degrees for 40 minutes."),
])
def test_clear_numbers_become_digits(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said", [
    "One of us has to stay, and two of them can drive.",
    "I'm a hundred percent sure.",
    "A million things went wrong.",
    "I have told you a hundred times.",
    "I feel like a million dollars.",
    "One, two, three, four, five, once I caught a fish alive.",
    "We scored five, seven, nine, eight.",
    "One or two hundred people came.",
    "It costs two or three hundred dollars.",
    "Between two and three million dollars were lost.",
    "At one point five people were talking.",
    "At ten fifty people were waiting.",
    "At seven people started to leave.",
    "She turned eighteen and moved out.",
    "My twenty-five-year-old car still runs.",
    "He has twenty twenty vision.",
    "It was a fifty fifty chance.",
    "He finished third, and I was happy for him.",
    "You may first want to read the manual.",
    "Two thirds of the voters said no.",
    "In room A one of us can sleep.",
    "The stock closed at 9.30.",
    "Inflation is at 3.25 percent.",
    "Those are my two cents.",
    "The meeting is at 9:15 and rarely takes longer than ten minutes.",
    "A few hundred dollars would help.",
    "Call 555-0123 or 555 555 0144.",
])
def test_words_stay_words(said):
    assert in_digits(said) == said
    assert clean(said) == said


@pytest.mark.parametrize("said", [
    "The March one was paid.", "In May one of the trucks broke down.", "By June three people had quit.", "In March two of us moved.",
    "I liked the May one better than the June one.", "In July six new nurses started.", "Last March one was missing.",
    "From October ten drivers work nights.", "In May three or four people quit.", "In December two shops closed and in January three opened."])
def test_a_number_after_a_month_that_counts_something_is_not_a_date(said):
    assert in_digits(said) == said


@pytest.mark.parametrize("said, typed", [
    ("We meet on March three.", "We meet on March 3."), ("The deadline is May twenty one.", "The deadline is May 21."),
    ("It runs from June three through June nine.", "It runs from June 3 through June 9."), ("Move it to April one.", "Move it to April 1."),
    ("The party is March fifth, two thousand twenty six.", "The party is March 5th, 2026.")])
def test_dates_after_a_month(said, typed):
    assert in_digits(said) == typed


def test_a_number_that_belongs_to_an_ordinal_stays_with_it():
    assert in_digits("He turned twenty one on the twenty first.") == "He turned 21 on the twenty first."


@pytest.mark.parametrize("said, wanted", [
    ("The rate ends january twenty ninth. I checked.", "The rate ends January 29th. I checked."),
    ("We meet February 19th and twentieth.", "We meet February 19th and 20th."),
    ("We got £3,900 of food, and a gift card is $50.", "We got 3,900 pounds of food, and a gift card is $50."),
    ("The hotel is £120 and the flight is $300.", "The hotel is £120 and the flight is $300."),
    ("It costs £20.", "It costs £20."),
    ("We may second that.", "We may second that."),
    ("He lives on May third street.", "He lives on May third street."),
])
def test_dates_in_small_letters_and_pounds_by_weight(said, wanted):
    assert clean(said) == wanted
