"""Fit the gate's confidence table from requests with known targets.

    python tools/train_gate.py                       # fit on dev.jsonl, write anticipate/gate_table.json
    python tools/train_gate.py --cv 2                # k-fold: fit on k-1 folds, score the held-out fold

For every word where exactly one product is left, record the gate state and whether that product
was the target. Confidence = (right + 1) / (seen + 2), so a state seen rarely stays near 0.5 and
never triggers a commit on luck.
"""
import argparse
import collections
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import evaluate as E                       # noqa: E402
from anticipate.agent import Agent        # noqa: E402
from anticipate.gate import TABLE_PATH, Gate   # noqa: E402


def fit(requests):
    counts = collections.defaultdict(lambda: [0, 0, 0.0])
    probe = Agent(E.Tools(), gate=Gate(min_ev=99, table={}))     # never commits
    for r in requests:
        probe.start(r["id"])
        for w in r["words"]:
            out = probe.observe(w)
            if probe.unique and out.get("state") not in (None, "pending"):
                name, held = Gate.state(probe.history, probe.parser.parse(probe.words),
                                        None, probe.onset)
                c = counts[(name, held)]
                c[0] += 1
                c[1] += probe.unique == r["target"]
                c[2] += (len(r["words"]) - len(probe.words)) / len(r["words"])
    table = collections.defaultdict(dict)
    for (name, held), (n, ok, share) in counts.items():
        # confidence, and the typical share of the request still to come in this state
        table[name][str(held)] = [round((ok + 1) / (n + 2), 4), round(share / n, 4)]
    return dict(table), counts


def score(requests, table, threshold):
    res, _ = E.run(lambda tools: Agent(tools, gate=Gate(threshold, table)), requests)
    return E.summarise(res)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "dev.jsonl"))
    ap.add_argument("--cv", type=int, default=0)
    ap.add_argument("--threshold", type=float, default=0.0)
    args = ap.parse_args()
    reqs = [json.loads(l) for l in open(args.data, encoding="utf-8") if l.strip()]
    if args.cv:
        random.Random(7).shuffle(reqs)
        folds = [reqs[k::args.cv] for k in range(args.cv)]
        for th in (-0.02, 0.0, 0.01, 0.02, 0.03, 0.05):
            tot = []
            for k in range(args.cv):
                train = [r for j, f in enumerate(folds) if j != k for r in f]
                table, _ = fit(train)
                tot.append(score(folds[k], table, th))
            n = sum(s["requests"] for s in tot)
            avg = lambda key: sum(s[key] * s["requests"] for s in tot) / n
            print(f"min EV {th:+.2f}: held-out score {avg('score'):.1f}  wrong {sum(s['wrong_commits'] for s in tot)}"
                  f"  earliness {avg('early_share'):.3f}  accuracy {avg('accuracy'):.3f}")
        return
    table, counts = fit(reqs)
    TABLE_PATH.write_text(json.dumps(table, indent=1, sort_keys=True))
    for (name, held), (n, ok, share) in sorted(counts.items()):
        p, s = table[name][str(held)]
        print(f"{name:15} held {held}:  n={n:4}  right={ok:4}  confidence={p:.3f}  share left={s:.3f}  EV={p*0.6*s-(1-p):+.3f}")
    print("wrote", TABLE_PATH)


if __name__ == "__main__":
    main()
