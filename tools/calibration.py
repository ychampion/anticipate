"""How honest are the gate's confidences? Expected calibration error (ECE) per data set.

    python tools/calibration.py dev.jsonl stress/unseen.jsonl ...

For every word where exactly one product is left, the gate's table gives P (the chance that product
is the target, i.e. no correction is still coming). This compares P with how often the product
really was the target, per gate state, on each set. ECE is the moment-weighted mean |P - observed|.
"Committed" repeats it over the moments where the gate would commit (EV above the threshold).
The table is fitted on dev.jsonl, so dev is in-sample and the other sets are held out.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.train_gate import fit                 # noqa: E402
from anticipate.gate import Gate                 # noqa: E402


def report(path, gate):
    reqs = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    _, counts = fit(reqs)
    rows, tot, err, ctot, cerr = [], 0, 0.0, 0, 0.0
    for (name, held), (n, ok, share) in sorted(counts.items()):
        p, s = gate.table.get(name, {}).get(str(held), (0.0, 0.0))
        ev = p * 0.6 * s - (1 - p)
        obs = ok / n
        tot += n
        err += n * abs(p - obs)
        if ev > gate.min_ev:
            ctot += n
            cerr += n * abs(p - obs)
        rows.append(f"  {name:15} held {held}  n={n:5}  P={p:.3f}  observed={obs:.3f}  "
                    f"{'commit' if ev > gate.min_ev else 'hold  '}  gap={p - obs:+.3f}")
    print(f"{Path(path).name}: ECE {err / tot:.3f} over {tot} moments; "
          f"committed ECE {cerr / max(ctot, 1):.3f} over {ctot}")
    print("\n".join(rows))


if __name__ == "__main__":
    g = Gate()
    for p in sys.argv[1:] or [str(ROOT / "dev.jsonl")]:
        report(p, g)
