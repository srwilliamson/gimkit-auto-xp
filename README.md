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

**Try it first:** open [`map/preview.html`](./map/preview.html) in a browser (download it, then double-click). It runs the exact devices and block code from the build sheet, and shows the topic scores and broadcasts live.

### What it can do

- **47 word tiles** to talk with: HI, HOW, ARE, YOU, NOT, MAKE, MORE, DOOR, SHOP, TIMER, ENEMY, JOKE, IDEA…
- **43 topics**: 21 Creative building topics (doors, shops, timers, parkour, quizzes, wires, channels, triggers, zones, sentries, checkpoints, properties, block code…) plus small talk, feelings, jokes, riddles, fun facts and map ideas
- **Word combinations**: a hidden layer lets HOW ARE YOU differ from HOW MAKE DOOR, and YOU NOT COOL differ from YOU COOL
- **Memory**: MORE gives another answer on the last topic
- **Your name**: it greets the player who stepped on SEND by name
- **Lots of answers**: each reply is up to 3 parts, each picked at random from up to 20 options. That makes hundreds of different replies.

### How it works inside the map

Gimkit block code has no loops and no way to split text, works in whole numbers, and allows about 75 blocks per program. Players also can't type. Memory is what runs out first: each block-code program costs about 500 of a map's 100,000 memory, however many blocks it holds (community figures). So Gizmo packs every program close to 70 blocks:

1. **Word tiles** (visible Triggers): stepping on one adds its trained weights to 43 topic scores and 6 hidden neurons (Number properties), and adds the word to the "You:" screen.
2. **SEND** starts the brain: 14 programs that hand off over channels. They run the hidden layer (ReLU and weights), pick the highest score, apply MORE memory, roll dice, and reset the scores for next time.
3. **Say** programs all listen on one channel. Each answer is guarded by `topic = idx` and `remainder of roll ÷ n = i`, so it doesn't matter which order Gimkit runs them in. Then the speech Text device shows the three parts.

### Build it

[`map/BUILD.md`](./map/BUILD.md) lists every property (with defaults), device, setting, channel and block, in order. It totals 110 block programs and 60 properties, and estimates about 64% of map memory, which leaves room for your terrain. One Lifecycle device broadcasts `clear` at game start.

### Teach it more

Everything Gizmo knows is in one plain text file, [`map/gizmo-brain.txt`](./map/gizmo-brain.txt). Its top section explains the format. To add a topic:

```
topic: pets
ask: do you have a pet | i like dogs | what is your favorite animal
say: I'd love a pet! | Pets are the best, {player}!
say: Maybe a pixel cat. | A dog that guards the spawn pad. | (nothing)
```

Players can only use tile words, so make sure your `ask:` sentences use some (add a `tile:` line for a new word). Then run:

```bash
pip install numpy
python3 map/compile.py
```

It retrains the network and checks it on sentences it never saw. It packs every program under the block cap, simulates the map, and rewrites `BUILD.md` and `preview.html`. Then it prints the **memory meter**:

```
MEMORY  [##########################..............] 64%   (63,800 of 100,000, estimated)
  room left: about 470 more answer choices, or about 21 new topics with ~21 answers each, or 62 more word tiles
```

Answers are the cheapest thing to add (about 8 per program). Topics cost a little more, because they add a score property and brain steps. Tiles cost the most, at one program each. `HIDDEN=0` gives a plain network with no hidden layer, which saves about 6 programs.

### Not tested in a live map yet

The blocks used: Set/Get Property, Random integer, Remainder, arithmetic, Compare, If, Create text with, Triggering player's name, Broadcast message on channel, and Set Text. Things to watch:
- **Memory figures** come from community guides, so watch the memory bar.
- **Reply order**: if replies ever show one turn late, Gimkit is running `speak` before the Say programs finish. Add a Trigger with a short Trigger Delay between them.
- **One speaker at a time**: properties are global, so one player talks at a time.
- **Tile spacing**: leave gaps between tiles, because touching a tile says its word.

## License

MIT. See [LICENSE](./LICENSE).
