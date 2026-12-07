"""Compile Gizmo into Gimkit Creative devices and block code.

    python3 map/compile.py

1. Trains a tiny neural network (bag of tile words -> intent) on map/spec.py
   and rounds its weights to whole numbers, because Gimkit Number properties
   only hold whole numbers.
2. Turns the network and the reply phrases into devices: one Trigger per word
   tile, Triggers that pick the winning intent, and Triggers that write the reply.
   Gimkit has no loop blocks, so every step hands off to the next by
   broadcasting on a channel.
3. Checks each block program against the ~75 block limit, splitting long ones
   across several Triggers.
4. Runs the whole map in a simulator and writes:
     map/out/gizmo.json        the devices as data (the browser preview reads this)
     map/BUILD.md              step-by-step build sheet with every block
     map/out/transcript.txt    simulated conversations
     map/preview.html          a playable browser preview running those exact devices
"""

import json
import os
import random
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import spec  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
BLOCK_LIMIT = 75          # Gimkit's cap per block program
BLOCK_BUDGET = 66         # what we allow ourselves, to leave headroom under the cap
MAX_WEIGHT = 9            # weights become whole numbers in -9..9

TILES = list(spec.WORDS)
INTENTS = list(spec.INTENTS)
SYN = {}
for tile, alts in spec.WORDS.items():
    SYN[tile] = tile
    for a in alts:
        SYN[a] = tile


def features(sentence):
    words = re.findall(r"[a-z']+", sentence.lower())
    x = np.zeros(len(TILES))
    for w in words:
        for cand in (w, w.rstrip("s"), w.replace("'", "")):
            if cand in SYN:
                x[TILES.index(SYN[cand])] = 1
                break
    return x


# ------------------------------------------------------------------ training
def train(seed=0):
    rng = np.random.default_rng(seed)
    X, Y = [], []
    for k, (sents, _) in enumerate(spec.INTENTS.values()):
        for s in sents:
            X.append(features(s))
            Y.append(k)
    X, Y = np.array(X), np.array(Y)
    V, K = X.shape[1], len(INTENTS)
    W = rng.normal(0, 0.01, (V, K))
    b = np.zeros(K)
    onehot = np.eye(K)[Y]
    lr, l1 = 0.5, 0.002
    for _ in range(4000):
        z = X @ W + b
        p = np.exp(z - z.max(1, keepdims=True))
        p /= p.sum(1, keepdims=True)
        g = (p - onehot) / len(X)
        W -= lr * (X.T @ g)
        b -= lr * g.sum(0)
        W = np.sign(W) * np.maximum(np.abs(W) - lr * l1, 0)  # L1 keeps the weights sparse
    scale = MAX_WEIGHT / max(np.abs(W).max(), np.abs(b - b.min()).max())
    Wq = np.round(W * scale).astype(int)
    bq = np.round((b - b.min()) * scale).astype(int)   # shift so every bias is >= 0
    return X, Y, Wq, bq


def int_predict(x, Wq, bq):
    s = bq + x.astype(int) @ Wq
    best, idx = s[0], 0
    for k in range(1, len(s)):        # same strict ">" scan as the Think triggers
        if s[k] > best:
            best, idx = s[k], k
    return idx


# ------------------------------------------------------------------ IR helpers
# statements: ["setp", prop, expr] ["setv", var, expr] ["if", cond, [then]] ["ifchain", [[cond, [body]], ...]]
#             ["bc", channel] ["settext", expr]
# expressions: ["num", n] ["txt", s] ["getp", prop] ["getv", var] ["join", [e, ...]]
#              ["ar", op, a, b] ["cmp", op, a, b] ["rand", a, b]
def num(n): return ["num", int(n)]
def txt(s): return ["txt", s]
def getp(p): return ["getp", p]
def setp(p, e): return ["setp", p, e]
def bc(ch): return ["bc", ch]


def cost(node):
    """Rough Blockly block count: every block and every literal counts as one."""
    if not isinstance(node, list) or not node:
        return 0
    if isinstance(node[0], list):
        return sum(cost(n) for n in node)
    op = node[0]
    if op in ("num", "txt", "getp", "getv", "rand", "bc"):
        return 3 if op == "rand" else (2 if op == "bc" else 1)
    if op == "join":
        return 1 + sum(cost(e) for e in node[1])
    if op in ("ar", "cmp"):
        return 1 + cost(node[2]) + cost(node[3])
    if op in ("setp", "setv"):
        return 1 + cost(node[2])
    if op == "settext":
        return 1 + cost(node[1])
    if op == "if":
        return 1 + cost(node[1]) + sum(cost(s) for s in node[2])
    if op == "ifchain":
        return (1 + sum(cost(c) + sum(cost(s) for s in body) for c, body in node[1])
                + sum(cost(s) for s in node[2]))
    if op == "seq":
        return sum(cost(s) for s in node[1])
    raise ValueError(op)


DEVICES = []


def device(name, kind, event, stmts, role, **settings):
    """Add a device. Long programs get split over extra Triggers chained by channels."""
    chunks, cur = [], []
    for st in stmts:
        if cur and cost(cur) + cost(st) + 2 > BLOCK_BUDGET:
            chunks.append(cur)
            cur = []
        cur.append(st)
    chunks.append(cur)
    for i, chunk in enumerate(chunks):
        nm = name if i == 0 else f"{name} ({i + 1})"
        ev = event if i == 0 else {"on": "channel", "channel": f"{slug(name)}-{i + 1}"}
        if i + 1 < len(chunks):
            chunk = chunk + [bc(f"{slug(name)}-{i + 2}")]
        k = kind if i == 0 else "trigger"
        d = {"name": nm, "kind": k, "role": role if i == 0 else "brain", "event": ev,
             "blocks": chunk, "settings": settings if i == 0 else {}}
        d["cost"] = cost(chunk)
        assert d["cost"] <= BLOCK_LIMIT, (nm, d["cost"])
        DEVICES.append(d)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


# ------------------------------------------------------------------ build map
def build(Wq, bq):
    DEVICES.clear()
    props = [{"name": f"s_{k}", "type": "number", "default": int(bq[i])} for i, k in enumerate(INTENTS)]
    props += [{"name": "best", "type": "number", "default": 0},
              {"name": "idx", "type": "number", "default": 0},
              {"name": "said", "type": "text", "default": ""},
              {"name": "reply", "type": "text", "default": ""}]

    # Word tiles: walking on one adds its weights to every intent score.
    for v, tile in enumerate(TILES):
        stmts = [setp(f"s_{INTENTS[k]}", ["ar", "+", getp(f"s_{INTENTS[k]}"), num(Wq[v, k])])
                 for k in range(len(INTENTS)) if Wq[v, k] != 0]
        stmts += [setp("said", ["join", [getp("said"), txt(" " + tile)]]), bc("said")]
        device(f"Word {tile}", "trigger", {"on": "triggered"}, stmts, "tile", label=tile.upper())

    device("SEND", "trigger", {"on": "triggered"}, [bc("think")], "tile", label="SEND")
    device("CLEAR", "trigger", {"on": "triggered"}, [bc("reset"), bc("said")], "tile", label="CLEAR")

    # Think: argmax over the intent scores (a strict ">" scan, first wins on ties).
    think = [setp("best", getp(f"s_{INTENTS[0]}")), setp("idx", num(0))]
    for k in range(1, len(INTENTS)):
        think.append(["if", ["cmp", ">", getp(f"s_{INTENTS[k]}"), getp("best")],
                      [setp("best", getp(f"s_{INTENTS[k]}")), setp("idx", num(k))]])
    think.append(bc("route"))
    device("Think", "trigger", {"on": "channel", "channel": "think"}, think, "brain")

    # Route: send to the winning intent's writer.
    route = [["if", ["cmp", "=", getp("idx"), num(k)], [bc(f"say-{name}")]]
             for k, name in enumerate(INTENTS)]
    device("Route", "trigger", {"on": "channel", "channel": "route"}, route, "brain")

    # Writers: one random pick per slot, joined into the reply.
    for name, (_, slots) in spec.INTENTS.items():
        stmts = [setp("reply", txt(""))]
        for slot in slots:
            if len(slot) == 1:
                stmts.append(setp("reply", ["join", [getp("reply"), txt(slot[0])]]))
                continue
            # One slot = pick r, set variable t to that option's text, append t.
            # Kept as one "seq" so a split never separates r from its use.
            stmts.append(["seq", [
                ["setv", "r", ["rand", 1, len(slot)]],
                ["ifchain", [[["cmp", "=", ["getv", "r"], num(i + 1)], [["setv", "t", txt(opt)]]]
                             for i, opt in enumerate(slot[:-1])],
                 [["setv", "t", txt(slot[-1])]]],
                setp("reply", ["join", [getp("reply"), ["getv", "t"]]]),
            ]])
        stmts += [bc("speak"), bc("reset")]
        device(f"Say {name}", "trigger", {"on": "channel", "channel": f"say-{name}"}, stmts, "brain")

    # Reset: scores back to their biases, sentence cleared.
    reset = [setp(f"s_{k}", num(bq[i])) for i, k in enumerate(INTENTS)] + [setp("said", txt(""))]
    device("Reset", "trigger", {"on": "channel", "channel": "reset"}, reset, "brain")

    # Screens.
    device("You said", "text", {"on": "channel", "channel": "said"},
           [["settext", ["join", [txt("You:"), getp("said")]]]], "screen", text="You: (walk on words)")
    device("Gizmo speech", "text", {"on": "channel", "channel": "speak"},
           [["settext", ["join", [txt(spec.NAME + ": "), getp("reply")]]]], "screen",
           text=spec.NAME + ": Walk on words, then SEND!")
    return {"name": spec.NAME, "properties": props, "devices": list(DEVICES),
            "tiles": TILES, "intents": INTENTS}


# ------------------------------------------------------------------ simulator
class Sim:
    """Runs the compiled map the way Gimkit would: properties, channels, block code.

    mode="queue": broadcasts run after the current program finishes.
    mode="nested": broadcasts run immediately, inside the current program.
    Gizmo is built to give the same answer either way.
    """

    def __init__(self, m, mode="queue", seed=0):
        self.m, self.mode = m, mode
        self.rng = random.Random(seed)
        self.p = {p["name"]: p["default"] for p in m["properties"]}
        self.text = {d["name"]: d["settings"].get("text", "") for d in m["devices"] if d["kind"] == "text"}
        self.by_channel = {}
        for d in m["devices"]:
            if d["event"]["on"] == "channel":
                self.by_channel.setdefault(d["event"]["channel"], []).append(d)
        self.queue, self.steps = [], 0

    def ev(self, e, v):
        op = e[0]
        if op == "num": return e[1]
        if op == "txt": return e[1]
        if op == "getp": return self.p[e[1]]
        if op == "getv": return v.get(e[1], 0)
        if op == "join": return "".join(str(self.ev(x, v)) for x in e[1])
        if op == "rand": return self.rng.randint(e[1], e[2])
        a, b = self.ev(e[2], v), self.ev(e[3], v)
        if op == "ar":
            return {"+": a + b, "-": a - b, "*": a * b}[e[1]]
        if op == "cmp":
            assert type(a) is type(b), "Compare needs the same types"
            return {">": a > b, "<": a < b, "=": a == b}[e[1]]
        raise ValueError(op)

    def run(self, dev, stmts, v):
        for st in stmts:
            op = st[0]
            if op == "setp":
                val = self.ev(st[2], v)
                kind = next(p["type"] for p in self.m["properties"] if p["name"] == st[1])
                assert (kind == "number") == isinstance(val, int), (st[1], val)
                self.p[st[1]] = val
            elif op == "setv":
                v[st[1]] = self.ev(st[2], v)
            elif op == "if":
                if self.ev(st[1], v):
                    self.run(dev, st[2], v)
            elif op == "ifchain":
                for cond, body in st[1]:
                    if self.ev(cond, v):
                        self.run(dev, body, v)
                        break
                else:
                    self.run(dev, st[2], v)
            elif op == "seq":
                self.run(dev, st[1], v)
            elif op == "bc":
                if self.mode == "nested":
                    self.fire(st[1])
                else:
                    self.queue.append(st[1])
            elif op == "settext":
                self.text[dev["name"]] = self.ev(st[1], v)

    def fire(self, ch):
        self.steps += 1
        assert self.steps < 500, "runaway broadcasts"
        for d in self.by_channel.get(ch, []):
            self.run(d, d["blocks"], {})

    def drain(self):
        while self.queue:
            self.fire(self.queue.pop(0))

    def step_on(self, tile):
        d = next(d for d in self.m["devices"] if d["kind"] == "trigger" and d["event"]["on"] == "triggered"
                 and d["settings"].get("label") == tile.upper())
        self.run(d, d["blocks"], {})
        self.drain()

    def say(self, words):
        self.steps = 0
        for w in words.split():
            self.step_on(w)
        heard = self.text["You said"]
        self.step_on("send")
        return heard, self.text["Gizmo speech"]


# ------------------------------------------------------------------ build sheet
def show_expr(e):
    op = e[0]
    if op == "num": return str(e[1])
    if op == "txt": return json.dumps(e[1])
    if op == "getp": return f"(get property **{e[1]}**)"
    if op == "getv": return f"(get variable **{e[1]}**)"
    if op == "join": return "(create text with " + ", ".join(show_expr(x) for x in e[1]) + ")"
    if op == "rand": return f"(random integer from {e[1]} to {e[2]})"
    if op == "ar": return f"({show_expr(e[2])} {e[1]} {show_expr(e[3])})"
    if op == "cmp": return f"({show_expr(e[2])} {e[1]} {show_expr(e[3])})"
    raise ValueError(op)


def show_stmts(stmts, ind=1):
    out, pad = [], "    " * ind
    for st in stmts:
        op = st[0]
        if op == "setp": out.append(f"{pad}set property **{st[1]}** to {show_expr(st[2])}")
        elif op == "setv": out.append(f"{pad}set variable **{st[1]}** to {show_expr(st[2])}")
        elif op == "bc": out.append(f"{pad}broadcast message on channel `{st[1]}`")
        elif op == "settext": out.append(f"{pad}set text {show_expr(st[1])}")
        elif op == "if":
            out.append(f"{pad}if {show_expr(st[1])} do")
            out += show_stmts(st[2], ind + 1)
        elif op == "ifchain":
            for i, (cond, body) in enumerate(st[1]):
                out.append(f"{pad}{'if' if i == 0 else 'else if'} {show_expr(cond)} do")
                out += show_stmts(body, ind + 1)
            out.append(f"{pad}else")
            out += show_stmts(st[2], ind + 1)
        elif op == "seq":
            out += show_stmts(st[1], ind)
    return out


def event_name(d):
    e = d["event"]
    if e["on"] == "triggered":
        return "When triggered"
    return f"When receiving on channel `{e['channel']}`"


def write_sheet(m, acc, transcript):
    tiles = [d for d in m["devices"] if d["role"] == "tile"]
    brain = [d for d in m["devices"] if d["role"] == "brain"]
    screens = [d for d in m["devices"] if d["role"] == "screen"]
    total = sum(d["cost"] for d in m["devices"])
    L = []
    L.append("# Gizmo build sheet (generated by `map/compile.py`; do not edit by hand)\n")
    L.append(f"{len(m['devices'])} devices with block code, {len(m['properties'])} properties, "
             f"{total} blocks in all, largest program {max(d['cost'] for d in m['devices'])} blocks "
             f"(Gimkit's limit is about {BLOCK_LIMIT}). The intent network gets "
             f"{acc:.0%} of its training sentences right after rounding to whole numbers.\n")
    L.append("Build in this order: properties, screens, brain triggers, then the tiles. "
             "For every Trigger, set **Max Triggers** to unlimited (0) and **Trigger Delay** to 0. "
             "Brain triggers are invisible: put them in a closed room players can't reach. "
             "Tile triggers: turn **Visible In-Game** on, and put a Text device on each one showing its word.\n")
    L.append("Also add a **Lifecycle** device: on *Game Start*, transmit on channel `reset`.\n")

    L.append("## 1. Properties\n")
    L.append("| Name | Type | Scope | Default |\n| --- | --- | --- | --- |")
    for p in m["properties"]:
        d = json.dumps(p["default"]) if p["type"] == "text" else p["default"]
        L.append(f"| `{p['name']}` | {'Number' if p['type'] == 'number' else 'Text'} | Global | {d} |")
    L.append("\nThe `s_...` defaults are the network's biases. The Reset trigger sets them again, "
             "so they still work if the editor drops a default.\n")

    def dev(d, extra=""):
        L.append(f"### {d['name']}  \n*{('Text device' if d['kind'] == 'text' else 'Trigger')}*, "
                 f"{d['cost']} blocks{extra}\n")
        L.append("```text")
        L.append(event_name(d))
        L.extend(re.sub(r"\*\*", "", ln) for ln in show_stmts(d["blocks"]))
        L.append("```\n")

    L.append("## 2. Screens (Text devices near the NPC)\n")
    for d in screens:
        dev(d, f". Starting text: \"{d['settings']['text']}\"")
    L.append("## 3. Brain (hidden Triggers)\n")
    L.append("Each one listens on a channel (Trigger setting *Trigger when receiving on channel*) "
             "and its block code runs on *When receiving on channel*. "
             "Gimkit has no loop blocks, so the steps hand off to each other with broadcasts:\n\n"
             "`SEND` → `think` → `route` → `say-<intent>` → `speak` + `reset`\n")
    for d in brain:
        dev(d)
    L.append("## 4. Tiles (visible Triggers on the floor)\n")
    L.append("Lay them out like a keyboard in front of the NPC. Players walk over words, "
             "then over SEND. CLEAR wipes the sentence.\n")
    for d in tiles:
        dev(d, f". Label: **{d['settings']['label']}**")
    L.append("## 5. Sample conversations (from the simulator)\n")
    L.append("```text\n" + transcript + "```\n")
    with open(os.path.join(HERE, "BUILD.md"), "w") as f:
        f.write("\n".join(L))


# ------------------------------------------------------------------ main
DEMO = ["hi", "who you", "how make door", "what wire", "joke", "idea", "how make shop",
        "what channel", "sad", "cool", "thanks", "how", "teleporter", "how make timer",
        "parkour", "fact", "help", "bye", "door shop", "what button you"]


def main():
    os.makedirs(OUT, exist_ok=True)
    X, Y, Wq, bq = train()
    acc = np.mean([int_predict(x, Wq, bq) == y for x, y in zip(X, Y)])
    wrong = [(s, INTENTS[int_predict(features(s), Wq, bq)], k)
             for k, (ss, _) in spec.INTENTS.items() for s in ss
             if INTENTS[int_predict(features(s), Wq, bq)] != k]
    print(f"intent accuracy after rounding: {acc:.1%}  ({len(wrong)} wrong)")
    for w in wrong:
        print("   ", w)
    m = build(Wq, bq)

    # The simulator must agree with the integer network, in both broadcast orders.
    for mode in ("queue", "nested"):
        for k, (ss, _) in spec.INTENTS.items():
            for s in ss:
                x = features(s)
                words = " ".join(TILES[i] for i in np.flatnonzero(x))
                sim = Sim(m, mode)
                sim.say(words)
                assert INTENTS[sim.p["idx"]] == INTENTS[int_predict(x, Wq, bq)], (mode, s)

    sim = Sim(m, "queue", seed=7)
    lines = []
    for q in DEMO:
        heard, reply = sim.say(q)
        lines.append(f"{heard}\n{reply}\n")
    transcript = "\n".join(lines)
    print(transcript)
    with open(os.path.join(OUT, "transcript.txt"), "w") as f:
        f.write(transcript)
    with open(os.path.join(OUT, "gizmo.json"), "w") as f:
        json.dump(m, f, indent=1)
    write_sheet(m, acc, transcript)
    with open(os.path.join(HERE, "preview_template.html")) as f:
        page = f.read()
    with open(os.path.join(HERE, "preview.html"), "w") as f:
        f.write(page.replace("/*__MAP__*/null", json.dumps(m, separators=(",", ":"))))
    costs = [d["cost"] for d in m["devices"]]
    print(f"{len(m['devices'])} devices, {sum(costs)} blocks, max {max(costs)} per program")


if __name__ == "__main__":
    main()
