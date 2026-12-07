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

[`map/`](./map) builds **Gizmo**, an NPC you talk to inside a Creative map. It needs no scripts, console, or internet: its brain is Triggers, Properties, channels and block code.

**Try it first:** open [`map/preview.html`](./map/preview.html) in a browser (download it, then double-click). It runs the exact devices and block code from the build sheet.

### How it works inside the map

Gimkit block code has no loops, no text-splitting blocks, whole numbers only, and about 75 blocks per program. Players also can't type. So Gizmo is built like this:

1. **Players talk with word tiles.** Each tile is a visible Trigger (HI, HOW, MAKE, DOOR, JOKE…). Walking onto one adds the word to the sentence on a Text screen. SEND asks Gizmo, CLEAR wipes the sentence.
2. **A tiny neural network works out what you mean.** Each tile's block code adds its trained weights to 21 intent scores (Number properties). Together they form a one-layer network, with the biases as property defaults. The **Think** triggers pick the highest score, without loops: a chain of `if score > best` blocks split across three Triggers.
3. **A phrase model writes the reply.** **Route** broadcasts to the winning intent's **Say** trigger. That trigger builds a reply from slots, picking each piece with `random integer` and joining it with `create text with`. That gives each topic dozens of different replies. Then it broadcasts `speak` (the speech Text device shows it) and `reset`.

```
tile → said     SEND → think → think-2 → think-3 → route → say-<topic> → speak + reset
```

### Build it

[`map/BUILD.md`](./map/BUILD.md) lists every property, device, channel and block, in build order. In total: 25 properties and 58 block programs (24 word tiles, SEND, CLEAR, 2 screens, 30 brain Triggers), and none is over 66 blocks. Add a Lifecycle device that broadcasts `reset` at game start.

### Change what Gizmo knows

Edit [`map/spec.py`](./map/spec.py) to change tile words, topics, training sentences and reply phrases, then:

```bash
pip install numpy
python3 map/compile.py
```

This retrains the network, checks every program against the block limit (splitting long ones), and simulates the map. It then rewrites `BUILD.md` and `preview.html`.

### Not checked in a live map yet

This hasn't been built in a real map. The block names and devices come from Gimkit Creative's block set: `Set/Get Property`, `Set/Get variable`, `Random integer from a to b`, `Compare`, `if/else`, `Create text with`, `Broadcast Message On Channel`, and `Set Text` on a Text device. Things to watch:
- **Memory:** 58 programs is a lot. Trim tiles or topics in `spec.py` if the map's memory runs out.
- **Text length:** Text devices may cut off long lines.
- **Shared sentence:** properties are global, so one player talks at a time.

## License

MIT. See [LICENSE](./LICENSE).
