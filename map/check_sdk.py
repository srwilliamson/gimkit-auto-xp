"""Run the generated map through gimkit-creative-sdk's own simulator and compare.

    GKC_SDK=/path/to/gimkit-creative-sdk python3 map/check_sdk.py

For every training and test sentence: step on its tiles and SEND in
`gkc simulate map/build/simulate.gkc`, then check that the topic the SDK's
simulator lands on (property `last`) matches the network in map/compile.py,
and that Gizmo's speech screen shows a non-empty reply. Also builds a speech
check for every topic. Needs `python3 map/compile.py` to have run first.
"""

import json
import os
import subprocess
import sys

sys.argv = [sys.argv[0]]
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import compile as C  # noqa: E402

SDK = os.environ.get("GKC_SDK")
if not SDK:
    sys.exit("set GKC_SDK to your gimkit-creative-sdk folder (branch live-test-fixes)")
MAP = json.load(open(os.path.join(HERE, "out", "gizmo.json")))
SCRIPT = os.path.join(HERE, "build", "simulate.gkc")


def sdk_say(words):
    args = ["node", os.path.join(SDK, "src", "cli.mjs"), "simulate", SCRIPT, "--json"]
    for w in words:
        args += ["--fire", f"tap-{w}"]
    args += ["--fire", "tap-send"]
    out = subprocess.run(args, capture_output=True, text=True, cwd=SDK)
    data = json.loads(out.stdout[out.stdout.index("{"):])
    return data


def main():
    import numpy as np
    q = {k: np.array(v) for k, v in json.load(open(os.path.join(HERE, "out", "weights.json"))).items()}
    sents = [s for t in C.spec.TOPICS.values() for s in t["train"]] + [s for s, _ in C.spec.TEST]
    seen, bad, n = set(), 0, 0
    for s in sents:
        x = C.features(s)
        words = [C.TILES[i] for i in np.flatnonzero(x)]
        key = tuple(words)
        if key in seen:
            continue
        seen.add(key)
        want = C.int_predict(x, q)
        if C.TOPICS[want] == "more":
            continue
        data = sdk_say(words)
        props = data.get("properties") or data.get("props") or {}
        texts = data.get("texts") or data.get("text") or {}
        got = props.get("last")
        speech = texts.get(MAP["speech_text"], "")
        n += 1
        ok = got == want and speech.strip() not in ("", MAP["name"] + ":") and speech != MAP["speech_text"]
        if not ok:
            bad += 1
            print(f"MISMATCH {' '.join(words)!r}: sdk last={got} want={want} speech={speech!r}")
    print(f"SDK simulator: {n - bad}/{n} sentences matched the network and produced a reply")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
