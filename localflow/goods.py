"""Things that people put on lists. Said without a pause they arrive without commas ("milk eggs bread and orange juice"), and
only a known thing can be told from the next one. A word that also joins with the one before it is here with its partners
("chicken soup", "tomato soup"), so that the longest one wins.
"""
from __future__ import annotations

GOODS = frozenset("""
soap dish|razor blades|cotton swabs|q-tips|makeup remover|nail clippers|comb|contact solution|turkey club|veggie wrap|fish tacos|club sandwich|grilled cheese|
milk|eggs|egg|bread|butter|cheese|yogurt|rice|pasta|spaghetti|noodles|flour|sugar|salt|pepper|honey|jam|cereal|oatmeal|coffee|tea|water|beer|wine|
soda|bacon|ham|sausage|sausages|chicken|beef|pork|turkey|fish|salmon|tuna|shrimp|apples|bananas|oranges|grapes|strawberries|blueberries|lemons|limes|
pears|peaches|avocados|tomatoes|potatoes|onions|garlic|carrots|celery|lettuce|spinach|broccoli|cucumbers|mushrooms|peppers|corn|beans|peas|cabbage|
zucchini|ginger|basil|parsley|cilantro|ketchup|mustard|mayonnaise|mayo|vinegar|pickles|olives|nuts|almonds|crackers|cookies|chocolate|popcorn|bagels|
tortillas|buns|napkins|detergent|soap|shampoo|conditioner|toothpaste|deodorant|batteries|sponges|bleach|diapers|wipes|tissues|matches|candles|
charcoal|ice|orange juice|apple juice|tomato sauce|soy sauce|hot sauce|olive oil|vegetable oil|peanut butter|cream cheese|sour cream|ice cream|
whipped cream|cottage cheese|ground beef|ground turkey|chicken breast|chicken breasts|chicken thighs|potato chips|tortilla chips|hot dogs|
hot dog buns|hamburger buns|green onions|red onions|green beans|black beans|sweet potatoes|bell peppers|baby spinach|baking soda|baking powder|
brown sugar|maple syrup|almond milk|oat milk|soy milk|toilet paper|paper towels|paper plates|dish soap|hand soap|laundry detergent|trash bags|
garbage bags|light bulbs|dog food|cat food|cat litter|coffee filters|cumin|turmeric|cardamom|sumac|paprika|cinnamon|nutmeg|oregano|thyme|rosemary|
curry powder|chili powder|bay leaves|cloves|vanilla|mint|dill|sage|chives|mackerel|haddock|squid|mussels|cod|trout|crab|lobster|clams|scallops|
sardines|anchovies|halibut|pencils|pens|erasers|glue|scissors|rulers|crayons|markers|notebooks|folders|binders|glue sticks|index cards|
construction paper|sticky notes|printer paper|paper clips|staples|highlighters|envelopes|stamps|sticky tape|colored pencils|pencil sharpener|
lunch box|toothbrush|charger|passport|sunglasses|swimsuit|sunscreen|socks|underwear|pajamas|sandals|sneakers|jeans|t-shirts|sweater|raincoat|hat|
gloves|scarf|towel|towels|flashlight|tent|sleeping bag|sleeping bags|bug spray|first aid kit|water bottle|phone charger|rain jacket|hiking boots|
running shoes|tripod|lens cloth|spare battery|memory cards|memory card|headphones|laptop|umbrella|hairbrush|razor|razors|mouthwash|dental floss|
body wash|hand sanitizer|lotion|pacifier|bottles|baby food|baby wipes|blanket|blankets|pillow|pillows|bibs|onesies|wood glue|sandpaper|wall anchors|
paint rollers|paint brushes|painter's tape|duct tape|electrical tape|masking tape|nails|screws|wood screws|bolts|washers|hammer|screwdriver|pliers|
wrench|tape measure|drill bits|zip ties|extension cord|caulk|spackle|primer|drop cloth|work gloves|potting soil|mulch|fertilizer|grass seed|
garden hose|balloons|streamers|cups|plates|forks|spoons|knives|paper cups|plastic cups|tablecloth|cake|ice cubes|squash|pretzels|popsicles|eggplant|
leeks|radishes|beets|turnips|parsnips|pumpkin|plums|cherries|kiwis|melons|cantaloupe|apricots|figs|dates|raisins|walnuts|pecans|cashews|peanuts|oats|
granola|quinoa|couscous|tofu|hummus|salsa|guacamole|feta|mozzarella|parmesan|cheddar|ravioli|macaroni|lasagna noodles|breadcrumbs|yeast|cornstarch|
cocoa powder|chocolate chips|marshmallows|graham crackers|pancake mix|waffles|croissants|muffins|donuts|pita bread|garlic bread|soap bars|juice boxes|
sparkling water|iced tea|lemonade|cranberry juice|tomato paste|chicken broth|fish sticks|frozen peas|frozen pizza|cauliflower|asparagus|watermelon|
pineapple|mangoes|raspberries|kale|lentils|chips|aluminum foil|plastic wrap|headache|fever|nausea|dizziness|cough|dry cough|chills|fatigue|rash|
vomiting|diarrhea|runny nose|sore throat|back pain|swelling|portugal|morocco|iceland|vietnam|spain|france|italy|germany|austria|switzerland|belgium|
netherlands|denmark|norway|sweden|finland|poland|greece|croatia|hungary|ireland|scotland|england|canada|mexico|brazil|argentina|chile|peru|colombia|
japan|china|india|thailand|indonesia|australia|new zealand|egypt|kenya|south africa|red|navy|olive|blue|green|yellow|orange|purple|pink|black|white|
gray|grey|brown|beige|teal|turquoise|burgundy|ivory|cream|silver|gold|violin|viola|cello|oboe|timpani|flute|clarinet|trumpet|trombone|tuba|piano|
guitar|drums|bass|harp|saxophone|bassoon|french horn|bandages|gauze|tweezers|antiseptic|antiseptic wipes|aspirin|ibuprofen|thermometer|cough drops|
vitamins|eye drops|level|cordless drill|impact driver|angle grinder|shop vacuum|circular saw|tile saw|table saw|saw|chisel|socket set|utility knife|
safety glasses|ear plugs|hard hat|ladder|stud finder|allen keys|crowbar|clamps|hinges|brackets|spacers|grout|knee pads|buckets|mop|broom|dustpan|
lavender|roses|tulips|daisies|petunias|marigolds|geraniums|salvia|coneflowers|hydrangeas|tomato plants|tomato seeds|compost|trowel|rake|shovel|
wheelbarrow|watering can|laundry|dishes|vacuuming|dusting|ironing|homework|mopping|groceries|electrician|plumber|carpenter|painter|receptionist|nurse|
night nurse|cashier|cook|dishwasher|janitor|driver|forklift driver|truck driver|welder|accountant|bookkeeper|security guard|lantern|canteen|compass|
backpack|sleeping pad|camp stove|cooler|firewood|insect repellent|rope|tarp|soup|salad|tomato soup|chicken soup|vegetable soup|roast chicken|
roast beef|mashed potatoes|green salad|apple pie|pumpkin pie|cheesecake|fruit salad|potato salad|coleslaw|cornbread|garlic knots|meatballs|pizza|
tacos|burritos|burgers|hamburgers|steak|ribs|chicken wings|french fries|stuffing|gravy|cranberry sauce|dinner rolls|kitchen|bathroom|bedroom|
living room|dining room|hallway|garage|basement|attic|laundry room|porch|monitor|keyboard|mouse|webcam|printer|toner|headset|docking station|
power strip|hdmi cable|usb cable|router|scanner|speakers|microphone|projector|math|reading|science|history|geography|biology|chemistry|physics|
english|spanish|car seat|stroller|diaper cream|formula|crib sheets|burp cloths
""".replace("\n", "").split("|"))
