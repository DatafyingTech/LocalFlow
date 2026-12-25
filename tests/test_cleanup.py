"""Unit tests for the rules pass (no GPU, no network)."""
from __future__ import annotations

import copy
import importlib.util
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# The rules pass itself is pure Python (stdlib + PyYAML). A few tests below also exercise
# localflow.llm (needs `requests`) or the audio helper (needs `numpy`); skip those when only the
# CI dependencies are installed, so `pytest tests/test_cleanup.py` is green without the GPU stack.
def _has(mod: str) -> bool:
    try:
        return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError):
        return False


needs_requests = pytest.mark.skipif(not _has("requests"), reason="requests not installed (runtime stack absent)")
needs_numpy = pytest.mark.skipif(not _has("numpy"), reason="numpy not installed (runtime stack absent)")

from localflow import cleanup  # noqa: E402
from localflow.config import DEFAULTS  # noqa: E402


@pytest.fixture
def cfg():
    c = copy.deepcopy(DEFAULTS["cleanup"])
    c["dictionary"] = {"local flow": "LocalFlow", "acme": "Acme", "jon": "John"}
    c["snippets"] = {"my signature": "Best regards,\nAlex", "sig short": "-- A"}
    return c


def clean(text, cfg):
    return cleanup.clean(text, cfg)


# ------------------------------------------------------------------ the end-to-end TTS sentence
def test_tts_sentence(cfg):
    raw = "Um so this is a test comma scratch that this is the final test period new line press enter."
    r = clean(raw, cfg)
    assert r.text == "So this is the final test."
    assert r.press_enter is True
    assert r.backtracks == 1


# ------------------------------------------------------------------ fillers
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("um so this is it", "So this is it"),
        ("Um, I think, uh, we should go.", "I think we should go."),
        ("this is umm really uhh good", "This is really good"),
        ("Hmm. Let me think.", "Let me think."),
        ("He said that, like, the parts are late.", "He said that the parts are late."),
        ("Tell me, uh, like, where it is.", "Tell me, like, where it is."),
        ("A poem about, about the moon.", "A poem about the moon."),
        ("He is like, you know, the best.", "He is the best."),
        ("It rained, you know, but we went.", "It rained, but we went."),
        ("As you know, I like tea.", "As you know, I like tea."),
        ("Do you know, by any chance, a place like this?", "Do you know, by any chance, a place like this?"),
    ],
)
def test_fillers(cfg, raw, expected):
    assert clean(raw, cfg).text == expected


def test_fillers_disabled(cfg):
    cfg["remove_fillers"] = False
    assert "um" in clean("um hello", cfg).text.lower()


def test_filler_not_inside_words(cfg):
    # "um" must not eat "umbrella", "uh" must not eat "uhuru"
    assert clean("bring an umbrella", cfg).text == "Bring an umbrella"


# ------------------------------------------------------------------ spoken punctuation
@pytest.mark.parametrize(
    "raw, expected",
    [
        ("hello comma world period", "Hello, world."),
        ("hello, comma, world, period.", "Hello, world."),  # ASR already added punctuation around the command words
        ("is it done question mark", "Is it done?"),
        ("wow exclamation point", "Wow!"),
        ("first item new line second item", "First item\nSecond item"),
        ("para one new paragraph para two", "Para one\n\nPara two"),
        ("Para one. New line. Para two.", "Para one.\nPara two."),
        ("a semicolon b colon c", "A; b: c"),
        ("wait dot dot dot what", "Wait... what"),
        ("send to bob at sign example dot com", "Send to bob@example.com"),
        ("fifty percent sign off", "Fifty% off"),
        ("path c backslash users slash alex", "Path c\\users/alex"),
        ("hashtag win and a dash b", "#win and a - b"),
        ("great, um. next", "Great. Next"),
        ("ninety nine percent sign done", "Ninety nine% done"),
    ],
)
def test_spoken_punctuation(cfg, raw, expected):
    assert clean(raw, cfg).text == expected


def test_spoken_punctuation_disabled(cfg):
    cfg["spoken_punctuation"] = False
    assert clean("hello comma world", cfg).text == "Hello comma world"


# ------------------------------------------------------------------ repeats
def test_collapse_repeats(cfg):
    assert clean("the the report is is ready", cfg).text == "The report is is ready"  # 'is' allowed to repeat
    assert clean("we we we should go", cfg).text == "We should go"
    assert clean("send send it", cfg).text == "Send it"


# ------------------------------------------------------------------ dictionary
def test_dictionary_whole_word_case_insensitive(cfg):
    assert clean("open local flow and Local Flow now", cfg).text == "Open LocalFlow and LocalFlow now"
    assert clean("ask jon about acme", cfg).text == "Ask John about Acme"
    # not inside other words
    assert clean("jonathan uses acmeX", cfg).text == "Jonathan uses acmeX"


def test_dictionary_after_punctuation(cfg):
    assert clean("we use acme.", cfg).text == "We use Acme."


# ------------------------------------------------------------------ snippets
def test_snippet_whole_dictation_with_trailing_period(cfg):
    r = clean("My signature.", cfg)
    assert r.text == "Best regards,\nAlex"
    assert r.snippet_fired is True


def test_snippet_mid_sentence(cfg):
    r = clean("thanks for the help. my signature", cfg)  # several lines: only at the end of a sentence
    assert r.text.endswith("Best regards,\nAlex") and r.snippet_fired
    for said in ["Where is my signature?", "Thanks and then my signature and done"]:
        r = clean(said, cfg)
        assert r.text == said and not r.snippet_fired


def test_a_snippet_of_several_lines_is_not_put_into_a_sentence_about_it(cfg):
    r = clean("My signature is hard to read.", cfg)
    assert r.text == "My signature is hard to read." and not r.snippet_fired
    assert clean("Thanks for the help. My signature.", cfg).text == "Thanks for the help. Best regards,\nAlex"


def test_snippet_not_partial(cfg):
    assert clean("sig shortly", cfg).text == "Sig shortly"
    assert clean("sig short", cfg).text == "-- A"


# ------------------------------------------------------------------ press enter
@pytest.mark.parametrize(
    "raw, expected, enter",
    [
        ("hello world press enter", "Hello world", True),
        ("hello world, press enter.", "Hello world", True),
        ("Hello world. Press Enter.", "Hello world.", True),
        ("hit enter", "", True),
        ("please press enter to continue", "Please press enter to continue", False),  # not trailing
        ("hello world", "Hello world", False),
    ],
)
def test_press_enter(cfg, raw, expected, enter):
    r = clean(raw, cfg)
    assert (r.text, r.press_enter) == (expected, enter)


# ------------------------------------------------------------------ tidy / misc
def test_capitalisation_and_spacing(cfg):
    assert clean("hello . world , again", cfg).text == "Hello. World, again"
    assert clean("i think i'm fine", cfg).text == "I think I'm fine"
    assert clean("done. next thing? yes! ok", cfg).text == "Done. Next thing? Yes! Ok"


def test_empty_and_whitespace(cfg):
    assert clean("", cfg).text == ""
    assert clean("   ", cfg).text == ""


def test_rules_off_returns_raw(cfg):
    cfg["rules"] = False
    assert clean("um hello comma world", cfg).text == "um hello comma world"


def test_post_llm_applies_dictionary(cfg):
    assert cleanup.post_llm("we love local flow", cfg) == "We love LocalFlow"


def test_post_llm_normalises_quotes_and_newlines(cfg):
    out = cleanup.post_llm("It\u2019s \u201cdone\u201d, \u2018ok\u2019.\n\n\n\nNext line", cfg)
    assert out == "It's \"done\", 'ok'.\n\nNext line"


def test_result_is_dataclass(cfg):
    r = clean("hi", cfg)
    assert isinstance(r, cleanup.CleanResult)
    assert r.text == "Hi" and r.press_enter is False


# ------------------------------------------------------------------ LLM timeout scaling (no network)
@needs_requests
def test_llm_timeout_scales_with_words():
    from localflow.llm import OllamaClient

    c = OllamaClient({"timeout_ms": 800, "timeout_per_word_ms": 15, "timeout_max_ms": 2500})
    assert c.timeout_for("short text") == pytest.approx(0.8 + 2 * 0.015)
    assert c.timeout_for(" ".join(["word"] * 60)) == pytest.approx(0.8 + 60 * 0.015)  # 1.7 s
    assert c.timeout_for(" ".join(["word"] * 500)) == pytest.approx(2.5)  # capped


@needs_numpy
def test_audio_normalize():
    import numpy as np

    pytest.importorskip("sounddevice", reason="localflow.audio imports the audio stack")
    from localflow.audio import normalize

    a = np.array([0.0, 0.05, -0.02, 0.0], dtype=np.float32)
    n = normalize(a, -3.0)
    assert float(np.abs(n).max()) == pytest.approx(10 ** (-3 / 20), abs=1e-4)
    silent = np.full(100, 1e-6, dtype=np.float32)
    assert normalize(silent) is silent  # below min_peak: untouched
    assert normalize(np.zeros(0, dtype=np.float32)).size == 0


def test_spoken_punctuation_does_not_double_up(cfg):
    # Parakeet often punctuates the sentence itself, so a spoken "question mark" on the end
    # of an already-terminated sentence must not produce "Friday??".
    assert clean("hey Sarah comma can you send me that report by Friday question mark",
                 cfg).text == "Hey Sarah, can you send me that report by Friday?"
    assert clean("Are we done? question mark", cfg).text == "Are we done?"
    assert clean("this is a test period", cfg).text == "This is a test."


def test_a_comma_before_a_terminal_mark_keeps_the_mark(cfg):
    """"comma question mark" ends the sentence; it does not paste a control character.

    The replacement in _tidy_punctuation was written into the file as a literal 0x01 byte
    instead of the backreference "\\1", so "is that right comma question mark" came out as
    "Is that right\\x01" - an invisible control character where the "?" belonged.
    """
    for said, want in (
        ("is that right comma question mark", "Is that right?"),
        ("stop comma exclamation mark", "Stop!"),
    ):
        got = clean(said, cfg).text
        assert got == want
        assert not any(ord(ch) < 32 and ch not in "\n\t" for ch in got)


# ------------------------------------------------------------------ long-text segmenting (llm)
def test_segment_text_keeps_short_text_whole():
    from localflow.llm import segment_text
    assert segment_text("Short sentence. Another one.", 400) == ["Short sentence. Another one."]
    assert segment_text("   ", 400) == []


def test_segment_text_splits_only_at_sentence_ends():
    from localflow.llm import segment_text
    sents = [f"Sentence number {i} has exactly seven words here." for i in range(60)]  # 8 words each
    text = " ".join(sents)
    segs = segment_text(text, 50)
    assert len(segs) >= 8
    assert all(len(s.split()) <= 50 for s in segs)
    assert all(s.endswith(".") for s in segs)          # never cut mid-sentence
    assert " ".join(segs).split() == text.split()      # nothing lost, nothing duplicated


def test_segment_text_hard_splits_a_runaway_sentence():
    from localflow.llm import segment_text
    text = " ".join(f"w{i}" for i in range(1000))     # no punctuation at all
    segs = segment_text(text, 400)
    assert len(segs) == 3
    assert " ".join(segs).split() == text.split()


def test_segment_text_keeps_a_correction_with_its_sentence():
    from localflow.llm import segment_text
    # Seven 5-word sentences (35 words) plus "Send a report to Mark." (5 words) land exactly on a
    # 40-word segment limit, so without the correction glue "No, no, wait." would be the first
    # sentence of the NEXT segment and the model could never see what it corrects.
    filler = " ".join(f"Filler sentence number {i} here." for i in range(7))
    tail = " ".join(f"Trailing sentence number {i} here." for i in range(7))
    text = filler + " Send a report to Mark. No, no, wait. I meant to say send it to Sarah. " + tail
    segs = segment_text(text, 40)
    seg = next(s for s in segs if "Send a report to Mark." in s)
    assert "No, no, wait." in seg and "I meant to say send it to Sarah." in seg, segs
    assert " ".join(segs).split() == text.split()


# ------------------------------------------------------------------ correct text stays as it is
@pytest.mark.parametrize("said", [
    "The Jurassic period was long.",
    "Is there a grace period?",
    "She missed her period.",
    "A two week period is enough.",
    "That period of my life is over.",
    "Over a 30 day period we saw growth.",
    "He made a mad dash for the door.",
    "We installed a dash cam.",
    "The slash in the URL is wrong.",
    "Put a hyphen between the words.",
    "Use a colon after the greeting.",
    "Add a new line to the file.",
    "Go to the next line.",
    "It ends with a question mark.",
    "The hashtag is trending.",
    "We registered the trademark last year.",
    "What does the asterisk mean?",
    "They went to the new line of stores.",
    "Never use an ellipsis in a title.",
    "Each period lasts 45 minutes.",
    "Third period starts at 10.",
    "There was a long period without rain.",
    "The plus sign is on the left.",
    "I have a comma in my name.",
    "Print the ampersand character.",
    "They will slash the budget.",
    "We got an extra period of time.",
    "I'd dash home if I could.",
    "The build is 1.0.3 and runs on Node.js.",
    "Meet at 221B Baker Street, St. Louis, Mo. 63101.",
    "The ratio was 3.5 to 1, i.e. quite high.",
    "Dr. J. R. Smith Jr. is here.",
    "Go to example.com/help?id=5 now.",
    "My e-mail is a.b.c@mail.example.co.uk.",
    "Call 1-800-555-0199 ext. 12.",
    "It's 5 a.m. now.",
    "We sell apples, etc. to schools.",
    "The password is 1 1 2 2.",
    "Room 5 5 5 is free.",
    "New York, New York is a big city.",
    "That was very, very good.",
    "Bye bye.",
    "It is what it is.",
    "Knock knock.",
    "No, no, no.",
    "He had had a bad day.",
    "I think that that is wrong.",
    "The Er River is in China.",
    "Uh-huh, that's right.",
    "Uh-oh, I broke it.",
    "My name is Um Hassan.",
    "The meeting starts at 3:30 p.m. on Friday.",
    "Go to www.example.com and open report.final.docx.",
    "We met at 5 at example.com headquarters, and I saw it at example.com.",
    "The U.S. economy grew by 2.5 percent, e.g. in Ohio.",
    "The ER doctor saw me. Call 555 555 1234.",
    "It was a long, long day, over and over and over.",
])
def test_correct_text_is_not_touched(cfg, said):
    assert clean(said, cfg).text == said


@pytest.mark.parametrize("said, typed", [
    ("Dinner is ready period.", "Dinner is ready."),
    ("I'm on my way exclamation mark!", "I'm on my way!"),
    ("Are you home question mark?", "Are you home?"),
    ("Buy milk new line buy eggs.", "Buy milk\nBuy eggs."),
    ("Point one new paragraph point two.", "Point one\n\nPoint two."),
    ("He is nice comma but he is always late period.", "He is nice, but he is always late."),
    ("See you at 3 p.m. period new line Bring cake.", "See you at 3 p.m.\nBring cake."),
    ("Is it at 5 p.m. question mark?", "Is it at 5 p.m.?"),
    ("Write to jane.doe at example.com today.", "Write to jane.doe@example.com today."),
    ("My e-mail is robin at example.org.", "My e-mail is robin@example.org."),
    ("My handle is at sign robin.", "My handle is @robin."),
    ("The site is www dot example dot com.", "The site is www.example.com."),
    ("Write to info at sign example.org please.", "Write to info@example.org please."),
    ("It's 20 percent sign off.", "It's 20% off."),
    ("Use and slash or in that sentence.", "Use and/or in that sentence."),
    ("Call 555 dash 123 dash 4567.", "Call 555-123-4567."),
    ("Read pages 5 dash 10.", "Read pages 5-10."),
    ("He said open quote I am tired close quote and left.", "He said \"I am tired\" and left."),
    ("Total colon 45 dollars.", "Total: 45 dollars."),
    ("The well hyphen known singer.", "The well-known singer."),
    ("Wait dot dot dot what?", "Wait... what?"),
    ("New line. New line. Hello.", "Hello."),
    ("Thanks for the help. New paragraph. See you soon.", "Thanks for the help.\n\nSee you soon."),
    ("We are going to to the store.", "We are going to the store."),
    ("I want want to go.", "I want to go."),
    ("It was it was raining.", "It was raining."),
    ("He, um, he left.", "He left."),
    ("I was, I was thinking.", "I was thinking."),
    ("Um.", ""),
    ("So, uh, what now?", "So, what now?"),
    ("Great, um. Next, please.", "Great. Next, please."),
    ("It fell by$3 to$20.", "It fell by $3 to $20."),
    ("The um 3 o'clock train.", "The 3 o'clock train."),
])
def test_commands_stutters_and_symbols(cfg, said, typed):
    assert clean(said, cfg).text == typed


@pytest.mark.parametrize("said, typed, enter", [
    ("Looks good to me, press enter.", "Looks good to me", True),
    ("Run the tests. Press enter", "Run the tests.", True),
    ("Ok press enter", "Ok", True),
    ("When you are done, press enter.", "When you are done, press enter.", False),
    ("Now hit enter.", "Now hit enter.", False),
    ("Fill in the form, then press enter.", "Fill in the form, then press enter.", False),
    ("Click the box, type your name, and hit enter.", "Click the box, type your name, and hit enter.", False),
    ("I told her to press enter.", "I told her to press enter.", False),
    ("Press enter.", "", True),
    ("Send it now. Press Enter!", "Send it now.", True),
    ("Yes please press enter.", "Yes please press enter.", False),
])
def test_press_enter_is_an_order_only_at_the_end_of_a_thought(cfg, said, typed, enter):
    r = clean(said, cfg)
    assert (r.text, r.press_enter) == (typed, enter)


@pytest.mark.parametrize("said, typed", [
    ("I'd like to schedule, uh, schedule a call.", "I'd like to schedule a call."),
    ("Put it on the, um, on the table.", "Put it on the table."),
    ("We could go to, uh, um, to the lake.", "We could go to the lake."),
    ("Then the new boss, uh, the new boss came in.", "Then the new boss came in."),
    ("Can we move, like, move the meeting?", "Can we move the meeting?"),
    ("Um, we need, um we need more time.", "We need more time."),
])
def test_a_word_said_again_after_a_filler_is_a_stutter(cfg, said, typed):
    assert clean(said, cfg).text == typed


@pytest.mark.parametrize("said, typed", [
    ("Call 555, uh, 555 1234.", "Call 555 555 1234."),
    ("It was a long, long day.", "It was a long, long day."),
    ("We ran and ran, um, until noon.", "We ran and ran until noon."),
    ("He knows the ER the nurse works in.", "He knows the ER the nurse works in."),
    ("Again and again, uh, she called.", "Again and again she called."),
])
def test_a_repeat_without_a_filler_or_of_a_number_stays(cfg, said, typed):
    assert clean(said, cfg).text == typed
