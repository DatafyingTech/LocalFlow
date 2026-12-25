"""Letters, e-mails, lists and paragraphs by rules."""
from __future__ import annotations

import copy

import pytest

from localflow import cleanup, layout
from localflow.config import DEFAULTS


def clean(text, **kw):
    return cleanup.clean(text, copy.deepcopy(DEFAULTS["cleanup"]), **kw)


@pytest.mark.parametrize("said, typed", [
    ("Let's order pizza, salad, and drinks.", "Let's order:\n- Pizza\n- Salad\n- Drinks"),
    ("I need to pick up my dry cleaning, a birthday card, and dog food.", "I need to pick up:\n- My dry cleaning\n- A birthday card\n- Dog food"),
    ("We need A, B, C, and D.", "We need:\n- A\n- B\n- C\n- D"),
    ("My to-do list for today is call Bob, finish the slides, and book a room.", "My to-do list for today is:\n- Call Bob\n- Finish the slides\n- Book a room"),
    ("Shopping list. Milk. Eggs. Two loaves of bread. Cheese.", "Shopping list:\n- Milk\n- Eggs\n- Two loaves of bread\n- Cheese"),
    ("I need to call the plumber, pay the rent, wash the car, and water the plants.", "I need to:\n- Call the plumber\n- Pay the rent\n- Wash the car\n- Water the plants"),
    ("Bullet point apples bullet point pears bullet point plums.", "- Apples\n- Pears\n- Plums"),
    ("Here are the rules. Number one, be on time. Number two, be polite.", "Here are the rules:\n1. Be on time\n2. Be polite"),
    ("Step 1. Open the lid. Step 2. Pour in the water. Step 3. Close the lid. That's it.", "1. Open the lid\n2. Pour in the water\n3. Close the lid\n\nThat's it."),
    ("Remember to pack your passport, sunscreen, and a hat.", "Remember to pack:\n- Your passport\n- Sunscreen\n- A hat"),
    ("The options are chicken, fish, or tofu.", "The options are:\n- Chicken\n- Fish\n- Tofu"),
    ("Shopping list: macaroni and cheese, salt and pepper, and half and half.",
     "Shopping list:\n- Macaroni and cheese\n- Salt and pepper\n- Half and half"),
    ("First, open the app. Second, sign in. Finally, click on Start.", "1. Open the app\n2. Sign in\n3. Click on Start"),
    ("To make tea, step 1 is to boil the water, and step 2 is to pour it.", "To make tea:\n1. Boil the water\n2. Pour it"),
    ("I need to get milk, um, eggs, uh, and bread.", "I need to get:\n- Milk\n- Eggs\n- Bread"),
])
def test_lists(said, typed):
    r = clean(said)
    assert r.text == typed
    assert r.list_fired


@pytest.mark.parametrize("said", [
    "I need to get milk and eggs.",
    "I need to get this done, and then go home, and then sleep.",
    "We need you, me, and Tom on this.",
    "Tom, Dick and Harry are here.",
    "Milk, eggs, bread, and butter.",
    "He is tall, dark and handsome.",
    "We need to be fast, careful, quiet and kind.",
    "I got up, had breakfast, and went to work.",
    "The list of problems is long.",
    "Get up, get dressed, and get out.",
    "Can you get milk, eggs and bread?",
    "Buy low, sell high, and stay calm.",
    "Please get back to me by Monday, Tuesday, or Wednesday.",
    "We have to get there early, find a seat and save one for Mom.",
    "Step one is the hardest.",
    "The steps are steep.",
    "Order number 5 is late, wrong, and broken.",
    "I want peace, love and happiness.",
    "One, two, three, go.",
    "I have bullet points in my slides.",
    "First come, first served.",
    "First, thank you for the gift. Second, we loved it.",
    "Second, third and fourth place get medals.",
])
def test_plain_sentences_are_not_lists(said):
    r = clean(said)
    assert r.text == said
    assert not r.list_fired


@pytest.mark.parametrize("said, typed", [
    ("Dear John, I quit. Sincerely, Bob.", "Dear John,\n\nI quit.\n\nSincerely,\nBob"),
    ("Dear Ms. O'Brien, please find my resume attached. Respectfully, Tim Hall.", "Dear Ms. O'Brien,\n\nPlease find my resume attached.\n\nRespectfully,\nTim Hall"),
    ("Hi Dr. Lee, my son has a fever. Can we come in today? Thank you, Rosa Diaz.", "Hi Dr. Lee,\n\nMy son has a fever. Can we come in today?\n\nThank you,\nRosa Diaz"),
    ("Dear customer, your parcel is late. We are sorry. Best wishes, The Support Team.", "Dear customer,\n\nYour parcel is late. We are sorry.\n\nBest wishes,\nThe Support Team"),
    ("Dear Santa, I have been good this year. I would like a bike. Love, Timmy. P.S. The cookies are on the table.", "Dear Santa,\n\nI have been good this year. I would like a bike.\n\nLove,\nTimmy\n\nP.S. The cookies are on the table."),
    ("Dear all, the lunch is at noon. We need plates, cups, forks, and napkins. Thanks, Jo.", "Dear all,\n\nThe lunch is at noon. We need:\n- Plates\n- Cups\n- Forks\n- Napkins\n\nThanks,\nJo"),
    ("Subject line, team lunch. Hi all, we meet at noon at the usual place. Best, Ann.", "Subject: Team lunch\n\nHi all,\n\nWe meet at noon at the usual place.\n\nBest,\nAnn"),
])
def test_letters(said, typed):
    assert clean(said).text == typed


@pytest.mark.parametrize("said", [
    "Dear me, that is a lot of money.",
    "Hi there, how are you?",
    "Hey, thanks for the ride yesterday.",
    "Good morning, everyone.",
    "Hello, this is Robin from the front desk.",
    "Thanks, Mom.",
    "I love you. Best, Mom ever.",
    "He signed it with best regards, Tom.",
    "Regards to your wife.",
    "Hey Siri, set a timer for 10 minutes.",
    "Hi, I'm Tom.",
    "Thank you. Call me.",
    "Hello Peter, can you hear me? I think my microphone is broken.",
    "Dear old Peter is coming.",
    "We had a great time. Thanks, Joe.",
    "Best, worst, and average times are shown.",
])
def test_messages_are_not_letters(said):
    assert clean(said).text == said


MAIL = "Hi Tom, the report is attached. Let me know if you have any questions. Best regards, Karen."
LIST = "Shopping list: milk, eggs, and bread."


def test_no_line_break_is_added_where_it_does_harm():
    """A terminal runs every pasted line, and a game's chat box holds only one."""
    for text in (MAIL, LIST):
        assert "\n" in clean(text).text
        assert clean(text, line_breaks=False).text == text
        assert clean(text, app="Windows PowerShell").text == text
    assert clean("One new line two.", line_breaks=False).text == "One\nTwo."  # the speaker asked for this one


def test_the_window_decides_what_a_greeting_means():
    said = "Hi Anna, thanks for the quick reply. Tuesday works for me."
    assert clean(said).text == said
    assert clean(said, app="Compose - Gmail").text == "Hi Anna,\n\nThanks for the quick reply. Tuesday works for me."
    said = "I need to get milk, eggs, and bread."
    assert clean(said, app="WhatsApp").text == said


@pytest.mark.parametrize("title, where", [
    ("general - Slack", "chat"), ("Inbox - Outlook", "mail"), ("Windows PowerShell", "terminal"),
    ("com.google.android.gm", "mail"), ("com.whatsapp", "chat"), ("com.samsung.android.messaging", "chat"),
    ("notes.txt - Notepad", ""), ("", ""),
])
def test_destination(title, where):
    assert layout.destination(title) == where


SPEECH = ("The kitchen is almost finished. The cabinets are in and the counters arrive on Friday. Moving on to the garden, we "
          "planted six new trees last week. They need a lot of water in the first month.")


def test_a_new_subject_starts_a_paragraph_in_long_speech_only():
    assert clean(SPEECH).text == SPEECH.replace(" Moving", "\n\nMoving")
    short = "I like it. Moving on, we should go."
    assert clean(short).text == short


def test_a_spoken_paragraph_survives_next_to_other_marks():
    assert clean("The work is done period new paragraph the invoice follows.").text == "The work is done.\n\nThe invoice follows."
    assert clean("Thank you comma new paragraph I will call.").text == "Thank you,\n\nI will call."


def test_lists_can_be_switched_off_and_get_their_own_lead_in():
    cfg = copy.deepcopy(DEFAULTS["cleanup"])
    cfg["auto_lists"] = False
    assert cleanup.clean(LIST, cfg).text == LIST
    cfg.update(auto_lists=True, list_leadins=["my picks are"])
    assert cleanup.clean("My picks are red, blue, and tan.", cfg).text == "My picks are:\n- Red\n- Blue\n- Tan"


def test_text_that_has_a_list_is_left_alone():
    done = "I need to get:\n- milk\n- eggs\n- bread"
    assert cleanup.finish(done, DEFAULTS["cleanup"]) == (done, False)


@pytest.mark.parametrize("app, where", [
    ("phone", "chat"), ("com.google.android.apps.messaging", "chat"), ("com.facebook.orca", "chat"), ("com.android.chrome", "chat"),
    ("com.openai.chatgpt", "chat"), ("com.google.android.gm", "mail"), ("com.microsoft.office.outlook", "mail"),
    ("com.samsung.android.app.notes", ""), ("com.google.android.keep", ""), ("com.google.android.apps.docs.editors.docs", ""),
    ("com.google.android.apps.docs.editors.sheets", "chat"), ("com.termux", "terminal"),
])
def test_a_phone_app_is_a_chat_unless_it_is_known_to_hold_pages(app, where):
    assert layout.destination(app, phone=True) == where


def test_the_phone_gets_line_breaks_only_when_they_are_clearly_wanted():
    groceries = "I need to get milk, eggs, and bread."
    assert clean(groceries, app="com.android.chrome", phone=True).text == groceries
    assert clean(groceries, app="com.samsung.android.app.notes", phone=True).text.count("\n- ") == 3
    note = "Hi Anna, thanks for the quick reply. Tuesday works for me. Thanks, Joe."
    assert clean(note, app="com.whatsapp", phone=True).text == note
    assert "\n\n" in clean(note, app="com.google.android.gm", phone=True).text
    assert clean("Step one, open it. Step two, close it.", app="com.termux", phone=True).text == "Step one, open it. Step two, close it."
    assert clean("One new line two.", app="com.android.chrome", phone=True).text == "One\nTwo."


@pytest.mark.parametrize("text", [
    "Bring snacks. No nuts, please, because of Ella.", "Bring snacks. Maybe chips, maybe fruit, whatever you like.",
    "Get well soon, and rest, and drink a lot.", "Get ready, pack your bag, and call me.", "Step one is easy, step two is not.",
    "The steps are steep, slippery, and dark."])
def test_ordinary_sentences_that_look_like_lists(text):
    assert layout.make_lists(text) == (text, False)
