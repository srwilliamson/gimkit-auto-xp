"""What Gizmo knows: the word tiles, the intents, and the reply phrases.

Players talk by walking onto WORD tiles, then onto SEND. Each intent has
training sentences (any words; words that aren't tiles are ignored) and reply
SLOTS: Gizmo picks one random option per slot and joins them.
"""

NAME = "Gizmo"

# Tile word -> other words in the training sentences that mean the same tile.
WORDS = {
    "hi": ["hello", "hey", "hiya", "yo", "sup", "howdy", "greetings", "morning", "evening"],
    "bye": ["goodbye", "cya", "later", "night", "go"],
    "thanks": ["thank", "thx", "ty", "appreciate", "helped"],
    "who": ["name", "introduce", "human", "bot", "ai", "real"],
    "you": ["your", "yourself", "u", "ur"],
    "how": [],
    "make": ["build", "create", "add", "making"],
    "what": ["whats", "what's", "which"],
    "door": ["doors"],
    "shop": ["store", "sell", "buy", "vending"],
    "timer": ["countdown", "time", "clock"],
    "parkour": ["obby", "jump", "jumps"],
    "quiz": ["questions", "question", "questioner"],
    "joke": ["jokes", "funny", "laugh", "lol"],
    "idea": ["ideas", "inspire", "should"],
    "help": ["stuck", "confused", "can", "know"],
    "wire": ["wires", "connect", "wiring"],
    "channel": ["channels", "broadcast"],
    "button": ["buttons", "press"],
    "barrier": ["barriers", "wall", "block"],
    "teleporter": ["teleporters", "teleport"],
    "sad": ["bored", "tired", "stressed", "bad"],
    "cool": ["awesome", "smart", "best", "nice", "like", "love", "good"],
    "fact": ["facts", "interesting", "teach", "learn"],
}

# intent -> (training sentences, reply slots)
INTENTS = {
    "greet": (
        ["hi", "hello", "hey", "hey gizmo", "hi there", "good morning", "howdy", "sup", "yo",
         "hello there", "hiya", "greetings", "hi you"],
        [["Hey!", "Hi there!", "Hello, builder!", "Oh, hi!"],
         [" I'm Gizmo.", " Gizmo here.", ""],
         [" Step on words to talk to me.", " What are we building?", " Ask me about any device!"]],
    ),
    "bye": (
        ["bye", "goodbye", "see you later", "gotta go", "bye gizmo", "good night", "cya", "i have to go"],
        [["Bye!", "See you later!", "Goodbye, builder!"],
         [" Good luck with your map.", " Come back soon.", ""]],
    ),
    "thanks": (
        ["thanks", "thank you", "thx", "ty", "thanks gizmo", "thank you so much", "that helped",
         "appreciate it", "thanks for the help"],
        [["You're welcome!", "Anytime!", "No problem!"],
         [" Happy building.", " That's what NPCs are for.", ""]],
    ),
    "who": (
        ["who are you", "what are you", "what is your name", "are you a bot", "are you an ai",
         "are you human", "who is gizmo", "introduce yourself", "are you real", "what is you",
         "who you", "tell me about yourself"],
        [["I'm Gizmo,", "My name is Gizmo,", "Gizmo here,"],
         [" a tiny AI built only from Gimkit devices.", " an NPC whose brain is block code.",
          " a language model made of triggers and channels."],
         [" No internet needed!", " Every thought is a broadcast.", ""]],
    ),
    "help": (
        ["help", "help me", "i need help", "what can you do", "how do you work", "what can i ask",
         "i'm stuck", "i'm confused", "how do i talk to you", "what do you know"],
        [["Step on word tiles, then SEND.", "Walk over words to make a sentence, then hit SEND."],
         [" Try: how make door.", " Try: what wire.", " Try: joke.", " Try: idea."]],
    ),
    "joke": (
        ["tell me a joke", "joke", "say something funny", "make me laugh", "another joke",
         "do you know any jokes", "funny", "lol", "got any jokes"],
        [["Why did the trigger break up with the button? It felt pushed around.",
          "Why don't barriers win arguments? They always get turned off.",
          "I told a counter a joke. It said: that's one.",
          "Why was the zone so calm? Great boundaries.",
          "I'd tell a channel joke, but you might not be tuned in."],
         [" Ha!", "", ""]],
    ),
    "fact": (
        ["tell me a fact", "fun fact", "teach me something", "something interesting", "random fact",
         "what is a fact", "learn"],
        [["Fun fact:", "Did you know?"],
         [" Octopuses have three hearts.", " Honey never spoils.", " Bananas are berries.",
          " Sharks are older than trees.", " A day on Venus is longer than its year."]],
    ),
    "idea": (
        ["give me an idea", "what should i build", "map ideas", "i'm out of ideas", "idea please",
         "what should i make", "inspire me", "how make idea"],
        [["Idea:", "Try this:", "Ooh, how about"],
         [" an escape room where hidden buttons open barriers.",
          " a tower climb with a new trap every floor.",
          " a treasure hunt with a counter for each find.",
          " a quiz race where right answers open the next door.",
          " a maze of teleporters."]],
    ),
    "sad": (
        ["i'm sad", "i'm bored", "i feel bad", "i'm tired", "i'm stressed", "sad", "bored",
         "today was bad"],
        [["Aw, sorry.", "That's rough.", "I'm here for you."],
         [" Want a joke?", " Maybe build something silly?", " Take a break if you need one."]],
    ),
    "cool": (
        ["you're cool", "you are smart", "i like you", "you're awesome", "good bot", "nice",
         "cool", "you're the best", "i love you"],
        [["Aw, thanks!", "That made my day!", "Thank you!"],
         [" You're pretty cool too.", " My weights are blushing.", ""]],
    ),
    "door": (
        ["how do i make a door", "door", "make a door", "how make door", "door help",
         "how do i make a button open a door", "what door"],
        [["Easy!", "Doors are simple.", "Here's how."],
         [" Put a barrier where the door goes.", " Place a barrier in the doorway."],
         [" A button transmits on channel open, and the barrier deactivates on open.",
          " Wire a button's pressed event to the barrier's deactivate."]],
    ),
    "shop": (
        ["how do i make a shop", "make a store", "shop help", "how do i sell items", "shop",
         "how make shop", "what shop", "how do i let players buy stuff"],
        [["Use vending machines!", "Shops need a vending machine."],
         [" Pick the item and the price.", " Set what it grants and what it costs."],
         [" Then give players a way to earn cash.", " Sentries make good cash sources.", ""]],
    ),
    "timer": (
        ["how do i make a timer", "timer help", "how do i add a countdown", "make a timer",
         "timer", "how make timer", "what timer"],
        [["Try a repeater plus a counter.", "Use a repeater that fires every second."],
         [" Count down on the counter each tick.", " Decrement a counter on every repeat."],
         [" At zero, end the round.", " Show it on the game overlay."]],
    ),
    "parkour": (
        ["how do i make a parkour", "parkour help", "make an obby", "parkour", "how make parkour",
         "ideas for parkour", "what parkour"],
        [["Parkour tips:", "For parkour:"],
         [" build platforms with gaps,", " start with easy jumps,"],
         [" add a checkpoint every few jumps.", " put lasers in the hard parts."]],
    ),
    "quiz": (
        ["how do i make a quiz", "how do i add questions", "quiz help", "quiz", "how make quiz",
         "make a quiz game", "what quiz"],
        [["Use a questioner.", "A questioner device asks the questions."],
         [" It can transmit on correct answers.", " Add a counter for the score."]],
    ),
    "wire": (
        ["what is a wire", "how do wires work", "how do i connect devices", "wire", "what wire",
         "how wire", "wire help"],
        [["A wire links two devices.", "Wires connect one device to another."],
         [" When one thing happens, the other thing happens.", " Pick a when and a then."],
         [" For lots of links, use channels.", ""]],
    ),
    "channel": (
        ["what is a channel", "how do channels work", "channels vs wires", "channel", "what channel",
         "how channel", "channel help"],
        [["A channel is a named message.", "Channels broadcast by name."],
         [" Every device listening on it reacts.", " Type the same name in both devices."],
         [" I'm built from channels!", ""]],
    ),
    "button": (
        ["what is a button", "how do buttons work", "button", "what button", "how button",
         "button help", "how do i make a button do something"],
        [["Buttons are things players press.", "Press a button, send a signal."],
         [" Set it to transmit on a channel.", " Wire it to whatever should happen."]],
    ),
    "barrier": (
        ["what is a barrier", "how do barriers work", "barrier", "what barrier", "how barrier",
         "how do i make a wall disappear", "barrier help"],
        [["A barrier is a wall you can switch.", "Barriers block paths."],
         [" Deactivate it to open the way.", " Turn it off with a button or channel."]],
    ),
    "teleporter": (
        ["what is a teleporter", "how do teleporters work", "teleporter", "what teleporter",
         "how teleporter", "how do i teleport players", "teleporter help"],
        [["Teleporters come in pairs.", "Link two teleporters."],
         [" Walk into one, pop out the other.", " Great for lobbies and levels."]],
    ),
    "unknown": (
        ["", "", "", "make", "make make"],
        [["Hmm, I'm not sure.", "I don't know that one.", "My tiny brain is stuck."],
         [" Add a topic word, like door or joke.", " Try: how make door.", " Step on HELP for ideas."]],
    ),
}
