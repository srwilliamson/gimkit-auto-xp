# Gimkit Don't Look Down console helper

A copy-paste script for **solo Don't Look Down**. No Playwright, no extension.

Paste it on the **lobby Start game screen**. It clicks Start, then answers questions for 59 minutes.

Do **not** paste on `/kits`. Play Live opens a new page and kills the script.

## 1. Set up the game yourself

1. Sign into Gimkit
2. Open your kit → **Play Live** → **Don't Look Down**
3. Set **Game Duration to 59 minutes** (Gimkit's max; 60 gets rejected)
4. Continue until you are on the **lobby** with a **Start game** button

Leave the console closed until this screen. Duration and mode have to be done before you paste.

## 2. Open the console on that lobby

Stay on the Start game screen.

- Windows: `F12` or `Ctrl+Shift+J`
- Mac: `Cmd+Option+J`

## 3. Paste and run

1. Open [`gimkit.js`](./gimkit.js) on GitHub
2. Click **Raw**, Select All, Copy
3. Click the console, paste, Enter

You should see `[gimkit] lobby — clicking Start game`, then `[gimkit] in game`.

Stop with `window.__gkh.stop()` or by refreshing.

If you already started and you see Height / **Answer Questions**, you can paste there too. It skips Start and just auto-plays.

## What it does from the lobby

1. Clicks **Start game**
2. Starts the 59-minute timer only after Height / Answer Questions is up
3. Every ~1.5s: open **Answer Questions**, pick the correct choice from sniffed `isCorrect` / "This is Correct" / page scripts, click it, then click **Continue** so it does not get stuck on feedback

It does not count a click as success until answer tiles actually show up.

## Questions (exact phrase + 3 wrong)

Gimkit multiple choice is **1 correct answer** and **3 wrong** ones. Copy the **exact phrase** as it appears on the card. Do not paraphrase.

`questions` in `gimkit.js` is empty by default. Fill it in if sniffing misses:

```js
questions: [
  {
    q: "What is 2 + 2?",
    correct: "4",
    wrong: ["3", "5", "22"]
  },
],
```

`q` is the exact question text. `correct` is the exact right tile. `wrong` is the three exact wrong tiles.

If all four tiles on screen match `correct` + the 3 wrong, it clicks `correct`. If the exact question phrase is on screen and the correct tile is there, it clicks that too. Then it still falls back to sniffed `isCorrect`.

## Options (top of `gimkit.js`)

| Option | Default | When to change it |
| --- | --- | --- |
| `questions` | `[]` (empty) | Add `{ q, correct, wrong: [w1, w2, w3] }` with **exact** wording. 1 right, 3 wrong. |
| `sessionMinutes` | `59` | How long to auto-play after the game starts. |
| `actionDelayMs` | `1500` | Raise if clicks get ignored. Lower if it feels slow. |
| `verifyScans` | `2` | How many times the same correct answer must show before it clicks. Raise if it guesses wrong. |

## Troubleshooting

| What you see | What to do |
| --- | --- |
| `you are on kits` | Do not paste there. Finish setup, paste on Start game. |
| `this is still the settings screen` | Set 59 min, Continue, then paste on Start game. |
| `no Start game button` | You are not in the DLD lobby yet. Get to Start game, then paste. |
| `Start game did not stay on this page` | A new tab opened. Paste the script in that tab's console. |
| It opens Answer Questions but never picks | Wait a question or two so network sniff can cache `isCorrect`. |
| Stuck on a checkmark / +Energy screen | It should hit Continue; if not, click Continue once and let it resume. |

## Gizmo: a talking NPC built only from Gimkit Creative devices

[`map/`](./map) builds **Gizmo**, an NPC you talk to inside a Creative map. It uses no scripts, no console and no internet. Its brain is a small neural network stored in Triggers, Properties, channels and block code.

**Try it first:** open [`map/preview.html`](./map/preview.html) in a browser (download it, then double-click). It runs the exact devices and block code that the build scripts make, and shows the topic scores and broadcasts live. Type your name in the box and it will use it.

### What it can do

- **59 word tiles** to talk with: HI, HOW, ARE, YOU, NOT, MAKE, MORE, DOOR, SHOP, TIMER, ENEMY, JOKE, STORY, PET, FOOD, MUSIC, NAME, TRAP, NPC…
- **56 topics**: Creative building help (doors, shops, timers, parkour, quizzes, wires, channels, buttons, barriers, teleporters, triggers, counters, zones, sentries, checkpoints, properties, block code, items, popups, teams, NPCs, traps…) plus small talk, feelings, school, pets, food, music, games, stories, jokes, riddles, fun facts and map ideas
- **Word combinations**: a hidden layer of 6 neurons lets HOW ARE YOU differ from HOW MAKE DOOR, and YOU NOT COOL differ from YOU COOL
- **Memory**: MORE gives another answer on the last topic
- **Your name**: it knows who stepped on SEND (try WHAT IS MY NAME)
- **Lots of answers**: each reply is up to 3 parts picked at random: 452 answer choices, over 1,000 different replies
- **Accuracy**: 99% on its training sentences and 99% on sentences it never saw

### How it works inside the map

Gimkit block code has no loops and no way to split text, works in whole numbers, and allows 75 pieces per program (every block counts, even the text block holding a name). Players also can't type. Memory is what runs out first: each block code costs about 500 of a map's 100,000. So Gizmo packs every program close to 73 pieces:

1. **Word tiles** (visible Triggers): stepping on one adds its trained weights to the 56 topic scores and 6 hidden neurons (Number properties), and adds the word to the "You:" screen.
2. **SEND** starts the brain: 31 programs that hand off over channels. They run the hidden layer (ReLU and weights), pick the highest score, apply MORE, roll dice (`topic × 100 + random 1..n`), and reset the scores.
3. **Answers**: 53 programs all listen on `say`. Each answer is one compare against a dice value, so the order Gimkit runs them in doesn't matter. Then the speech Text shows the three parts.

### Build it with the SDK

Use [gimkit-creative-sdk](https://github.com/srwilliamson/gimkit-creative-sdk) on its `live-test-fixes` branch. `python3 map/compile.py` writes 4 build pages to [`map/build/`](./map/build):

1. `page-01-properties.gkc`: all 86 properties
2. `page-02-brain.gkc`: the hidden brain and answer triggers (put these in a walled-off room)
3. `page-03-player.gkc` and `page-04-player.gkc`: the speech screens, SEND, CLEAR and the word tiles, each with a label under it

For each page: set the editor zoom to 0.3, pan to an **empty** part of the map, run `GKC_CDP_PORT=9222 node src/cli.mjs run <page>` from the SDK folder, and don't pan until it finishes. `gkc check` warns about properties and channels that live on other pages; that's expected. All 4 pages pass with 0 errors.

To test the whole map in the SDK's own simulator first (it ran all 341 distinct test sentences and agreed with the network on every one):

```bash
GKC_SDK=/path/to/gimkit-creative-sdk python3 map/check_sdk.py
```

[`map/BUILD.md`](./map/BUILD.md) has the same build by hand: every property, device, setting, channel and block.

### Teach it more

Everything Gizmo knows is in one plain text file, [`map/gizmo-brain.txt`](./map/gizmo-brain.txt). Its top section explains the format. To add a topic:

```
topic: hobbies
ask: what do you like to do | do you have a hobby
say: I love building maps! | My hobby is counting triggers, {player}.
say: What about you? | (nothing)
```

Players can only use tile words, so make sure your `ask:` sentences use some (add a `tile:` line for a new word). Then run:

```bash
pip install numpy
python3 map/compile.py
```

It retrains the network, checks it on sentences it never saw, packs every program under the piece cap, simulates the map, and rewrites the build pages, `BUILD.md` and `preview.html`. Then it prints the **memory meter**:

```
MEMORY  [#################################.......] 83%   (82,860 of 100,000, estimated)
  room left: about 277 more answer choices, or about 10 new topics with ~26 answers each, or 28 more word tiles
```

Answers are the cheapest thing to add. Topics cost a bit more, since each adds a score property and brain steps. Tiles cost the most, at one program each. It stops at about 83% to leave room for terrain and decorations; fill the rest as you like.

### Checked live, and still unsure

Checked in a live map (SDK live test): the 75-piece cap; broadcasts run first-in first-out; several Triggers on one channel all run; a Trigger's "When triggered" code can read the triggering player's name; `random(1, 232792560)`; negative numbers; Set Text on a channel; 200-character text on a Text device. The remainder block and `not` are hidden in live Gimkit, so Gizmo uses neither.

Still **unsure**:
- **Text over 200 characters**: the longest possible reply is about 169 characters (with a 12-letter name), so this only matters if you add long answers. Keep each `say:` choice short.
- **Memory per piece**: the meter assumes 500 per block code whatever its size. Watch the memory bar while you build.
- **One speaker at a time**: properties are global, so one player talks at a time.
- **Tile spacing**: leave gaps between tiles, because touching a tile says its word.
- Optional: a Lifecycle device that transmits `clear` on Game Start, in case a property default doesn't stick.

## License

MIT. See [LICENSE](./LICENSE).
