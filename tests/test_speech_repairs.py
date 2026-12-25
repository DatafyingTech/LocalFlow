"""What people do when they speak freely: start again, tell steps in order, correct an item of a list, spell an address."""
from __future__ import annotations

import copy

import pytest

from localflow import cleanup
from localflow.config import DEFAULTS


def clean(said):
    return cleanup.clean(said, copy.deepcopy(DEFAULTS["cleanup"])).text


@pytest.mark.parametrize("said, wanted", [
    ("My problem is, my problem is that the truck is late.", "My problem is that the truck is late."),
    ("The new schedule, the new schedule starts in March.", "The new schedule starts in March."),
    ("He asked if we, if we wanted to join them.", "He asked if we wanted to join them."),
    ("They said they, they said they would call.", "They said they would call."),
    ("The thing is, the thing is, we don't have time.", "The thing is, we don't have time."),
    ("I think that... I think that the printer is broken.", "I think that the printer is broken."),
    ("The problem with that is the problem with that is nobody has a key.", "The problem with that is nobody has a key."),
    ("The man in room four, the man in room four was asleep.", "The man in room four was asleep."),
    ("We drove to, we drove all the way to Denver.", "We drove all the way to Denver."),
    ("The best way to, the easiest way to get there is by train.", "The easiest way to get there is by train."),
    ("Let me know if, let me know when you get home.", "Let me know when you get home."),
    ("So what I, what we did was wait.", "So what we did was wait."),
    ("The door is, is open and that it, it only closes when it's warm.", "The door is open and that it only closes when it's warm."),
    ("My knee is a lot better, a lot better than last month.", "My knee is a lot better than last month."),
    ("The wifi is, the wifi keeps dropping in the back office.", "The wifi keeps dropping in the back office."),
    ("On the, in the second drawer there is tape.", "In the second drawer there is tape."),
    ("It's a nice, it's a really nice apartment.", "It's a really nice apartment."),
    ("The neighbors want to look at, they want to look at the house again.", "The neighbors want to look at the house again."),
    ("I was going to, I think we should order pizza.", "I think we should order pizza."),
    ("The report isn't, the report is not finished yet.", "The report is not finished yet."),
    ("I ordered, I already ordered the paint.", "I already ordered the paint."),
    ("There are three, there are four boxes left.", "There are four boxes left."),
    ("We don't have any, we don't have enough chairs.", "We don't have enough chairs."),
    ("I was thinking, I was wondering if you have time.", "I was wondering if you have time."),
    ("We might have to, uh, we might need to reorder the tiles.", "We might need to reorder the tiles."),
    ("Do you want, would you like some tea?", "Would you like some tea?"),
    ("This, this recipe calls for buttermilk.", "This recipe calls for buttermilk."),
    ("I'd like to, I'd love to help with the sale.", "I'd love to help with the sale."),
    ("My sister, uh, my sister-in-law is bringing the salad.", "My sister-in-law is bringing the salad."),
    ("If you could if you could take a look, that would be great.", "If you could take a look, that would be great."),
    ("I guess I guess we can try it.", "I guess we can try it."),
    ("The noise starts when it, when it kicks on.", "The noise starts when it kicks on."),
    ("The thing I like about this job is, is that no day is the same.", "The thing I like about this job is that no day is the same."),
    ("He understands how, how serious this is.", "He understands how serious this is."),
    ("We can't lose another, another supplier.", "We can't lose another supplier."),
    ("We're out of, we're almost out of printer paper.", "We're almost out of printer paper."),
    ("Can you send, can you forward me the contract?", "Can you forward me the contract?"),
    ("There is, there are three boxes left.", "There are three boxes left."),
    ("The kids want, the kids wanted to stay at the beach.", "The kids wanted to stay at the beach."),
    ("The package should, should arrive tomorrow.", "The package should arrive tomorrow."),
    ("We need to order, order more paper.", "We need to order more paper."),
    ("Can you, like, give me a hand?", "Can you give me a hand?"),
    ("They have like this amazing lemon cake.", "They have this amazing lemon cake."),
    ("Is there any, any coffee left?", "Is there any coffee left?"),
    ("The meeting is at, at 4 in the small room.", "The meeting is at 4 in the small room."),
    ("We go outside unless, unless it rains.", "We go outside unless it rains."),
    ("My brother usually, usually picks up the kids.", "My brother usually picks up the kids."),
    ("The soup needs, needs a little more salt.", "The soup needs a little more salt."),
    ("Our landlord, landlord is coming at noon.", "Our landlord is coming at noon."),
    ("There was something, something wrong with the brakes of the car.", "There was something wrong with the brakes of the car."),
    ("He was, he is the only one who knows.", "He is the only one who knows."),
    ("They didn't, they don't accept cash.", "They don't accept cash."),
    ("You can take, you could take the early train.", "You could take the early train."),
    ("I think we should, I think we could ask for a discount.", "I think we could ask for a discount."),
    ("I bought, I brought the drill back yesterday.", "I brought the drill back yesterday."),
    ("The report is, the reports are in the folder.", "The reports are in the folder."),
    ("If you get, if you have time, call me.", "If you have time, call me."),
    ("Where did you, where did we park?", "Where did we park?"),
    ("We should tell the, I think we should tell the client.", "I think we should tell the client."),
    ("He had like a really bad cold.", "He had a really bad cold."),
    ("And then he, like, left.", "And then he left."),
    ("The rent is, I mean, higher than we agreed.", "The rent is higher than we agreed."),
    ("Can we, I'd like to move the appointment.", "I'd like to move the appointment."),
    ("The left one is mine and the right one is, uh, is yours.", "The left one is mine and the right one is yours."),
    ("W-w-we have three kids.", "We have three kids."),
    ("Tell the tell the customer that it's ready.", "Tell the customer that it's ready."),
    ("So so the thing is that nobody called.", "So the thing is that nobody called."),
    ("Do you, have you heard back from them?", "Have you heard back from them?"),
    ("So basically the server, the server keeps restarting every, every 20 minutes.", "So basically the server keeps restarting every 20 minutes."),
    ("There's no, there's no sign of rain.", "There's no sign of rain."),
    ("It's, it's not that I don't care.", "It's not that I don't care."),
    ("You know, I think, you know, we should go home.", "I think we should go home."),
    ("I was, like, not even hungry, but I ate it.", "I was not even hungry, but I ate it."),
    ("It was so loud that I, like, couldn't hear her.", "It was so loud that I couldn't hear her."),
])
def test_a_new_start_replaces_the_old_one(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said", [
    "Come on, come on, we are late!",
    "Thank you, thank you, that was kind.",
    "I told you, I told you a hundred times.",
    "If I can, I can help you.",
    "I know that I can, I can feel it.",
    "Whatever you do, you do well.",
    "When I saw it, it was gone.",
    "It was he, he alone, who knew.",
    "My question is, is it open?",
    "Can we, as friends, agree on that?",
    "Never, never touch that wire.",
    "This, this is what I meant.",
    "My brother, my brother's wife, and I went to the lake.",
    "When it rains, when it really rains, we stay in.",
    "She loves him, she still loves him, and she always will.",
    "She was singing, she was dancing all night.",
    "The house isn't big, the house is not even pretty, but it is ours.",
    "Do you want tea, do you want coffee, or are you fine?",
    "I will never, never lend him my car.",
    "You have to work, work harder than before.",
    "He told me, he told her, and he told everyone.",
    "I would if I could, could you?",
    "It was a long, long way home.",
    "Bye, bye, see you next week.",
    "He put his coat on, on the way out.",
    "The day after, after lunch, we left.",
    "My mother, mother of four, never complained.",
    "He was, he is and always will be the best.",
    "I know you can, I know you will do it.",
    "We can win, we will win this one.",
    "If you go, if you stay, it makes no difference.",
    "The more people come, the more people come back.",
    "The answer you get, get in writing.",
    "He is, I mean, was a good friend.",
    "He ate like a horse and slept like a baby.",
    "I had a dog like that.",
    "Do the t-test first.",
    "There was nobody, nobody at all.",
    "He ran in, in his socks.",
    "He said he would, he promised.",
    "I'd love to, I need to check though.",
    "That is the place we went to, that is the place I love.",
    "I'd rather have a small one, a small one is easier to clean.",
    "The part before the comma, the comma itself, and the rest belong together.",
    "It was a class, a class instance, and a method.",
    "New York, New York is a big city.",
    "Neither he nor I, I think, knew it.",
    "He asked me if, he asked nicely, I could stay.",
    "I called the office and the, I called them twice.",
    "I need the, I don't know, the blue one.",
    "Will will be there, and Mark marked the boxes.",
    "He said that that was all he had had.",
    "I think it's the battery, I think it's too old.",
    "Day after day after day he sat there.",
])
def test_words_said_twice_on_purpose_stay(said):
    assert clean(said) == said


def test_full_stops_only_in_a_sentence_without_end():
    said = ("My mother called last night and she said the heater is broken again and my dad tried to fix it but he made it worse and now "
            "they have no heat at all and I'm driving over there tomorrow to have a look.")
    got = clean(said)
    assert got.count(". ") >= 1 and got.lower().replace(".", "") == said.lower().replace(".", "")
    for good in [
        "On Monday we set up the network first and then the phones, and because the cables were too short we had to drive back to the shop "
        "to get longer ones before the people in the office came back from their lunch.",
        "The contract runs until the end of the year, and it renews automatically unless one of us cancels it at least three months "
        "before that, and I would like to talk about the price before we let that happen.",
    ]:
        assert clean(good) == good


@pytest.mark.parametrize("said, wanted", [
    ("First, open the hood. Next, find the dipstick. Finally, wipe it clean.", "1. Open the hood\n2. Find the dipstick\n3. Wipe it clean"),
    ("To reset the alarm, first enter your code. Next, press the button twice. Last, close the panel.",
     "To reset the alarm:\n1. Enter your code\n2. Press the button twice\n3. Close the panel"),
    ("First, sand the edges, next, wipe off the dust, and finally, let it dry.", "1. Sand the edges\n2. Wipe off the dust\n3. Let it dry"),
    ("My priorities are first, finish the report, second, call the bank, and third, clean the office.",
     "My priorities are:\n1. Finish the report\n2. Call the bank\n3. Clean the office"),
    ("How to make tea step one boil the water step two warm the pot step three add the leaves",
     "How to make tea:\n1. Boil the water\n2. Warm the pot\n3. Add the leaves"),
    ("Items for the agenda one, parking, two, holiday schedule, three, the broken copier.",
     "Items for the agenda:\n1. Parking\n2. Holiday schedule\n3. The broken copier"),
])
def test_steps_told_in_order(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said, wanted", [
    ("Shopping list: lettuce, ketchup, no, mustard, and chips.", "Shopping list:\n- Lettuce\n- Mustard\n- Chips"),
    ("I need to buy screws, wood glue, actually, super glue, and sandpaper.", "I need to buy:\n- Screws\n- Super glue\n- Sandpaper"),
    ("Shopping list. Eggs. Orange juice. Actually, apple juice. Yogurt.", "Shopping list:\n- Eggs\n- Apple juice\n- Yogurt"),
    ("Shopping list: burgers, no onions, and extra cheese.", "Shopping list:\n- Burgers\n- No onions\n- Extra cheese"),
    ("I need to get milk eggs bread and orange juice.", "I need to get:\n- Milk\n- Eggs\n- Bread\n- Orange juice"),
    ("Ingredients 1 can of tomatoes, 2 cloves of garlic, fresh basil, olive oil.",
     "Ingredients:\n- 1 can of tomatoes\n- 2 cloves of garlic\n- Fresh basil\n- Olive oil"),
    ("Things I have to finish today. Send the quote to the customer. Order new tires. Fix the printer.",
     "Things I have to finish today:\n- Send the quote to the customer\n- Order new tires\n- Fix the printer"),
    ("Bring the following documents your license, a recent pay stub, and proof of address.",
     "Bring the following documents:\n- Your license\n- A recent pay stub\n- Proof of address"),
    ("Symptoms since Monday, fever, dry cough, headache, and no appetite.", "Symptoms since Monday:\n- Fever\n- Dry cough\n- Headache\n- No appetite"),
    ("People to invite, Grandma, Aunt Rosa, Ben, and Ben's girlfriend.", "People to invite:\n- Grandma\n- Aunt Rosa\n- Ben\n- Ben's girlfriend"),
    ("Notes for the sitter. Bedtime is at 8. No screens after dinner. Call me if he coughs.",
     "Notes for the sitter:\n- Bedtime is at 8\n- No screens after dinner\n- Call me if he coughs"),
    ("Questions for the doctor, can I drive, when is the next visit, and what does it cost?",
     "Questions for the doctor:\n- Can I drive?\n- When is the next visit?\n- What does it cost?"),
    ("Requirements for the app: it has to work offline, it has to be fast, and it can't cost more than $5.",
     "Requirements for the app:\n- It has to work offline\n- It has to be fast\n- It can't cost more than $5"),
    ("Done today: inventory, register training, and the label printer.", "Done today:\n- Inventory\n- Register training\n- The label printer"),
    ("Order for table 9: two burgers, one without cheese, a salad, and three iced teas.",
     "Order for table 9:\n- Two burgers, one without cheese\n- A salad\n- Three iced teas"),
    ("Shopping list: carrots, celery, no wait, not celery, leeks, and rice.", "Shopping list:\n- Carrots\n- Leeks\n- Rice"),
    ("Goals for this week: finish the report, go to the gym twice, no, three times, and call Grandpa.",
     "Goals for this week:\n- Finish the report\n- Go to the gym twice, no, three times\n- Call Grandpa"),
    ("To do before the trip: stop the mail, ask Linda to feed the cat, empty the fridge, charge the camera.",
     "To do before the trip:\n- Stop the mail\n- Ask Linda to feed the cat\n- Empty the fridge\n- Charge the camera"),
    ("Colors we picked, navy for the door, gray for the siding, and white for the trim.",
     "Colors we picked:\n- Navy for the door\n- Gray for the siding\n- White for the trim"),
    ("Camping gear. Tent. Sleeping bags. Lantern. Bug spray. Matches.", "Camping gear:\n- Tent\n- Sleeping bags\n- Lantern\n- Bug spray\n- Matches"),
    ("Questions for the landlord. Bullet point is the heating included? Bullet point can we paint the walls?",
     "Questions for the landlord:\n- Is the heating included?\n- Can we paint the walls?"),
    ("Here is what I still need from you dash signed lease dash proof of income dash copy of your ID",
     "Here is what I still need from you:\n- Signed lease\n- Proof of income\n- Copy of your ID"),
    ("Pros dash quiet street dash big garden dash low rent. Cons dash long commute dash no garage dash old windows.",
     "Pros:\n- Quiet street\n- Big garden\n- Low rent\n\nCons:\n- Long commute\n- No garage\n- Old windows"),
    ("Inventory next item cordless drill next item angle grinder next item shop vacuum",
     "Inventory:\n- Cordless drill\n- Angle grinder\n- Shop vacuum"),
    ("Symptoms headache fever nausea dizziness", "Symptoms:\n- Headache\n- Fever\n- Nausea\n- Dizziness"),
    ("Hardware store, sandpaper, masking tape, primer, two paint rollers.",
     "Hardware store:\n- Sandpaper\n- Masking tape\n- Primer\n- Two paint rollers"),
    ("Toiletries. Toothbrush, toothpaste, shampoo, razor, and deodorant.",
     "Toiletries:\n- Toothbrush\n- Toothpaste\n- Shampoo\n- Razor\n- Deodorant"),
    ("Call notes: The client likes the new logo. They want a quote by Friday. Parking is still a problem.",
     "Call notes:\n- The client likes the new logo\n- They want a quote by Friday\n- Parking is still a problem"),
    ("Vet visit. Ask about the limp. Get the rabies shot. Refill the flea medicine.",
     "Vet visit:\n- Ask about the limp\n- Get the rabies shot\n- Refill the flea medicine"),
    ("Please bring the following, your ID, proof of address, and a recent pay stub.",
     "Please bring the following:\n- Your ID\n- Proof of address\n- A recent pay stub"),
    ("Shopping list: tomatoes, onions, no wait, we have onions, garlic, and basil.", "Shopping list:\n- Tomatoes\n- Garlic\n- Basil"),
    ("Things to bring to the potluck paper plates, a cooler, folding chairs and the big speaker.",
     "Things to bring to the potluck:\n- Paper plates\n- A cooler\n- Folding chairs\n- The big speaker"),
    ("Questions for the doctor: number one, can I stop the tablets, number two, when is the next test, number three, is swimming okay?",
     "Questions for the doctor:\n1. Can I stop the tablets?\n2. When is the next test?\n3. Is swimming okay?"),
    ("Site visit notes: fence is down on the north side, two lights are out in the stairwell, the dock needs sweeping.",
     "Site visit notes:\n- Fence is down on the north side\n- Two lights are out in the stairwell\n- The dock needs sweeping"),
    ("Findings: dash cracked tile in the lobby dash blocked exit.", "Findings:\n- Cracked tile in the lobby\n- Blocked exit"),
    ("Dash call the bank. Dash renew the passport.", "- Call the bank\n- Renew the passport"),
    ("Today's wins, dash, two new clients, dash, the website is live, dash, nobody quit.",
     "Today's wins:\n- Two new clients\n- The website is live\n- Nobody quit"),
    ("Item one, a bag of mulch. Item two, a garden hose.", "1. A bag of mulch\n2. A garden hose"),
    ("Reasons to switch: number one lower fees number two better support number three no contract.",
     "Reasons to switch:\n1. Lower fees\n2. Better support\n3. No contract"),
    ("Logo choices: A the blue wave, B the red anchor, C the plain text.", "Logo choices:\nA. The blue wave\nB. The red anchor\nC. The plain text"),
    ("Wedding tasks, next item, book the band, next item, order the flowers, next item, mail the invitations.",
     "Wedding tasks:\n- Book the band\n- Order the flowers\n- Mail the invitations"),
    ("Workout plan: bullet ten push-ups, bullet twenty squats, bullet one minute of planking.",
     "Workout plan:\n- Ten push-ups\n- Twenty squats\n- One minute of planking"),
    ("Camera bag tripod lens cloth spare battery memory cards", "Camera bag:\n- Tripod\n- Lens cloth\n- Spare battery\n- Memory cards"),
    ("Thanks for the help. Packing list: two sweaters, no, three sweaters, a scarf, and gloves.",
     "Thanks for the help.\n\nPacking list:\n- Three sweaters\n- A scarf\n- Gloves"),
    ("Before we leave: turn off the heat, water the plants, and lock the door.",
     "Before we leave:\n- Turn off the heat\n- Water the plants\n- Lock the door"),
    ("Questions for the landlord: Is heat included? Can we paint the walls? Who handles the snow?",
     "Questions for the landlord:\n- Is heat included?\n- Can we paint the walls?\n- Who handles the snow?"),
    ("Farm stand list corn tomatoes peppers and squash", "Farm stand list:\n- Corn\n- Tomatoes\n- Peppers\n- Squash"),
    ("Tools for tomorrow: the tile saw, two buckets, grout, and knee pads.",
     "Tools for tomorrow:\n- The tile saw\n- Two buckets\n- Grout\n- Knee pads"),
])
def test_lists_as_people_say_them(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said", [
    "First we eat, then we talk, and finally we decide.",
    "First, he lost his keys. Then, he missed the bus. Finally, he fell asleep at his desk.",
    "First, thank you all for being here. Next, a few words about parking. Finally, lunch is at noon.",
    "First, wash your hands, then sit down.",
    "One, I am tired, two, I am hungry, three, it is late.",
    "The tool rewrites the message along with the following spoken text, ensuring cleaner sentences, fewer fillers, and better flow.",
    "Checking the logs, restarting the server, and clearing the cache, we found the problem.",
    "The steps are wide, giving everyone room, light, and air.",
    "The items are packed, labeled, and shipped the same day.",
    "Priority is given to children, parents, and teachers.",
    "Bullet trains are fast.",
    "Dinner: we eat at six, we leave at seven, and we sleep at ten.",
    "Notes on the kitchen, the bath, and the hall.",
    "The following people, my boss, my wife, and my dog, know the truth.",
    "Quick note: the store is closed. Come back tomorrow. We open at 9.",
    "Great job. Keep the change. Take the day off. Enjoy the sun.",
    "Fresh bread, butter, jam, cheese, and coffee were on the table.",
    "Milk, eggs, bread, butter, and jam.",
    "The kitchen, bathroom, and hallway are painted.",
    "Red blue green and yellow lights flashed.",
    "The next item, a lamp, sold for $40. The next item was a chair.",
    "Item one is broken, item two is missing, and item three is fine.",
    "We are number one in sales, number two in service, and number three in price.",
    "Vitamin A helps the eyes, B helps the nerves, and C helps the skin.",
    "The room - the small one - is free.",
    "Rooms to rent, houses to buy, and land to build on.",
    "Old house. Big yard. Quiet street. Nice neighbors. We love it.",
    "To do this well, call the bank, pay the rent, and rest.",
    "One more thing: bring your badge, your laptop, and a coat.",
    "It comes down to this: we stay, we go, or we wait.",
    "How it works: it sorts ten blocks using insertion sort, selection sort and quicksort.",
    "Note on older versions: in particular, it may not work there, or only slowly.",
    "Kids: they grow, they learn, and they leave.",
    "Tickets for Monday, Tuesday, Wednesday, and Thursday sold out.",
    "The flag has three colors: red, white, and blue.",
    "My verdict: good, cheap, and useful.",
    "The shopping list app, the calendar, and the notes are all free.",
    "Prices for gas, food, rent, and water went up last year.",
    "Children in Ohio, Texas, Maine, and Iowa get free lunch.",
    "Gifts for Mom, Dad, Sue, and Ben are in the closet.",
    "The team needs time, money, people, and luck.",
    "The mailing list shows names, addresses, and phone numbers.",
    "Your to-do list needs work, focus, and time.",
    "The rules. They matter. We follow them. Always.",
    "Good questions. I will ask him. He knows the answer. Give me a day.",
    "Things we said in anger. Words we regret. A long silence.",
    "Please be quiet, patient, and polite.",
    "I like coffee, no milk, two sugars.",
])
def test_no_list_where_none_was_said(said):
    assert clean(said) == said


@pytest.mark.parametrize("said, wanted", [
    ("Forward it to marketing, actually, wait, forward it to sales.", "Forward it to sales."),
    ("Send the contract today, oh wait, send it tomorrow.", "Send the contract tomorrow."),
    ("Ask him to come at 5, or actually, ask him to come at 6.", "Ask him to come at 6."),
    ("Move the couch to the left, I mean to the right side of the room.", "Move the couch to the right side of the room."),
    ("Park behind the church, wait, in front of the church.", "Park in front of the church."),
    ("Meet us at gate 12, no, gate 14.", "Meet us at gate 14."),
    ("Can you close the, sorry, open the back window?", "Can you open the back window?"),
    ("Put the ladder in the shed. Actually, put it in the garage.", "Put the ladder in the garage."),
    ("The gate is B12, make that B14.", "The gate is B14."),
    ("The test is on chapters 4 and 5, actually 4 through 6.", "The test is on chapters 4 through 6."),
    ("I finished reading, I mean grading, all the essays.", "I finished grading all the essays."),
    ("My aunt, sorry, my cousin is watching the baby.", "My cousin is watching the baby."),
    ("I'll take the chicken soup, actually, the lentil soup.", "I'll take the lentil soup."),
    ("The pressure was high, I mean low, so we called.", "The pressure was low, so we called."),
    ("It needs new brakes, I mean new tires, before the trip.", "It needs new tires, before the trip."),
    ("The deadline is Friday. No, sorry, the deadline is Monday.", "The deadline is Monday."),
    ("Email the client, wait no, call the client before lunch.", "Call the client before lunch."),
    ("Invite the Millers and the Changs, wait, not the Changs, the Chungs.", "Invite the Millers and the Chungs."),
    ("Buy apples, no, oranges.", "Buy oranges."),
    ("Can you send it on Monday? Wait, Tuesday.", "Can you send it on Tuesday?"),
])
def test_corrections(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said", [
    "Is it on Monday? No, Tuesday.",
    "I asked for help, no, begged.",
    "Open the door. Actually, open it slowly.",
    "He is not in the kitchen, no, in the garden.",
    "Our guests arrive at noon, actually closer to one.",
    "We could stay, or actually, you decide.",
    "We had to wait, send the kids to school, and then come back.",
    "Give the dog half a pill, wait, give him a whole one.",
])
def test_unclear_corrections_stay(said):
    assert clean(said) == said


@pytest.mark.parametrize("said, wanted", [
    ("My email is sarah dot miller at example dot com.", "My email is sarah.miller@example.com."),
    ("Send it to info at riverside dash dental dot org.", "Send it to info@riverside-dental.org."),
    ("The script is called clean underscore up underscore logs dot py.", "The script is called clean_up_logs.py."),
    ("It is at docs dot example dot com slash getting dash started.", "It is at docs.example.com/getting-started."),
    ("The image is logo dash dark dash 2 dot png.", "The image is logo-dark-2.png."),
    ("Create a branch called fix dash header dash overlap.", "Create a branch called fix-header-overlap."),
    ("The bug is in src slash components slash button dot tsx.", "The bug is in src/components/button.tsx."),
    ("The log is in slash var slash log slash error dot log.", "The log is in /var/log/error.log."),
    ("Write to me at example dot com.", "Write to me at example.com."),
])
def test_addresses_and_file_names(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said", [
    "The patient's colon looked fine.",
    "The dot com bubble burst.",
    "He works at a dot com company.",
    "Put a dot on the map.",
    "Sales at example.com went up.",
    "The mail server at example.com is down.",
])
def test_symbol_words_that_are_words(said):
    assert clean(said) == said


@pytest.mark.parametrize("end, lines", [
    ("Best regards, Thomas Reed, Property Management Team.", "Best regards,\nThomas Reed\nProperty Management Team"),
    ("Kind regards, Melissa Hart, 555-0142.", "Kind regards,\nMelissa Hart\n555-0142"),
    ("Sincerely, Diane Webb, 88 Lake Drive, Dayton, Ohio.", "Sincerely,\nDiane Webb\n88 Lake Drive\nDayton, Ohio"),
    ("Thanks, Ravi from the lab team.", "Thanks,\nRavi from the lab team"),
    ("Warm regards, Mrs. Carter and the third grade.", "Warm regards,\nMrs. Carter and the third grade"),
    ("Regards, facilities.", "Regards,\nFacilities"),
    ("Thanks, Olivia, IT support.", "Thanks,\nOlivia\nIT support"),
])
def test_sign_offs_with_an_addition(end, lines):
    assert clean("Dear Greg, the delivery will be late. I am sorry about that. " + end) == \
        "Dear Greg,\n\nThe delivery will be late. I am sorry about that.\n\n" + lines


def test_a_sentence_after_thanks_is_no_sign_off():
    said = "Hi Sam, I got the parts you sent yesterday. Thanks, Tom. Great job."
    assert clean(said) == said


@pytest.mark.parametrize("said, wanted", [
    ("Hey guys, movie night is at my place on Saturday. Bring snacks. See you, Jonas.",
     "Hey guys,\n\nMovie night is at my place on Saturday. Bring snacks.\n\nSee you,\nJonas"),
    ("Hi Mom, the kids loved the cookies. We ate them all. Hugs, Nina and the boys.",
     "Hi Mom,\n\nThe kids loved the cookies. We ate them all.\n\nHugs,\nNina and the boys"),
    ("Hello neighbors, the water will be off until noon. Thank you, the tenants of number nine.",
     "Hello neighbors,\n\nThe water will be off until noon.\n\nThank you,\nThe tenants of number nine"),
    ("Hello Ines, the keys are under the flowerpot. Help yourself to the fridge. Enjoy your stay, Marta and Luis.",
     "Hello Ines,\n\nThe keys are under the flowerpot. Help yourself to the fridge.\n\nEnjoy your stay,\nMarta and Luis"),
    ("Dear neighbors in building C, our cat is missing since Sunday. Thank you for your help, the Novak family, 555-0134.",
     "Dear neighbors in building C,\n\nOur cat is missing since Sunday.\n\nThank you for your help,\nThe Novak family\n555-0134"),
    ("Hey team great job on the inventory. Pizza is on me. Cheers Big Al.",
     "Hey team,\n\nGreat job on the inventory. Pizza is on me.\n\nCheers,\nBig Al"),
    ("Hi Sam, the package came today. Best, Tom and Lisa, 14 Birch Lane, Dayton, Ohio 45402.",
     "Hi Sam,\n\nThe package came today.\n\nBest,\nTom and Lisa\n14 Birch Lane\nDayton, Ohio 45402"),
    ("Morning everyone, the coffee machine is fixed. Enjoy. Cheers, Pam from the front desk.",
     "Morning everyone,\n\nThe coffee machine is fixed. Enjoy.\n\nCheers,\nPam from the front desk"),
    ("Hey Jordan, the game got moved to Friday. See you there. Cheers, Ben.",
     "Hey Jordan,\n\nThe game got moved to Friday. See you there.\n\nCheers,\nBen"),
])
def test_informal_mails(said, wanted):
    assert clean(said) == wanted


@pytest.mark.parametrize("said", [
    "Hi Tom can you send me the file? I need it today.",
    "Hey Tom, the meeting is moved to 3 today. See you there, Tom.",
    "Hi Ben, thanks, the parts work well. Thank you, the kids love it.",
    "Hey team, thanks for the great work on this. Later, we can celebrate.",
    "Hi Paul, your friend Tom called this morning about the car. Your brother, Tim, knows more.",
    "Morning, the coffee machine is fixed.",
    "Until then, Mary had never seen snow.",
])
def test_messages_that_are_no_mails(said):
    assert clean(said) == said


@pytest.mark.parametrize("text", [
    "Vitamin A, vitamin B and vitamin C are in there.", "Exit A, exit B or exit C will do.", "Server A, server B are down.",
    "Her car, his car and my car are blue.", "Number one is my favorite and number two is a close second.",
    "Number one was sold and number two was not.", "Number one won, number two lost."])
def test_a_series_with_letters_owners_or_numbers_stays_whole(text):
    cfg = copy.deepcopy(DEFAULTS["cleanup"])
    assert cleanup.finish(cleanup.clean(text, cfg, arrange=False).text, cfg)[0] == text


@pytest.mark.parametrize("text", [
    "Either a file is found, or no file is found.", "Beautiful is better than ugly. ... 3.",
    "Answering questions, helping others, and improving the manuals are always welcome."])
def test_written_sentences_stay(text):
    cfg = copy.deepcopy(DEFAULTS["cleanup"])
    assert cleanup.finish(cleanup.clean(text, cfg, arrange=False).text, cfg)[0].split()[:4] == text.split()[:4]
    assert "\n" not in cleanup.finish(text, cfg)[0]
