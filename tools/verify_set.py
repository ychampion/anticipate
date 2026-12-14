"""Verify a JSONL request dataset against catalogue.csv.

    python3 tools/verify_set.py stress/blind.jsonl
    python3 tools/verify_set.py dev.jsonl stress/blind.jsonl
"""
import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from search import load_catalogue

REQUIRED_KEYS = {"id", "text", "words", "filters", "target", "tags"}
FILTER_KEYS = {"category", "colour", "size", "brand", "max_price"}
VALID_TAGS = {"correction", "late_constraint", "code_mixed"}


def match_products(catalogue, filters):
    hits = []
    for p in catalogue:
        if filters["category"] is not None and p["category"].lower() != str(filters["category"]).lower():
            continue
        if filters["colour"] is not None and p["colour"].lower() != str(filters["colour"]).lower():
            continue
        if filters["brand"] is not None and p["brand"].lower() != str(filters["brand"]).lower():
            continue
        if filters["size"] is None:
            pass
        else:
            if not p["size"] or p["size"].lower() != str(filters["size"]).lower():
                continue
        if filters["max_price"] is not None and p["price"] > filters["max_price"]:
            continue
        hits.append(p)
    return hits


def verify_file(path, catalogue):
    errors = []
    seen_ids = set()
    seen_texts = set()
    records = []

    with open(path, encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError as exc:
                errors.append(f"line {lineno}: invalid JSON: {exc}")
                continue

            missing = REQUIRED_KEYS - set(rec)
            if missing:
                errors.append(f"line {lineno}: missing keys {sorted(missing)}")
                continue

            rid = rec["id"]
            if rid in seen_ids:
                errors.append(f"line {lineno} ({rid}): duplicate id")
            seen_ids.add(rid)

            text = rec["text"]
            words = rec["words"]
            if not isinstance(text, str) or not text.strip():
                errors.append(f"line {lineno} ({rid}): empty text")
                continue
            if words != text.split():
                errors.append(f"line {lineno} ({rid}): words != text.split()")
            if text in seen_texts:
                errors.append(f"line {lineno} ({rid}): duplicate text")
            seen_texts.add(text)

            fl = rec["filters"]
            if not isinstance(fl, dict) or set(fl) != FILTER_KEYS:
                errors.append(f"line {lineno} ({rid}): filters must have keys {sorted(FILTER_KEYS)}")
                continue
            if fl["max_price"] is not None and (not isinstance(fl["max_price"], int) or fl["max_price"] <= 0):
                errors.append(f"line {lineno} ({rid}): invalid max_price {fl['max_price']!r}")
                continue

            tags = rec["tags"]
            if not isinstance(tags, list) or not set(tags).issubset(VALID_TAGS):
                errors.append(f"line {lineno} ({rid}): invalid tags {tags!r}")

            hits = match_products(catalogue, fl)
            if len(hits) != 1:
                errors.append(
                    f"line {lineno} ({rid}): matched {len(hits)} products "
                    f"({[h['product_id'] for h in hits[:5]]}) for filters {fl}"
                )
            else:
                prod = hits[0]
                if prod["product_id"] != rec["target"]:
                    errors.append(
                        f"line {lineno} ({rid}): target is {rec['target']} "
                        f"but matched {prod['product_id']}"
                    )
                if fl["size"] is not None and not prod["size"]:
                    errors.append(f"line {lineno} ({rid}): unsized product matched non-null size")

            records.append(rec)

    return records, errors


def main():
    ap = argparse.ArgumentParser(description="Verify JSONL shopping requests against catalogue.csv.")
    ap.add_argument("paths", nargs="+", help="JSONL files to verify")
    args = ap.parse_args()

    catalogue = load_catalogue()
    failed = False
    for p in args.paths:
        records, errors = verify_file(Path(p), catalogue)
        tag_counts = Counter(t for r in records for t in (r["tags"] or ["plain"]))
        cats = Counter(r["filters"]["category"] for r in records)
        lens = [len(r["words"]) for r in records] or [0]
        print(f"{p}: {len(records)} records, {len(errors)} errors")
        print(f"  tags: {dict(sorted(tag_counts.items()))}")
        print(f"  categories covered: {len(cats)}, word len min/avg/max: {min(lens)}/{sum(lens)/len(lens):.1f}/{max(lens)}")
        for e in errors[:20]:
            print("  ERROR:", e)
        if len(errors) > 20:
            print(f"  ... and {len(errors) - 20} more errors")
        if errors:
            failed = True

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
