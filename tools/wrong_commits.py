"""List the wrong commits in a data set: the request, the word the agent committed on, and the rest.

    python tools/wrong_commits.py stress/unseen.jsonl [--misses]

--misses also prints requests whose final answer is wrong.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import evaluate as E                  # noqa: E402
from anticipate.agent import Agent   # noqa: E402


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    misses = "--misses" in sys.argv
    path = args[0] if args else str(ROOT / "dev.jsonl")
    agent = Agent(E.Tools())
    for line in open(path, encoding="utf-8"):
        if not line.strip():
            continue
        r = json.loads(line)
        agent.start(r["id"])
        wrong_at = None
        for t, w in enumerate(r["words"], 1):
            out = agent.observe(w) or {}
            if out.get("commit") and out["commit"] != r["target"] and wrong_at is None:
                wrong_at = t
        if wrong_at:
            ws = r["words"]
            print(f"{r['id']}  {' '.join(ws[:wrong_at])}  <<commit>>  {' '.join(ws[wrong_at:])}  {r['tags']}")
        if misses and agent.finish() != r["target"]:
            print(f"   miss {r['id']}: {r['text']}  want {r['filters']}")


if __name__ == "__main__":
    main()
