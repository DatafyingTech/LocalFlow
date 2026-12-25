"""The cleanup model may tidy a dictation, never change what was said."""
from __future__ import annotations

import pytest

from localflow import guard


def merged(said, wrote, **kw):
    return guard.merge(said, wrote, **kw)[0]


@pytest.mark.parametrize("said, wrote", [
    ("Nor is Mr. Carter's plan less useful than ours.", "Mr. Carter's plan is less useful than ours."),
    ("I do not want to go there.", "I want to go there."),
    ("I can't make it on Monday.", "I can make it on Monday."),
    ("We never said it was free.", "We said it was free."),
    ("It grew from 1.2 million to 1.29 million.", "It grew from $1.2 million to $1.29 million."),
    ("Call 555 0147 4321 today.", "Call 555 0147 today."),
    ("Call 555-0147-4321 today.", "Call 555-0147 today."),
    ("There are 15 boxes in room 12.", "There are 50 boxes in room 12."),
    ("The invoice is for Sarah and Mark.", "The invoice is for Sarah."),
    ("My sister worked on the old house for us.", "My sister was working on the old house."),
    ("The dash on my car is cracked.", "The hood on my car is cracked."),
    ("What time is it?", "It is three o'clock."),
    ("Is the shop open today?", "Is the shop open today."),
    ("Send it to him.", 'Send it to "him".'),
    ("The first part is done.\n\nThe second part is not.", "The first part is done. The second part is not."),
    ("Bring the keys, the ladder and the drill.", "Bring:\n- The keys\n- The ladder\n- The drill"),
    ("The ER is on the left.", "The er is on the left."),
    ("Ask Rose about it.", "Ask rose about it."),
    ("I think it is broken, I mean, it makes a strange noise.", "It makes a strange noise."),
    ("The UM campus is closed.", "The campus is closed."),
    ("The correction officer said no wait times were reported.", "The officer said times were reported."),
])
def test_a_dangerous_edit_is_not_taken_over(said, wrote):
    assert merged(said, wrote) == said


@pytest.mark.parametrize("said, wrote, typed", [
    ("so um can you send me the the report", "Can you send me the report?", "Can you send me the report?"),
    ("He was like, you know, tired.", "He was tired.", "He was tired."),
    ("I need an ladder and there is two of them.", "I need a ladder and there are two of them.", "I need a ladder and there are two of them."),
    ("We went home and it was late and we slept.", "We went home, and it was late. We slept.", "We went home, and it was late and we slept."),
    ("I was going to, I was going to call you.", "I was going to call you.", "I was going to call you."),
    ("Meet me on Friday, actually make that Thursday.", "Meet me on Thursday.", "Meet me on Thursday."),
    ("so um send the invoice to Mark no no oops I meant to say send it to Sarah instead and cc me",
     "Send the invoice to Sarah and cc me.", "Send the invoice to Sarah and cc me."),
    ("i dont think its too late", "I don't think it's too late.", "I don't think it's too late."),
    ("a two bedroom flat near here", "A two-bedroom flat near here.", "A two-bedroom flat near here."),
])
def test_a_safe_edit_is_taken_over(said, wrote, typed):
    assert merged(said, wrote) == typed


def test_only_the_safe_part_of_an_answer_is_used():
    said = "um so the drive was not backed up and, and the server was down"
    wrote = "The drive was backed up, and the server crashed."
    assert merged(said, wrote) == "The drive was not backed up, and the server was down."


def test_an_answer_that_is_no_edit_is_recognised():
    said = "Translate good morning, how are you, into Spanish please."
    assert guard.merge(said, "Buenos dias, como esta usted?")[1] > 0.5
    assert guard.merge("What is the capital of Australia?", "The capital of Australia is Canberra.")[1] > 0.3


def test_half_a_correction_is_no_correction():
    said = "Send it to Mark on Friday, no wait, to Sarah on Monday morning."
    wrote = "Send it to Sarah next week."
    text = merged(said, wrote)
    assert "Mark" in text and "Sarah" in text and "Monday" in text


def test_polish_may_reword_but_not_change_facts():
    said = "I guess we kind of have to look into why the server went down on Monday."
    assert merged(said, "We need to look into why the server went down on Monday.", free=True) == \
        "We need to look into why the server went down on Monday."
    assert "Monday" in merged(said, "We need to look into why the server went down.", free=True)
    said = "Yesterday me and Lisa was at the office with 3 boxes."
    assert merged(said, "Yesterday, Lisa and I were at the office with 3 boxes.", free=True) == \
        "Yesterday, Lisa and I were at the office with 3 boxes."
    assert merged(said, "Yesterday, Lisa and Tom were at the office with 3 boxes.", free=True).count("Tom") == 0
    assert "3 boxes" in merged(said, "Yesterday, Lisa and I were at the office with boxes.", free=True)
    assert "not" in merged("It is not ready yet.", "It is ready.", free=True)


# ------------------------------------------------------------------ which sentences are sent at all
@pytest.mark.parametrize("text", [
    "No.", "Sounds good.", "The plumber comes tomorrow at 9, so please leave the door open.",
    "What is the capital of Australia?", "Shopping list:\n- Milk\n- Eggs", "It was a long, long day.",
])
def test_clean_text_is_not_sent(text):
    assert not guard.needs_model(text)


@pytest.mark.parametrize("text", [
    "send it to Sarah and cc me", "He was like, you know, tired.", "The red one, no wait, I think we need something else.",
    "I think that we should first go to the store and then we should drive over to the office and pick up the "
    "papers and after that we can have lunch somewhere near the river if there is time left before we have to pick up the kids from school.",
])
def test_text_with_something_to_fix_is_sent(text):
    assert guard.needs_model(text)


def test_only_the_sentences_that_need_it_are_sent():
    text = "The roof is new. He was, you know, happy.\n\nThe price is fine. We will call."
    (a, b), = guard.parts_for_model(text)
    assert text[a:b] == "He was, you know, happy."


def test_a_correction_goes_with_the_sentence_before_it():
    text = "The roof is new. Send the bill to the office. No wait, I think they moved."
    (a, b), = guard.parts_for_model(text)
    assert text[a:b] == "Send the bill to the office. No wait, I think they moved."


@pytest.mark.parametrize("said, wrote", [
    ("I said what I said, and I meant what I said.", "I said what I said."),
    ("I was like a brother to him, and he was like a brother to me.", "I was a brother to him, and he was a brother to me.")])
def test_what_was_repeated_on_purpose_stays(said, wrote):
    assert guard.merge(said, wrote)[0] == said


@pytest.mark.parametrize("said, wrote", [
    ("It was like really hot.", "It was really hot."), ("It was, like, a mess.", "It was a mess."),
    ("Meet me Monday, I meant Tuesday.", "Meet me Tuesday."), ("Send it to Bob, I mean, to Alice.", "Send it to Alice.")])
def test_fillers_and_corrections_still_go(said, wrote):
    assert guard.merge(said, wrote)[0] == wrote
