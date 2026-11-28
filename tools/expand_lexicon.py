"""Grow the lexicon once, at build time, with Claude. The output is a static file
(anticipate/lexicon_extra.json) that the agent reads like the hand-written tables: no model call at
run time, so the benchmark path stays offline and free.

The prompt gives only the catalogue's own category and colour names, never a request or test word.
Every word maps to the SET of catalogue values it could mean, so an ambiguous word can delay a
commit but never cause a wrong one. lexicon.py drops anything that clashes with a word the parser
already uses for something else.

    ANTHROPIC_API_KEY=... python tools/expand_lexicon.py [--budget 1.0]
"""
import argparse
import csv
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from anticipate.llm import Meter, MODEL   # noqa: E402

OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "anticipate", "lexicon_extra.json")

ASK = """You are building a synonym table for a voice shopping assistant in India. Shoppers speak
English, Indian English and romanised Hindi (Hinglish). The store's {field} values are exactly:

{values}

List the words and two-word phrases real shoppers might say for each value that are NOT the value
itself: synonyms, regional and retail terms, fashion/colour-card names, common misspellings and
speech-to-text mishearings, plurals, and romanised Hindi. Aim for breadth: 15-30 per value.

Rules:
- Map each entry to EVERY store value it could reasonably mean (a list). If an entry could mean
  three values, list all three. Never guess one when several fit.
- Leave out entries whose everyday meaning is not a {field} (e.g. words like "top", "light",
  "cool", "fresh", "classic", "plain", "dark", "bright", "number", "size") and entries that are only
  a brand name.
- Phrases: at most two words, lowercase.

Reply with JSON only: {{"entries": {{"<word or two-word phrase>": ["<store value>", ...], ...}}}}"""


def ask(client, meter, field, values):
    msg = ASK.format(field=field, values="\n".join("- " + v for v in values))
    resp = client.beta.messages.create(
        model=MODEL, max_tokens=20000, betas=["server-side-fallback-2026-07-01"],
        messages=[{"role": "user", "content": msg}],
        extra_body={"output_config": {"effort": "medium"}, "fallbacks": "default"})
    meter.add(resp.usage)
    if resp.stop_reason == "refusal":
        raise SystemExit(f"{field}: refused")
    text = "".join(b.text for b in resp.content if b.type == "text")
    data = json.loads(re.search(r"\{.*\}", text, re.S).group(0))["entries"]
    ok = set(values)
    return {k.strip().lower(): sorted(set(v) & ok) for k, v in data.items() if set(v) & ok}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--budget", type=float, default=1.0, help="hard stop, in US dollars")
    a = ap.parse_args()
    import anthropic
    client = anthropic.Anthropic()
    meter = Meter(a.budget)
    root = os.path.dirname(OUT)
    rows = list(csv.DictReader(open(os.path.join(root, "..", "catalogue.csv"), encoding="utf-8")))
    cats = sorted({r["category"] for r in rows})
    cols = sorted({r["colour"] for r in rows if r["colour"]})
    out = {"model": MODEL, "category": ask(client, meter, "product category", cats)}
    meter.check()
    out["colour"] = ask(client, meter, "colour", cols)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, sort_keys=True, ensure_ascii=False)
    print(f"category entries {len(out['category'])}, colour entries {len(out['colour'])}, "
          f"spent ${meter.spent:.3f}")


if __name__ == "__main__":
    main()
