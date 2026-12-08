"""Compile Gizmo into Gimkit Creative devices and block code.

    pip install numpy
    python3 map/compile.py            # writes map/BUILD.md, map/preview.html, map/out/*

What it does:
1. Trains a small neural network on map/gizmo-brain.txt: tile words in, topic out.
   score = bias + words·W + relu(words·U + c)·V   (a hidden layer, so word
   combinations like NOT COOL or HOW ARE YOU mean something different from
   their words alone). Weights are rounded to whole numbers, because Gimkit
   Number properties hold whole numbers, then retrained around the rounding.
   Everything it learns comes from map/gizmo-brain.txt.
2. Turns it into devices. Memory, not blocks, is what runs out first: a block
   code program costs about 500 memory however many blocks it holds (community
   figures; the map cap is 100,000). So every program is packed close to
   the ~75 block cap:
     - each word tile's program adds its weights to the score properties
     - SEND starts "the brain": one long list of steps (hidden layer, pick the
       winner, MORE memory, dice rolls, reset) cut into full programs that hand
       off on channels, because Gimkit has no loop blocks
     - "say" programs all listen on one channel and are packed full of
       answers. Each answer is guarded by (topic = idx) and (roll % n = i), so
       it doesn't matter what order Gimkit runs them in.
3. Simulates the whole map, running broadcasts both queued and nested, and
   checks every program against the block cap.
4. Writes the build sheet, a device list (JSON) and a playable preview.
"""

import json
import os
import random
import re
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

HERE = os.path.dirname(os.path.abspath(__file__))
BRAIN_FILE = os.environ.get("BRAIN", os.path.join(HERE, "gizmo-brain.txt"))


class BrainError(Exception):
    pass


def load_brain(path):
    """Read gizmo-brain.txt (format explained at the top of that file)."""
    b = type("Brain", (), {})()
    b.NAME, b.TILES, b.TOPICS, b.TEST, b.DEMO = "Gizmo", {}, {}, [], []
    topic = None
    for n, raw in enumerate(open(path, encoding="utf-8"), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        key, sep, val = line.partition(":")
        key, val = key.strip().lower(), val.strip()
        if not sep:
            raise BrainError(f"line {n}: expected 'key: value', got {line!r}")
        split = lambda v: [x.strip() for x in v.split("|")]
        nothing = lambda x: "" if x.lower() == "(nothing)" else x
        if key == "name":
            b.NAME = val
        elif key == "tile":
            word, _, alts = val.partition("=")
            word = word.strip().lower()
            if not re.fullmatch(r"[a-z']+", word):
                raise BrainError(f"line {n}: a tile must be one word, got {word!r}")
            b.TILES[word] = [a.strip().lower() for a in alts.split(",") if a.strip()]
        elif key == "topic":
            topic = val.lower()
            if not re.fullmatch(r"[a-z0-9_]+", topic):
                raise BrainError(f"line {n}: topic names use letters, numbers and _ only: {val!r}")
            if topic in b.TOPICS:
                raise BrainError(f"line {n}: topic {topic!r} appears twice")
            b.TOPICS[topic] = {"train": [], "say": []}
        elif key in ("ask", "say"):
            if topic is None:
                raise BrainError(f"line {n}: '{key}:' must come after a 'topic:' line")
            if key == "ask":
                b.TOPICS[topic]["train"] += [nothing(x) for x in split(val)]
            else:
                b.TOPICS[topic]["say"].append([nothing(x) for x in split(val)])
        elif key == "test":
            sent, _, want = val.partition("=>")
            b.TEST.append((sent.strip(), want.strip().lower()))
        elif key == "demo":
            b.DEMO += split(val)
        else:
            raise BrainError(f"line {n}: unknown key {key!r} (use name, tile, topic, ask, say, test, demo)")
    for t, v in b.TOPICS.items():
        if not v["train"] or not v["say"]:
            raise BrainError(f"topic {t!r} needs at least one ask: line and one say: line")
        if len(v["say"]) > 3:
            raise BrainError(f"topic {t!r} has {len(v['say'])} say: lines; the most is 3")
        # pieces after the first are joined with a space
        v["say"] = [sl if i == 0 else [(" " + o) if o else "" for o in sl] for i, sl in enumerate(v["say"])]
    for t in ("more", "unknown"):
        if t not in b.TOPICS:
            raise BrainError(f"the brain needs a topic called {t!r}")
    for sent, want in b.TEST:
        if want not in b.TOPICS:
            raise BrainError(f"test {sent!r} expects unknown topic {want!r}")
    return b


try:
    spec = load_brain(BRAIN_FILE)
except BrainError as e:
    sys.exit(f"gizmo-brain.txt problem: {e}")

OUT = os.path.join(HERE, "out")

BLOCK_LIMIT = 75      # Gimkit's hard cap: 75 pieces per block code (more = the edit is silently thrown away)
BLOCK_BUDGET = 73     # packing target, a little under the cap
HIDDEN = int(os.environ.get("HIDDEN", 6))       # hidden neurons (0 = plain linear network)
MAX_V_TERMS = int(os.environ.get("MAX_V_TERMS", 140))   # hidden -> topic connections kept
TILE_TERMS = 11       # weights per word tile (6 pieces each) so a tile fits one program
QMAX = int(os.environ.get("QMAX", 30))   # hidden weights are whole numbers in -QMAX..QMAX
MAX_OPTIONS = 99      # dice code = topic*100 + choice, so a slot can hold up to 99 choices
MAX_SLOTS = 3
STEPS = int(os.environ.get("STEPS", 6000))

# Memory per item (community figures; check the in-game memory bar).
# Memory per item, read from the editor's labels in the live test (2026-12-07).
MEM = {"code": 500, "trigger": 40, "text": 60, "property": 10}
MEM_CAP = 100_000

TILES = list(spec.TILES)
TOPICS = list(spec.TOPICS)
K, V = len(TOPICS), len(TILES)
SYN = {}
for _t, _alts in spec.TILES.items():
    SYN[_t] = _t
    for _a in _alts:
        SYN[_a] = _t


def features(sentence):
    x = np.zeros(V)
    for w in re.findall(r"[a-z']+", sentence.lower()):
        for cand in (w, w.replace("'", ""), w[:-1] if w.endswith("s") else w):
            if cand in SYN:
                x[TILES.index(SYN[cand])] = 1
                break
    return x


def dataset():
    X, Y, S = [], [], []
    for k, t in enumerate(TOPICS):
        for s in spec.TOPICS[t]["train"]:
            X.append(features(s)); Y.append(k); S.append(s)
    return np.array(X), np.array(Y), S


# ------------------------------------------------------------------ training
class Net:
    """score = b + x W + relu(x U + c) V, trained in floats then in whole numbers."""

    def __init__(self, H, seed=0):
        r = np.random.default_rng(seed)
        self.H = H
        self.W = r.normal(0, .1, (V, K)); self.b = np.zeros(K)
        self.U = r.normal(0, .3, (V, H)); self.c = np.zeros(H)
        self.Vw = r.normal(0, .3, (H, K))
        self.mask = {n: np.ones_like(getattr(self, n)) for n in ("W", "U", "Vw")}

    def params(self):
        return ["W", "b", "U", "c", "Vw"]

    def forward(self, X):
        a = X @ self.U + self.c
        h = np.maximum(a, 0)
        return X @ self.W + self.b + h @ self.Vw, a, h

    def fit(self, X, Y, steps=3000, lr=0.03, l1=float(os.environ.get("L1", 1e-3))):
        onehot = np.eye(K)[Y]
        m = {n: 0 for n in self.params()}; v2 = {n: 0 for n in self.params()}
        for t in range(1, steps + 1):
            z, a, h = self.forward(X)
            p = np.exp(z - z.max(1, keepdims=True)); p /= p.sum(1, keepdims=True)
            g = (p - onehot) / len(X)
            gh = (g @ self.Vw.T) * (a > 0)
            grads = {"W": X.T @ g, "b": g.sum(0), "U": X.T @ gh, "c": gh.sum(0), "Vw": h.T @ g}
            for n in self.params():
                P = getattr(self, n)
                gr = grads[n] + (l1 * np.sign(P) if n in self.mask else 0)
                m[n] = .9 * m[n] + .1 * gr
                v2[n] = .999 * v2[n] + .001 * gr * gr
                P = P - lr * (m[n] / (1 - .9 ** t)) / (np.sqrt(v2[n] / (1 - .999 ** t)) + 1e-8)
                if n in self.mask:
                    P = P * self.mask[n]
                setattr(self, n, P)

    def quantize(self):
        """Whole-number weights: hidden path scale beta*gamma == linear path scale."""
        beta = QMAX / max(np.abs(self.U).max(), np.abs(self.c).max(), 1e-9) if self.H else 1
        gamma = QMAX / max(np.abs(self.Vw).max(), 1e-9) if self.H else 1
        if not self.H:
            beta, gamma = 1, QMAX * 10 / max(np.abs(self.W).max(), np.abs(self.b).max())
        s = beta * gamma
        q = dict(W=np.round(self.W * s).astype(int), b=np.round(self.b * s).astype(int),
                 U=np.round(self.U * beta).astype(int), c=np.round(self.c * beta).astype(int),
                 V=np.round(self.Vw * gamma).astype(int))
        q["b"] -= q["b"].min()            # every bias >= 0 (safe as a property default)
        return q


def int_scores(x, q):
    h = np.maximum(x.astype(int) @ q["U"] + q["c"], 0)
    return q["b"] + x.astype(int) @ q["W"] + h @ q["V"]


def int_predict(x, q):
    s = int_scores(x, q)
    best, idx = s[0], 0
    for k in range(1, K):              # the brain's strict ">" scan: first wins ties
        if s[k] > best:
            best, idx = s[k], k
    return idx


def accuracy(X, Y, q):
    return float(np.mean([int_predict(x, q) == y for x, y in zip(X, Y)]))


def test_accuracy(q, show=False):
    ok = 0
    for s, want in spec.TEST:
        got = TOPICS[int_predict(features(s), q)]
        ok += got == want
        if show and got != want:
            print(f"   held-out miss: {s!r:36} -> {got} (want {want})")
    return ok / len(spec.TEST)


def prune(net, q):
    """Fit hardware: <= TILE_TERMS weights per tile, <= MAX_V_TERMS hidden->topic links."""
    vmax = np.abs(q["V"]).max(1) if net.H else np.zeros(0)
    for v in range(V):
        imp = [(abs(q["W"][v, k]), "W", k) for k in range(K) if q["W"][v, k]]
        imp += [(abs(q["U"][v, j]) * vmax[j], "U", j) for j in range(net.H) if q["U"][v, j]]
        imp.sort(reverse=True)
        for _, n, j in imp[TILE_TERMS:]:
            (net.mask["W"] if n == "W" else net.mask["U"])[v, j] = 0
    if net.H:
        flat = np.abs(q["V"]).ravel()
        if np.count_nonzero(flat) > MAX_V_TERMS:
            cut = np.sort(flat)[-MAX_V_TERMS]
            net.mask["Vw"][np.abs(q["V"]) < cut] = 0
    for n in ("W", "U", "Vw"):
        setattr(net, n, getattr(net, n) * net.mask[n])


def train(H, seed=0):
    X, Y, _ = dataset()
    net = Net(H, seed)
    net.fit(X, Y, steps=STEPS)
    z = net.forward(X)[0]
    print(f"   float accuracy before rounding/pruning: {np.mean(z.argmax(1) == Y):.1%}")
    for _ in range(3):                    # prune to fit, retrain around it, round again
        prune(net, net.quantize())
        net.fit(X, Y, steps=800, lr=0.01)
    q = net.quantize()
    # final hard caps after rounding
    for v in range(V):
        nz = np.count_nonzero(q["W"][v]) + np.count_nonzero(q["U"][v])
        assert nz <= TILE_TERMS + 2, (TILES[v], nz)
    return q, accuracy(X, Y, q)


# ------------------------------------------------------------------ block IR
# statements: ["setp", prop, expr]  ["if", cond, [stmts]]  ["bc", channel]  ["settext", expr]
# expressions: ["num", n] ["txt", s] ["getp", p] ["join", [e...]] ["ar", op, a, b]
#              ["cmp", op, a, b] ["rand", a, b] ["pname"]
def num(n): return ["num", int(n)]
def txt(s): return ["txt", s]
def getp(p): return ["getp", p]
def setp(p, e): return ["setp", p, e]
def bc(ch): return ["bc", ch]
def add(p, e): return setp(p, ["ar", "+", getp(p), e])
def eq(a, b): return ["cmp", "=", a, b]


def cost(n):
    """Pieces, counted the way the live Gimkit editor counts them (checked in the live test):
    every block counts, including the Text block holding a property or channel name."""
    if isinstance(n[0], list):
        return sum(cost(x) for x in n)
    op = n[0]
    if op in ("num", "txt", "pname"): return 1
    if op == "getp": return 2                      # Get Property + its name
    if op == "rand": return 1 + cost(n[1]) + cost(n[2])
    if op == "bc": return 2                        # Broadcast + channel name
    if op == "join":                               # a + b + c = nested two-way joins
        return len(n[1]) - 1 + sum(cost(x) for x in n[1])
    if op in ("ar", "cmp"): return 1 + cost(n[2]) + cost(n[3])
    if op == "setp": return 2 + cost(n[2])         # Set Property + its name
    if op == "settext": return 1 + cost(n[1])
    if op == "if": return 1 + cost(n[1]) + sum(cost(s) for s in n[2])
    raise ValueError(op)


class Map:
    def __init__(self):
        self.devices, self.props = [], []

    def prop(self, name, typ, default):
        self.props.append({"name": name, "type": typ, "default": default})

    def add(self, name, kind, event, blocks, role, **settings):
        c = cost(blocks) if blocks else 0
        assert c <= BLOCK_LIMIT, (name, c)
        self.devices.append({"name": name, "kind": kind, "role": role, "event": event,
                             "blocks": blocks, "settings": settings, "cost": c})

    def chain(self, first, rest, event, stmts, role, **settings):
        """A step list too long for one program: cut into full programs linked by channels.
        The first program is `first` (fired by `event`); the others are `rest 2`, `rest 3`...
        Broadcasts are queued first-in first-out (live test), so the steps run in order."""
        chunks, cur = [], []
        for st in stmts:
            if cur and cost(cur) + cost(st) + 2 > BLOCK_BUDGET:
                chunks.append(cur); cur = []
            cur.append(st)
        chunks.append(cur)
        base = slug(rest)
        for i, ch in enumerate(chunks):
            if i + 1 < len(chunks):
                ch = ch + [bc(f"{base}-{i + 2}")]
            if i == 0:
                self.add(first, "trigger", event, ch, role, **settings)
            else:
                self.add(f"{rest} {i + 1}", "trigger", {"on": "channel", "channel": f"{base}-{i + 1}"},
                         ch, "brain")
        return len(chunks)

    def pack(self, name, channel, units):
        """Order-free statements packed into as few full programs as possible, all on one channel."""
        progs, cur = [], []
        for st in units:
            if cur and cost(cur) + cost(st) > BLOCK_BUDGET:
                progs.append(cur); cur = []
            cur.append(st)
        if cur:
            progs.append(cur)
        for i, p in enumerate(progs):
            self.add(f"{name} {i + 1}", "trigger", {"on": "channel", "channel": channel}, p, "brain")
        return len(progs)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def text_expr(s):
    if "{player}" not in s:
        return txt(s)
    parts = s.split("{player}")
    out = []
    for i, p in enumerate(parts):
        if p:
            out.append(txt(p))
        if i + 1 < len(parts):
            out.append(getp("player"))
    return ["join", out]


SAID_TEXT = "You: (walk on words)"


def speech_text():
    return f"{spec.NAME}: Hi! Walk on words, then step on SEND."


def dice_name(slot, n):
    return f"d{slot}_{n}"


def build(q):
    m = Map()
    H = len(q["c"])
    live = [t for t in TOPICS if t != "more"]          # topics that can be spoken
    dice = sorted({(s, len(sl)) for t in live
                   for s, sl in enumerate(spec.TOPICS[t]["say"][:MAX_SLOTS], start=1)})
    for k, t in enumerate(TOPICS):
        m.prop(f"s_{t}", "number", int(q["b"][k]))
    for j in range(H):
        m.prop(f"h{j + 1}", "number", int(q["c"][j]))
    for n in ("best", "idx", "last"):
        m.prop(n, "number", 0)
    for s_, n in dice:
        m.prop(dice_name(s_, n), "number", 0)
    for s_ in range(1, MAX_SLOTS + 1):
        m.prop(f"part{s_}", "text", "")
    m.prop("said", "text", "")
    m.prop("player", "text", "")

    # Screens: a Text device's name is the text it starts with.
    m.add(SAID_TEXT, "text", {"on": "channel", "channel": "said"},
          [["settext", ["join", [txt("You:"), getp("said")]]]], "screen", screen="said")
    m.add(speech_text(), "text", {"on": "channel", "channel": "speak"},
          [["settext", ["join", [txt(spec.NAME + ": "), getp("part1"), getp("part2"), getp("part3")]]]],
          "screen", screen="speech")

    # Word tiles.
    for v, tile in enumerate(TILES):
        st = [add(f"s_{TOPICS[k]}", num(q["W"][v, k])) for k in range(K) if q["W"][v, k]]
        st += [add(f"h{j + 1}", num(q["U"][v, j])) for j in range(H) if q["U"][v, j]]
        st += [setp("said", ["join", [getp("said"), txt(" " + tile)]]), bc("said")]
        m.add(f"Tile {tile.upper()}", "trigger", {"on": "triggered"}, st, "tile", label=tile.upper())

    # The brain: everything SEND sets off, in order.
    brain = [setp("player", ["pname"])]
    for j in range(H):                                     # ReLU
        h = f"h{j + 1}"
        brain.append(["if", ["cmp", "<", getp(h), num(0)], [setp(h, num(0))]])
    for j in range(H):                                     # hidden -> topics
        for k in range(K):
            if q["V"][j, k]:
                brain.append(add(f"s_{TOPICS[k]}", ["ar", "*", getp(f"h{j + 1}"), num(q["V"][j, k])]))
    brain += [setp("best", getp(f"s_{TOPICS[0]}")), setp("idx", num(0))]
    for k in range(1, K):                                  # pick the highest score
        brain.append(["if", ["cmp", ">", getp(f"s_{TOPICS[k]}"), getp("best")],
                      [setp("best", getp(f"s_{TOPICS[k]}")), setp("idx", num(k))]])
    more = TOPICS.index("more")
    brain.append(["if", eq(getp("idx"), num(more)), [setp("idx", getp("last"))]])
    brain.append(setp("last", getp("idx")))
    # Dice: d<slot>_<n> = topic*100 + a random choice 1..n. Each answer then needs one compare,
    # and no remainder block (the live test found it kills the whole program).
    for s_, n in dice:
        brain.append(setp(dice_name(s_, n), ["ar", "+", ["rand", num(1), num(n)],
                                              ["ar", "*", getp("idx"), num(100)]]))
    for s_ in range(1, MAX_SLOTS + 1):
        brain.append(setp(f"part{s_}", txt("")))
    for k, t in enumerate(TOPICS):                         # reset for the next sentence
        brain.append(setp(f"s_{t}", num(q["b"][k])))
    for j in range(H):
        brain.append(setp(f"h{j + 1}", num(q["c"][j])))
    brain += [setp("said", txt("")), bc("say"), bc("speak")]
    n_brain = m.chain("Tile SEND", "Brain", {"on": "triggered"}, brain, "tile", label="SEND")

    clear = [setp(f"s_{t}", num(q["b"][k])) for k, t in enumerate(TOPICS)]
    clear += [setp(f"h{j + 1}", num(q["c"][j])) for j in range(H)]
    clear += [setp("said", txt("")), bc("said")]
    m.chain("Tile CLEAR", "Clear", {"on": "triggered"}, clear, "tile", label="CLEAR")

    # Answers: one compare per choice, packed full, all on channel "say".
    units = []
    for t in live:
        k = TOPICS.index(t)
        for s_, slot in enumerate(spec.TOPICS[t]["say"][:MAX_SLOTS], start=1):
            for i, opt in enumerate(slot):
                if not opt:
                    continue                               # empty choice: part stays ""
                units.append(["if", eq(getp(dice_name(s_, len(slot))), num(k * 100 + i + 1)),
                              [setp(f"part{s_}", text_expr(opt))]])
    n_say = m.pack("Answers", "say", units)
    return {"name": spec.NAME, "properties": m.props, "devices": m.devices, "tiles": TILES,
            "topics": TOPICS, "hidden": H, "n_brain": n_brain, "n_say": n_say,
            "said_text": SAID_TEXT, "speech_text": speech_text()}


def memory(mp):
    """Memory, using the costs the live editor shows."""
    trig = sum(1 for d in mp["devices"] if d["kind"] == "trigger")
    labels = sum(1 for d in mp["devices"] if d["role"] == "tile")          # one word label per tile
    texts = sum(1 for d in mp["devices"] if d["kind"] == "text") + labels
    code = sum(1 for d in mp["devices"] if d["blocks"])
    total = (code * MEM["code"] + trig * MEM["trigger"] + texts * MEM["text"]
             + len(mp["properties"]) * MEM["property"])
    tiles = sum(1 for d in mp["devices"] if d["role"] == "tile" and d["settings"].get("label") not in ("SEND", "CLEAR"))
    say = sum(1 for d in mp["devices"] if d["name"].startswith("Answers"))
    brain = code - tiles - say - sum(1 for d in mp["devices"] if d["role"] == "screen")
    return dict(programs=code, triggers=trig, texts=texts, properties=len(mp["properties"]), total=total,
                tiles=tiles, brain=brain, say=say)


# ------------------------------------------------------------------ simulator
class Sim:
    """Runs the map like Gimkit: properties, channels, block code.

    mode "queue": broadcasts run after the current program ends, in order.
    mode "nested": broadcasts run immediately, inside the current program.
    shuffle: devices on the same channel run in a random order.
    """

    def __init__(self, mp, mode="queue", seed=0, shuffle=False, player="Sam"):
        self.mp, self.mode, self.shuffle, self.player = mp, mode, shuffle, player
        self.rng = random.Random(seed)
        self.types = {p["name"]: p["type"] for p in mp["properties"]}
        self.p = {p["name"]: p["default"] for p in mp["properties"]}
        self.text = {d["name"]: d["settings"].get("text", "") for d in mp["devices"] if d["kind"] == "text"}
        self.on = {}
        for d in mp["devices"]:
            if d["event"]["on"] == "channel":
                self.on.setdefault(d["event"]["channel"], []).append(d)
        self.queue, self.fired = [], 0

    def ev(self, e):
        op = e[0]
        if op in ("num", "txt"): return e[1]
        if op == "getp": return self.p[e[1]]
        if op == "pname": return self.player
        if op == "join": return "".join(str(self.ev(x)) for x in e[1])
        if op == "rand": return self.rng.randint(self.ev(e[1]), self.ev(e[2]))
        a, b = self.ev(e[2]), self.ev(e[3])
        if op == "ar":
            assert isinstance(a, int) and isinstance(b, int)
            return {"+": a + b, "-": a - b, "*": a * b}[e[1]]
        if op == "cmp":
            assert type(a) is type(b), "Compare needs matching types"
            return {">": a > b, "<": a < b, "=": a == b}[e[1]]
        raise ValueError(op)

    def run(self, d, stmts):
        for st in stmts:
            op = st[0]
            if op == "setp":
                val = self.ev(st[2])
                assert (self.types[st[1]] == "number") == isinstance(val, int), (st[1], val)
                self.p[st[1]] = val
            elif op == "if":
                if self.ev(st[1]):
                    self.run(d, st[2])
            elif op == "bc":
                self.fire(st[1]) if self.mode == "nested" else self.queue.append(st[1])
            elif op == "settext":
                self.text[d["name"]] = self.ev(st[1])

    def fire(self, ch):
        self.fired += 1
        assert self.fired < 1000, "runaway broadcasts"
        devs = list(self.on.get(ch, []))
        if self.shuffle:
            self.rng.shuffle(devs)
        for d in devs:
            self.run(d, d["blocks"])

    def step_on(self, label):
        d = next(d for d in self.mp["devices"] if d["event"]["on"] == "triggered"
                 and d["settings"].get("label") == label.upper())
        self.run(d, d["blocks"])
        while self.queue:
            self.fire(self.queue.pop(0))

    def say(self, words):
        self.fired = 0
        for w in words.split():
            if w.upper() in (t.upper() for t in TILES):
                self.step_on(w)
        heard = self.text[self.mp["said_text"]]
        self.step_on("send")
        return heard, self.text[self.mp["speech_text"]]


# ------------------------------------------------------------------ build sheet
def show(e):
    op = e[0]
    if op == "num": return str(e[1])
    if op == "txt": return json.dumps(e[1])
    if op == "getp": return f"(get property {e[1]})"
    if op == "pname": return "(triggering player's name)"
    if op == "join": return "(create text with " + ", ".join(show(x) for x in e[1]) + ")"
    if op == "rand": return f"(random integer from {show(e[1])} to {show(e[2])})"
    if op == "ar":
        if e[1] == "%":
            return f"(remainder of {show(e[2])} ÷ {show(e[3])})"
        return f"({show(e[2])} {e[1]} {show(e[3])})"
    if op == "cmp": return f"({show(e[2])} {e[1]} {show(e[3])})"
    raise ValueError(op)


def show_stmts(stmts, ind=1):
    out, pad = [], "  " * ind
    for st in stmts:
        if st[0] == "setp": out.append(f"{pad}set property {st[1]} to {show(st[2])}")
        elif st[0] == "bc": out.append(f"{pad}broadcast message on channel \"{st[1]}\"")
        elif st[0] == "settext": out.append(f"{pad}set text {show(st[1])}")
        elif st[0] == "if":
            out.append(f"{pad}if {show(st[1])}")
            out += show_stmts(st[2], ind + 1)
    return out


def write_sheet(mp, acc, test, mem, transcript, pages):
    L = []
    w = L.append
    devs = mp["devices"]
    pieces = [d["cost"] for d in devs if d["blocks"]]
    w("# Gizmo build sheet\n")
    w("Generated by `map/compile.py`. Do not edit by hand: change `map/gizmo-brain.txt` and re-run.\n")
    w(f"- **{mem['programs']} block codes**, the biggest {max(pieces)} pieces (Gimkit's hard cap is {BLOCK_LIMIT}: "
      f"over it, the editor silently throws the edit away), {sum(pieces)} pieces in all")
    w(f"- **{mem['properties']} properties** (Gimkit allows about 128)")
    w(f"- Neural network: {len(mp['tiles'])} word tiles in, {mp['hidden']} hidden neurons, "
      f"{len(mp['topics'])} topics out, whole numbers only. Right on **{acc:.0%}** of its training sentences "
      f"and **{test:.0%}** of sentences it never saw")
    w(f"- Knowledge: {sum(len([o for o in sl if o]) for t in spec.TOPICS.values() for sl in t['say'])} answer "
      f"choices making {distinct_replies():,} different replies")
    w(f"- Memory: about **{mem['total']:,} of {MEM_CAP:,} ({mem['total'] / MEM_CAP:.0%})** "
      f"using the editor's own costs: {MEM['code']} per block code, {MEM['trigger']} per Trigger, "
      f"{MEM['text']} per Text, {MEM['property']} per Property. Terrain and decorations come on top.\n")

    w("## Build it with gimkit-creative-sdk (recommended)\n")
    w("Use the SDK's `live-test-fixes` branch. The build is split into pages, because the SDK clicks at screen "
      "positions and only one screen of devices fits at a time:\n")
    for i, pg in enumerate(pages, 1):
        w(f"{i}. `map/build/{pg}`")
    w("\nFor each page: set the editor zoom to 0.3, pan to an **empty** part of the map, then run "
      "`GKC_CDP_PORT=9222 node src/cli.mjs run <page>` from the SDK folder, and don't pan until it finishes. "
      "Put the brain page in a walled-off area players can't reach, and the player area pages where players will walk. "
      "`gkc check` on a single page warns about properties and channels that live on other pages; that's expected.\n")
    w("Before building, you can prove the whole map works in the SDK's own simulator:\n")
    w("```bash\nGKC_SDK=/path/to/gimkit-creative-sdk python3 map/check_sdk.py\n```\n")

    w("## How it fits together\n")
    w("```text")
    w("Tile (player walks on it) -> adds its weights to s_* and h*, adds the word to 'said' -> broadcast said")
    w(f"SEND (player walks on it) -> saves the player's name, then the brain runs in order:")
    w(f"   Tile SEND, Brain 2 ... Brain {mp['n_brain']}: hidden layer (ReLU), pick the highest score, MORE,")
    w("   dice (d<part>_<n> = topic x 100 + random 1..n), reset the scores")
    w("   -> broadcast say     every Answers program runs; each answer is one compare against a dice value")
    w("   -> broadcast speak   the speech Text shows part1 + part2 + part3")
    w("CLEAR -> resets the scores and wipes the sentence")
    w("```\n")
    w("Broadcasts are queued first-in first-out and Triggers on one channel all run (checked live), "
      "so the steps happen in order. No program uses the remainder block, which kills a whole program in "
      "live Gimkit.\n")

    w("## Gimkit settings that matter\n")
    w("- **Brain and Answers Triggers:** *Trigger when receiving on* = the channel listed, *Visible In-Game* = No. "
      "Their blocks go in the Trigger's \"When triggered\" block code.")
    w("- **Tile Triggers:** *Visible In-Game* = Yes, with a Text device under each one showing its word. "
      "Leave gaps between tiles, because touching a tile says its word.")
    w("- **Text devices:** the block code is \"When receiving on channel\" with Set Text.")
    w("- **Properties:** all Global, with the defaults below. The brain resets the scores after every answer.")
    w("- Optional: a Lifecycle device that transmits `clear` on Game Start, in case a default doesn't stick.\n")

    w("## 1. Properties\n")
    w("| Name | Type | Default | What it is |\n| --- | --- | --- | --- |")
    for p in mp["properties"]:
        n = p["name"]
        what = ("topic score (default = its bias)" if n.startswith("s_") else
                "hidden neuron (default = its bias)" if re.fullmatch(r"h\d+", n) else
                "dice for reply part " + n[1] + " with " + n.split("_")[1] + " choices" if re.fullmatch(r"d\d_\d+", n) else
                {"best": "highest score so far", "idx": "winning topic number", "last": "last topic, for MORE",
                 "said": "the sentence so far", "player": "who stepped on SEND"}.get(n, "piece of the reply"))
        d = json.dumps(p["default"]) if p["type"] == "text" else p["default"]
        w(f"| `{n}` | {'Number' if p['type'] == 'number' else 'Text'} | {d} | {what} |")
    w("\nTopic numbers (`idx`): " + ", ".join(f"{i} {t}" for i, t in enumerate(mp["topics"])) + "\n")

    def dev(d):
        kind = "Text device" if d["kind"] == "text" else "Trigger"
        e = d["event"]
        when = ("fires when a player walks in" if e["on"] == "triggered"
                else f"Trigger when receiving on: **{e['channel']}**" if d["kind"] == "trigger"
                else f"block code: when receiving on channel **{e['channel']}**")
        w(f"### {d['name']}\n")
        extra = f", word label **{d['settings']['label']}**" if d["settings"].get("label") else ""
        w(f"{kind}, {when}{extra}. {d['cost']} pieces.\n")
        w("```text")
        L.extend(show_stmts(d["blocks"], 0))
        w("```\n")

    for title, role in [("2. Screens", "screen"), ("3. Tiles", "tile"), ("4. Brain and answers (hidden)", "brain")]:
        w(f"## {title}\n")
        for d in devs:
            if d["role"] == role:
                dev(d)
    w("## 5. Sample conversation (simulator, player name Sam)\n")
    w("```text\n" + transcript + "```\n")
    with open(os.path.join(HERE, "BUILD.md"), "w") as f:
        f.write("\n".join(L))


def distinct_replies():
    import math
    return sum(math.prod(len(sl) for sl in v["say"]) for t, v in spec.TOPICS.items() if t != "more")


def meter(mem, mp):
    """How full the map is, and what still fits."""
    used = mem["total"]
    pct = used / MEM_CAP
    bar = "#" * round(pct * 40) + "." * (40 - round(pct * 40))
    left = MEM_CAP - used
    say = [d for d in mp["devices"] if d["name"].startswith("Answers")]
    pieces = sum(len(sl) for t in spec.TOPICS.values() for sl in t["say"])
    per_prog = pieces / max(len(say), 1)                 # answer pieces per Say program
    per_piece = (MEM["code"] + MEM["trigger"]) / per_prog
    topic_cost = 3 * (MEM["code"] + MEM["trigger"]) + MEM["property"]   # rough: 1 property + ~3 programs
    print("\nMEMORY  [" + bar + f"] {pct:.0%}   ({used:,} of {MEM_CAP:,}, estimated)")
    print(f"  word tiles {mem['tiles']}, brain programs {mem['brain']}, answer programs {len(say)}, "
          f"properties {mem['properties']}")
    if left > 0:
        print(f"  room left: about {int(left / per_piece)} more answer choices, "
              f"or about {int(left / topic_cost)} new topics with ~{int(per_prog * 3)} answers each,"
              f" or {int(left / (MEM['code'] + MEM['trigger'] + MEM['text']))} more word tiles")
    else:
        print(f"  OVER by {-left:,}: remove topics, answers or tiles from gizmo-brain.txt")
    if pct > 0.9:
        print("  note: your terrain, NPC, decorations and tile labels also use memory, so leave a little room")


# ------------------------------------------------------------------ main
def main():
    os.makedirs(OUT, exist_ok=True)
    X, Y, S = dataset()
    print(f"{V} tiles, {K} topics, {len(X)} training sentences")
    q, acc = train(HIDDEN)
    test = test_accuracy(q, show=True)
    print(f"hidden={HIDDEN}: whole-number accuracy {acc:.1%}, held-out {test:.1%}")
    for x, y, s in zip(X, Y, S):
        p = int_predict(x, q)
        if p != y:
            print(f"   miss: {s!r:40} -> {TOPICS[p]} (want {TOPICS[y]})")
    mp = build(q)

    # The map must give the same topic as the network, whatever order Gimkit runs things in.
    for mode, shuffle in (("queue", False), ("nested", False), ("queue", True), ("nested", True)):
        for x, s in zip(X, S):
            sim = Sim(mp, mode, shuffle=shuffle, seed=len(s))
            words = " ".join(TILES[i] for i in np.flatnonzero(x))
            heard, reply = sim.say(words)
            assert sim.p["last"] == int_predict(x, q) or TOPICS[int_predict(x, q)] == "more", (mode, s)
            assert reply.strip() != spec.NAME + ":", (mode, s, "empty reply")
    for t in TOPICS:
        for sl in spec.TOPICS[t]["say"]:
            if len(sl) > MAX_OPTIONS:
                sys.exit(f"topic {t!r}: a say: line can hold at most {MAX_OPTIONS} choices")
    longest = 0
    for t in TOPICS:
        slots = spec.TOPICS[t]["say"][:MAX_SLOTS]
        longest = max(longest, sum(max(len(o.replace("{player}", "Alexandra")) for o in sl) for sl in slots))
    print("longest possible reply:", longest, "characters")

    sim = Sim(mp, "queue", seed=11)
    lines = []
    for qn in spec.DEMO:
        heard, reply = sim.say(qn)
        lines.append(f"{heard}\n{reply}\n")
    transcript = "\n".join(lines)
    print(transcript)
    mem = memory(mp)
    meter(mem, mp)
    with open(os.path.join(OUT, "weights.json"), "w") as f:
        json.dump({k: v.tolist() for k, v in q.items()}, f)
    with open(os.path.join(OUT, "gizmo.json"), "w") as f:
        json.dump(mp, f, indent=1)
    with open(os.path.join(OUT, "transcript.txt"), "w") as f:
        f.write(transcript)
    import sdk_build
    pages = sdk_build.write(mp, os.path.join(HERE, "build"))
    print(f"SDK build scripts: map/build/ ({len(pages)} pages + simulate.gkc)")
    write_sheet(mp, acc, test, mem, transcript, pages)
    with open(os.path.join(HERE, "preview_template.html")) as f:
        page = f.read()
    with open(os.path.join(HERE, "preview.html"), "w") as f:
        f.write(page.replace("/*__MAP__*/null", json.dumps(mp, separators=(",", ":"))))


if __name__ == "__main__":
    main()
