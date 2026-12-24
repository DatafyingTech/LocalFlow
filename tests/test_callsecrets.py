"""Passwords, codes and card numbers in the text of a call. All of them are made up."""
import pytest

from localflow import callsecrets
from localflow.callsecrets import REMOVED


def hide(text):
    """`text`: lines like "M:..." and "C:...", divided by "|"."""
    lines, secrets = callsecrets.hide([(line[0], line[2:]) for line in text.split("|")])
    return [text for _, text in lines], secrets


@pytest.mark.parametrize("said, left", [
    ("The password is Winter2026 exclamation mark.", "The password is X."),
    ("My password is sunflower and then I can't log in.", "My password is X and then I can't log in."),
    ("I reset your password to Welcome-77, so try that.", "I reset your password to X, so try that."),
    ("Your new password is now Sunflower, all lowercase.", "Your new password is X."),
    ("I set the password to something temporary, it's Blue Horse 9.", "I set the password to something temporary, it's X."),
    ("The password for the shared mailbox is Harbor Light.", "The password for the shared mailbox is X."),
    ("My password is my dog's name, Biscuit.", "My password is my dog's name, X."),
    ("The PIN is 4 8 2 9.", "The PIN is X."),
    ("The code is four eight two nine one three.", "The code is X."),
    ("I got the code, it's 771 204.", "I got the code, it's X."),
    ("482913 is your code.", "X is your code."),
    ("The BitLocker recovery key is 123456-234567-345678-456789.", "The BitLocker recovery key is X."),
    ("Card number 4111 1111 1111 1111, expires 0927.", "Card number X, expires X"),
    ("It is 4111-1111-1111-1111.", "It is X."),
    ("My social is 078-05-1120.", "My social is X."),
])
def test_a_secret_is_taken_out(said, left):
    (text,), secrets = hide("C:" + said)
    assert text.rstrip(".") == left.replace("X", REMOVED).rstrip(".")


@pytest.mark.parametrize("said", [
    "The password is not working.", "My password expired yesterday.", "I reset the password.", "The code is wrong.",
    "I need to reset my password to get into Outlook.", "Your password will expire in 14 days.",
    "The Wi-Fi password is on the back of the router.", "We need the code from the authenticator app.",
    "The error code is 0x80070005.", "It says error code 43.", "Ticket INC0012345, asset tag LT-4471.",
    "Serial number 5CG1234XYZ.", "The printer IP is 192.168.10.45 and the port is 9100.", "My number is 555 0142.",
    "The credit card machine beeps. There is a number on it. One eight hundred five five five zero one four two.",
    "It keeps telling me the password is going to expire but it won't let me change it. And number three is not urgent.",
    "When I enter my password I get error 1603 on PC LT-4471.", "The zip code is 30303.",
])
def test_what_belongs_into_the_notes_stays(said):
    assert hide("C:" + said)[0] == [said]


def test_an_answer_to_a_question_is_taken_out_everywhere():
    lines, secrets = hide("M:Can you read me the six digit code?|C:Sure, one second.|C:It's 482 913.|M:482913, got it. Now open Outlook."
                          "|M:And your ticket is INC0048291.")
    assert lines[1:] == ["Sure, one second.", f"It's {REMOVED}.", f"{REMOVED}, got it. Now open Outlook.", "And your ticket is INC0048291."]
    assert callsecrets.clean("Caller read out the code four eight two 9 1 3.", secrets) == "Caller read out the code."


def test_a_password_that_is_an_ordinary_word():
    lines, secrets = hide("M:What's your password?|C:Sunflower.|M:Okay, sunflower is not accepted. Let me restart the laptop.|C:Fine.")
    assert lines[1:] == [REMOVED, f"Okay, {REMOVED} is not accepted. Let me restart the laptop.", "Fine."]


def test_a_password_that_is_spelled_and_read_back():
    lines, secrets = hide("M:Now I'm resetting your password.|M:I'll give you a new temporary one, ready? It's capital T, lower case p, six, dollar sign, four two, Lamp."
                          "|C:T p six dollar four two Lamp. Okay.|M:Your temporary password is Meadow, capital M, five five River, exclamation mark."
                          "|C:Meadow five five river exclamation mark. Got it.")
    assert lines[1:] == [f"I'll give you a new temporary one, ready? It's {REMOVED}.", f"{REMOVED}. Okay.", f"Your temporary password is {REMOVED}.",
                         f"{REMOVED}. Got it."]
    assert "ive ive" not in callsecrets.clean("Gave the caller the password meadow 55 river.", secrets).lower()
    assert "55" not in callsecrets.clean("Gave the caller the password meadow 55 river.", secrets)


def test_a_pass_that_is_spelled_out():
    lines, secrets = hide("M:I'm creating a temporary access pass for you, it works once. It's h t four, dash, nine nine c, dash, r six."
                          "|C:H T 4 99 C R 6.|M:Right. Now the computer name?|C:A P dash L T dash zero four four.")
    assert lines == [f"I'm creating a temporary access pass for you, it works once. It's {REMOVED}.", f"{REMOVED}.", "Right. Now the computer name?",
                     "A P dash L T dash zero four four."]


def test_the_sentences_around_a_secret_stay_whole():
    lines, _ = hide("M:I'm also going to reset the password so we start fresh. It's going to be capital W, i, n, t, e, r, dash, 5 9 2 6, exclamation mark."
                    "|C:Winter dash 5926 exclamation mark. Okay.|M:I'm going to send you a code, tell me when you see it.|C:It says three one eight, zero five two."
                    "|M:Tell me when you are in. It's going to take a minute.")
    assert lines == [f"I'm also going to reset the password so we start fresh. It's going to be {REMOVED}.", f"{REMOVED}. Okay.",
                     "I'm going to send you a code, tell me when you see it.", f"It says {REMOVED}.",
                     "Tell me when you are in. It's going to take a minute."]


def test_a_long_key_is_taken_out_and_the_numbers_around_it_stay():
    lines, _ = hide("M:Can you read me the asset tag?|C:It says R T dash one one four two zero.|M:I'll read you the recovery key, it's long, forty eight digits. Ready?"
                    "|C:Ready.|M:Two four six eight one zero, five five zero one three two, one one nine nine four four.|C:So how long does it take?"
                    "|C:My request number is R I T M zero zero one two three four.")
    assert [i for i, text in enumerate(lines) if REMOVED in text] == [4] and lines[4] == f"{REMOVED}."


def test_other_answers_are_not_taken_for_passwords():
    assert hide("M:Did you get the code?|C:Outlook works now.")[0][1] == "Outlook works now."


def test_a_card_number_read_out_in_pieces():
    lines, _ = hide("C:I'd like to pay with my Visa.|M:Go ahead.|C:4111 1111|C:1111 1111|C:And it expires oh nine twenty seven."
                    "|M:The order number is 12345678.")
    assert lines[2:] == [REMOVED, REMOVED, f"And it expires {REMOVED}.", "The order number is 12345678."]


@pytest.mark.parametrize("wrote, left", [
    ("Reset the password to Maple-31 and signed in.", "Reset the password and signed in."),
    ("The new password is Maple-31.", ""),
    ("The new password is Maple-31. Closed the ticket.", "Closed the ticket."),
    ("Signed in with maple31.", "Signed in with maple31."),  # not known: nothing was said about it in this call
    ("Set the PIN to 4829.", "Set the PIN."),
    ("Restarted the print spooler.", "Restarted the print spooler."),
])
def test_the_model_cannot_bring_a_secret_back(wrote, left):
    assert callsecrets.clean(wrote, callsecrets.Secrets()) == left
    assert REMOVED not in callsecrets.clean(wrote, hide("C:My password is Maple-31.")[1])
    assert "31" not in callsecrets.clean(wrote, hide("C:My password is Maple-31.")[1])
