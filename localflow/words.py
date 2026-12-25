"""Word lists and small text helpers shared by the rules, the layout and the check on the model's edits."""
from __future__ import annotations

import re


def _set(words: str) -> frozenset[str]:
    return frozenset(words.split())


DETERMINERS = _set("the a an my your his her our their its this that these those every each another")
# these also stand alone ("I want this, period")
LOOSE_DETERMINERS = _set("this that these those his each another")
PREPOSITIONS = _set("to at on in by for from with of into onto near under over about around between before after "
                    "until till during through against without within behind beside inside outside per")
PRONOUNS = _set("i you he she it we they me him her us them who somebody someone everybody everyone nobody "
                "anybody anyone something nothing everything there")
MODALS = _set("can could will would shall should may might must cannot can't couldn't won't wouldn't shouldn't "
              "didn't don't doesn't not never gonna gotta")
AUXILIARIES = _set("is are was were be been being am has have had do does did isn't aren't wasn't weren't "
                   "hasn't haven't hadn't it's that's there's he's she's what's i'm i've i'd i'll we're we've we'd "
                   "we'll you're you've you'd you'll they're they've they'd they'll he'd he'll she'd she'll let's")
CONJUNCTIONS = _set("and or but so nor yet because if when while although though since unless that which who "
                    "whose where why how whether than as")
FUNCTION_WORDS = (DETERMINERS | PREPOSITIONS | PRONOUNS | MODALS | AUXILIARIES | CONJUNCTIONS
                  | _set("no yes please then also just very too what some any all both here now ok okay well up down "
                         "out off again only even still more most much many such own same other"))
VERBS = _set("""
add adjust answer apply arrange ask attach avoid back bake be boil book bring build buy call cancel charge check choose
clean click close collect come cook copy create cut decide delete deliver do download drive drop edit eat email empty enter
explain feed fill find finish fix fold follow forward get give go grab hand hang have heat help hold install invite join keep
leave let lift list listen load lock look mail make measure meet mix move mow open order organize pack paint paste pay
pick place plan plug pour preheat prepare press print pull push put read record remind remove renew repair repeat replace
reply reset restart restore return review rinse run save schedule select sell send serve set shake ship show shut sign sit
sort stand start stay stir stop store submit sweep take talk tell test text throw tie tighten try turn type unplug update
upload use vacuum visit wait walk wash watch water weigh wipe work wrap write
""")
# what a step or a task may start with as well; elsewhere many of these are things ("the log", "a brush")
ORDERS = VERBS | _set("""
beat blend boil brew brush bend chop click combine confirm configure connect contact cool cover crack dig dip disable disconnect dissolve
drag drain drill dry dust email enable erase execute exit fill flip flush fold freeze fry glue grate grease grill grind hammer hire inform insert
knead label lay learn line locate log login logout mark marinate mash melt mount mow navigate notify paint park peel pet pick polish post power practice
prepare prime print proofread rake refill register release remember repot research reserve return rewire rinse roast roll rub sand scan
schedule scoop scrape screw scroll scrub seal season secure separate sew shut sift simmer slice slide soak spray spread sprinkle squeeze
steam strain stretch study stuff swap swipe switch tap tape taste tell tidy tie toast toss touch transfer trim twist unfold uninstall
unlock unmount unpack unscrew untie verify warm wax weed whisk wind zip
""")
# past tense that does not end in -ed; "read", "cut" and "put" may be orders
PAST = _set("went came got took made sold rose fell grew ran left felt kept lost won gave found told said thought knew saw heard bought brought "
            "paid sent spent held stood began broke chose drove ate drank flew forgot slept spoke wrote threw wore met died")
WEEKDAYS = _set("monday tuesday wednesday thursday friday saturday sunday")
MONTHS = _set("january february march april may june july august september october november december")
NUMBER_WORDS = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split())}
NUMBER_WORDS.update(thirty=30, forty=40, fifty=50, sixty=60, seventy=70, eighty=80, ninety=90)
NUMBER_SCALES = {"hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9}
ORDINALS = {w: i + 1 for i, w in enumerate(
    "first second third fourth fifth sixth seventh eighth ninth tenth".split())}
NEGATIONS = _set("no not never none nobody nothing neither nor nowhere cannot without hardly")

# words of one kind: a correction swaps one for another ("red, no, blue")
KINDS: dict[str, frozenset[str]] = {
    "weekday": WEEKDAYS,
    "month": MONTHS,
    "day": _set("today tomorrow tonight yesterday"),
    "part of day": _set("morning afternoon evening night"),
    "clock": _set("noon midnight"),
    "ordinal": frozenset(ORDINALS),
    "colour": _set("red blue green yellow orange purple pink black white grey gray brown silver gold beige"),
    "size": _set("small medium large big tiny huge"),
    "yes or no": _set("yes no"),
    "side": _set("left right"),
    "direction": _set("north south east west"),
    "way": _set("up down"),
    "state": _set("open closed on off"),
    "truth": _set("true false"),
    "order": _set("before after"),
    "heat": _set("hot cold warm cool"),
    "unit": _set("inches feet yards miles meters centimeters kilometers pounds ounces grams kilos cups tablespoons "
                 "teaspoons minutes hours days weeks months years seconds dollars cents euros"),
}

# Groceries that are often said without a pause between them ("milk eggs bread and orange juice"). Words that join
# with the one before them (soup, sauce, juice, oil) are only here together with it.
GOODS = frozenset("""
milk|eggs|egg|bread|butter|cheese|yogurt|rice|pasta|spaghetti|noodles|flour|sugar|salt|pepper|honey|jam|cereal|oatmeal|coffee|tea|water|
beer|wine|soda|bacon|ham|sausage|sausages|chicken|beef|pork|turkey|fish|salmon|tuna|shrimp|apples|bananas|oranges|grapes|strawberries|
blueberries|lemons|limes|pears|peaches|avocados|tomatoes|potatoes|onions|garlic|carrots|celery|lettuce|spinach|broccoli|cucumbers|
mushrooms|peppers|corn|beans|peas|cabbage|zucchini|ginger|basil|parsley|cilantro|ketchup|mustard|mayonnaise|mayo|vinegar|pickles|olives|
nuts|almonds|crackers|cookies|chocolate|popcorn|bagels|tortillas|buns|napkins|detergent|soap|shampoo|conditioner|toothpaste|deodorant|
batteries|sponges|bleach|diapers|wipes|tissues|matches|candles|charcoal|ice|orange juice|apple juice|tomato sauce|soy sauce|hot sauce|
olive oil|vegetable oil|peanut butter|cream cheese|sour cream|ice cream|whipped cream|cottage cheese|ground beef|ground turkey|
chicken breast|chicken breasts|chicken thighs|potato chips|tortilla chips|hot dogs|hot dog buns|hamburger buns|green onions|red onions|
green beans|black beans|sweet potatoes|bell peppers|baby spinach|baking soda|baking powder|brown sugar|maple syrup|almond milk|oat milk|
soy milk|toilet paper|paper towels|paper plates|dish soap|hand soap|laundry detergent|trash bags|garbage bags|light bulbs|dog food|cat food|
cat litter|coffee filters|cumin|turmeric|cardamom|sumac|paprika|cinnamon|nutmeg|oregano|thyme|rosemary|curry powder|chili powder|bay leaves|cloves|
vanilla|mint|dill|sage|chives|mackerel|haddock|squid|mussels|cod|trout|crab|lobster|clams|scallops|sardines|anchovies|halibut|
pencils|pens|erasers|glue|scissors|rulers|crayons|markers|notebooks|folders|binders|glue sticks|index cards|construction paper|sticky notes|
printer paper|paper clips|staples|highlighters|envelopes|stamps|sticky tape|colored pencils|pencil sharpener|lunch box|
toothbrush|charger|passport|sunglasses|swimsuit|sunscreen|socks|underwear|pajamas|sandals|sneakers|jeans|t-shirts|sweater|raincoat|hat|gloves|
scarf|towel|towels|flashlight|tent|sleeping bag|sleeping bags|bug spray|first aid kit|water bottle|phone charger|rain jacket|hiking boots|
running shoes|tripod|lens cloth|spare battery|memory cards|memory card|headphones|laptop|umbrella|hairbrush|razor|razors|mouthwash|dental floss|
body wash|hand sanitizer|lotion|pacifier|bottles|baby food|baby wipes|blanket|blankets|pillow|pillows|bibs|onesies|
wood glue|sandpaper|wall anchors|paint rollers|paint brushes|painter's tape|duct tape|electrical tape|masking tape|nails|screws|wood screws|bolts|
washers|hammer|screwdriver|pliers|wrench|tape measure|drill bits|zip ties|extension cord|caulk|spackle|primer|drop cloth|work gloves|
potting soil|mulch|fertilizer|grass seed|garden hose|balloons|streamers|cups|plates|forks|spoons|knives|paper cups|plastic cups|tablecloth|cake|
ice cubes|squash|pretzels|popsicles|eggplant|leeks|radishes|beets|turnips|parsnips|pumpkin|plums|cherries|kiwis|melons|cantaloupe|apricots|figs|dates|raisins|walnuts|pecans|cashews|
peanuts|oats|granola|quinoa|couscous|tofu|hummus|salsa|guacamole|feta|mozzarella|parmesan|cheddar|ravioli|macaroni|lasagna noodles|breadcrumbs|yeast|
cornstarch|cocoa powder|chocolate chips|marshmallows|graham crackers|pancake mix|waffles|croissants|muffins|donuts|pita bread|garlic bread|
soap bars|juice boxes|sparkling water|iced tea|lemonade|cranberry juice|tomato paste|chicken broth|fish sticks|frozen peas|frozen pizza|cauliflower|asparagus|watermelon|pineapple|mangoes|raspberries|kale|lentils|chips|aluminum foil|plastic wrap
""".replace("\n", "").split("|"))

TITLES = _set("mr mrs ms miss dr prof professor sir madam father sister pastor judge captain coach uncle aunt")
_ABBREVIATIONS = _set("mr mrs ms dr prof st jr sr vs etc inc ltd corp co dept approx ave blvd rd apt e.g i.e a.m p.m ph.d")
_CAN_END = _set("etc inc ltd corp co jr sr a.m p.m ph.d")  # an abbreviation that may also be the last word of a sentence

# a word: letters and digits, with dots, commas, colons and so on only inside it ("3:30", "p.m.", "bob@example.com")
WORD = re.compile(r"[AaPp]\.[Mm]\.|[$€£]?\w+(?:[.,:'’@/&+-]+\w+)*%?")


def plain(word: str) -> str:
    return word.lower().replace("’", "'").strip(".,;:!?\"“”()")


def is_abbreviation(text: str, dot: int) -> bool:
    """Is the full stop at `dot` part of an abbreviation ("p.m.", "Mrs.", "U.S.", "J. Smith")?"""
    m = re.search(r"[\w.&]*$", text[max(0, dot - 40):dot])
    word = m.group(0).lower() if m else ""
    if not word:
        return False
    if word in _ABBREVIATIONS or re.fullmatch(r"(?:[a-z]\.)+[a-z]", word):
        return True
    if word == "no":
        return bool(re.match(r"\. ?\d", text[dot:]))
    return len(word) == 1 and word.isalpha() and word != "i" and m.group(0).isupper()


_END = re.compile(r"[.!?]+[\"”')\]]*(?=\s|$)|\n+")


def sentence_ends(text: str) -> list[int]:
    """Positions right after each sentence (its closing mark included, the space after it not)."""
    ends, length = [], len(text.rstrip())
    for m in _END.finditer(text):
        if text[m.start()] == "." and m.group(0)[:2] != ".." and is_abbreviation(text, m.start()):
            word = re.search(r"[\w.&]*$", text[max(0, m.start() - 40): m.start()]).group(0).lower()
            follow = re.match(r"\s+([A-Z][\w']*)", text[m.end(): m.end() + 40])
            whole = m.end() >= length
            if not whole and not (word in _CAN_END and follow and plain(follow.group(1)) in FUNCTION_WORDS | VERBS):
                continue
        ends.append(m.end())
    if not ends or text[ends[-1]:].strip():
        ends.append(len(text))
    return ends


def sentences(text: str) -> list[str]:
    out, start = [], 0
    for end in sentence_ends(text):
        s = text[start:end].strip()
        if s:
            out.append(s)
        start = end
    return out


def number_value(words: list[str]) -> float | None:
    """The value of a number in digits or words ("1,200", "$50", "twenty five", "two million")."""
    total, current, seen = 0.0, 0.0, False
    for raw in words:
        w = plain(raw).lstrip("$€£").rstrip("%").replace(",", "")
        if re.fullmatch(r"\d+(?:\.\d+)?", w):
            current += float(w)
        elif w in NUMBER_WORDS:
            current += NUMBER_WORDS[w]
        elif w in NUMBER_SCALES:
            current = (current or 1) * NUMBER_SCALES[w]
            if NUMBER_SCALES[w] >= 1000:
                total, current = total + current, 0.0
        elif "-" in w and all(p in NUMBER_WORDS for p in w.split("-")):
            current += sum(NUMBER_WORDS[p] for p in w.split("-"))
        elif w == "and" and seen:
            continue
        else:
            return None
        seen = True
    return total + current if seen else None


def is_number(word: str) -> bool:
    w = plain(word)
    return bool(re.match(r"[$€£]?\d", w)) or w in NUMBER_WORDS or w in NUMBER_SCALES or (
        "-" in w and all(p in NUMBER_WORDS for p in w.split("-")))


_CLAUSE_WORDS = _set("who whom whose which what where when why how that whoever whatever whichever wherever whenever if as once "
                     "while until unless than though although one ones those all everything anything")


def two_clauses(before: str) -> bool:
    """May one clause end and the next begin right after `before`? Then a doubled word can be grammar: "what he did
    did not help", "the car he has has a dent"."""
    clause = [plain(w) for w in re.split(r"[.,;:!?\n]", before[-160:])[-1].split()]
    if any(w in _CLAUSE_WORDS for w in clause):
        return True
    return any(w in ("i", "you", "he", "she", "it", "we", "they") and clause[k] not in CONJUNCTIONS | MODALS | AUXILIARIES
               and not (w in ("it", "you") and clause[k] in VERBS | PREPOSITIONS)  # "send it to to me"
               for k, w in enumerate(clause[1:]))


def upper_first(text: str) -> str:
    """Capital first letter, unless the first word has its own spelling ("iPhone", "setup.exe", "bob@example.com")."""
    m = re.match(r"[\"“'(]*([a-z][\w.@'’/\\-]*)", text)
    if not m:
        return text
    word = m.group(1).rstrip(".")
    if re.search(r"[A-Z@/\\]|\.\w|\d", word) and not re.fullmatch(r"(?:[a-z]\.)+[a-z]?", word):
        return text
    i = m.start(1)
    return text[:i] + text[i].upper() + text[i + 1:]
