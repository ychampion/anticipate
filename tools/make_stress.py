"""Generate synthetic shopping requests with known answers, to test wording the dev set lacks.

    python tools/make_stress.py --n 600 --seed 1 --out stress/stress.jsonl
    python tools/make_stress.py --n 600 --seed 2 --unseen --out stress/unseen.jsonl

Each request picks a target product, a set of filters that pins it down uniquely (checked over the
catalogue), and renders them in random order with random wording, fillers, corrections (mid or
end), late constraints and Hindi-English mixing. --unseen also uses words the agent's lexicon does
not contain, to measure graceful degradation: unknown words should cost earliness, not accuracy
or wrong commits.
"""
import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from search import load_catalogue  # noqa: E402

CAT_WORDS = {
    "running shoes": ["running shoes", "runners", "jogging shoes", "running sneakers", "running trainers"],
    "sneakers": ["sneakers", "casual shoes", "casual sneakers", "lifestyle sneakers", "canvas shoes"],
    "sandals": ["sandals", "slides", "floaters", "flip flops", "sliders", "chappals"],
    "hoodies": ["hoodie", "hooded sweatshirt", "sweatshirt", "hoody"],
    "t-shirts": ["t-shirt", "tee", "tshirt", "t shirt", "tee shirt"],
    "shirts": ["shirt", "casual shirt", "formal shirt", "button down shirt"],
    "track pants": ["track pants", "trackpants", "joggers", "sweatpants", "jogging pants"],
    "jeans": ["jeans", "denims", "pair of jeans", "denim jeans"],
    "backpacks": ["backpack", "rucksack", "bag pack", "laptop bag", "back pack", "school bag"],
    "caps": ["cap", "baseball cap", "snapback"],
    "watches": ["watch", "wrist watch", "wristwatch", "timepiece"],
    "headphones": ["headphones", "headset", "over ear headphones", "earphones"],
    "wallets": ["wallet", "card holder", "billfold"],
    "kurtas": ["kurta", "kurti"],
    "dresses": ["dress", "frock", "gown"],
    "jackets": ["jacket", "windcheater", "bomber jacket", "puffer jacket"],
}
UNSEEN_CAT = {     # words the lexicon does not know (the earlier list was folded into it)
    "running shoes": ["tempo shoes"], "sneakers": ["low tops"], "sandals": ["strappy footwear"],
    "hoodies": ["fleece top"], "t-shirts": ["graphic top"], "shirts": ["linen top"],
    "track pants": ["sports bottoms"], "jeans": ["five pocket pants"], "backpacks": ["carryall"],
    "caps": ["visor"], "watches": ["ticker"], "headphones": ["audio gear"], "wallets": ["coin pouch"],
    "kurtas": ["festive top"], "dresses": ["party wear"], "jackets": ["layer"],
}
COLOUR_WORDS = {
    "black": ["black", "kaala"], "white": ["white", "safed"], "red": ["red", "laal"],
    "blue": ["blue", "neela"], "green": ["green", "hara"], "yellow": ["yellow", "peela"],
    "pink": ["pink", "gulabi"], "brown": ["brown", "bhura"], "beige": ["beige"],
    "grey": ["grey", "gray"], "navy": ["navy", "navy blue"], "olive": ["olive", "olive green"],
    "maroon": ["maroon", "burgundy"], "tan": ["tan"], "gold": ["gold", "golden"],
    "silver": ["silver"],
}
UNSEEN_COLOUR = {"beige": ["stone"], "maroon": ["merlot"], "grey": ["pewter"], "navy": ["ink"], "white": ["bone"],
                 "green": ["jade"], "red": ["brick"]}
LETTER = {"XS": ["XS", "extra small", "size XS"], "S": ["S", "small", "size S", "S size"],
          "M": ["M", "medium", "size M", "M size"], "L": ["L", "large", "size L", "L size"],
          "XL": ["XL", "extra large", "size XL"], "XXL": ["XXL", "2XL", "double XL", "size XXL"]}
NUMW = {6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven"}
HI_NUMW = {6: "chhe", 7: "saat", 8: "aath", 9: "nau", 10: "das", 11: "gyarah"}
OPEN = ["", "", "I need", "show me", "looking for", "can you find me", "hi, I want", "do you have",
        "get me", "I'm looking for", "I'd like", "any chance you have", "please find", "help me find",
        "I am searching for", "need a"]
HI_OPEN = ["mujhe", "mere liye", "kya aapke paas", "bhaiya, dikhao", "ek"]
FILL = ["", "", "", "for my brother", "for office", "as a gift", "please", "thanks", "if you have it",
        "need it this week", "nothing too flashy", "for the gym", "for a wedding", "thank you",
        "for my sister", "for daily use", "something comfy", "ASAP"]
HI_FILL = ["chahiye", "milega?", "dikhao na", "hai kya?", "chahiye please"]
CORR = ["oops,", "sorry,", "no wait,", "I mean", "actually,", "make that", "no no,", "wait, I meant",
        "sorry, I meant", "no, change that to", "or rather", "scratch that,", "hold on, make it",
        "my bad,", "on second thought,"]
LATE = ["oh, and", "also,", "and make sure it's", "one more thing,", "oh and it has to be", "and"]

# --cues2: correction cues, late-constraint openers and size phrasings that appear nowhere in the
# agent's code or the other test sets (held out, to measure how the gate copes with unknown cues).
CORR2 = ["let me correct that,", "change of plan,", "no hang on,", "uh, I misspoke,", "wait wait,", "hmm no,",
         "err, rather", "one sec, make it", "not that, I want", "eh, sorry,", "actually no,", "nahi yaar,",
         "correction:", "ugh, I meant", "oh no,", "let me fix that,", "my mistake,", "rewind,"]
LATE2 = ["btw,", "and it should be", "plus", "also it needs to be", "and oh,", "last thing,"]
SIZE2_NUM = ["my size is {w}", "I wear a {w}", "size: {v}", "UK size {v}", "{v} number", "size no. {v}"]
SIZE2_WAIST = ["waist size {v}", "{v} inch waist", "{v} waist"]
SIZE2_LETTER = ["size is {v}", "{v} please", "{v} size", "{v} fit"]
CUES2 = False

EN_TENS = {2: "twenty", 3: "thirty", 4: "forty", 5: "fifty", 6: "sixty", 7: "seventy", 8: "eighty", 9: "ninety"}
EN_UNITS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven",
            "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
HI_UNITS = {1: "ek", 2: "do", 3: "teen", 4: "chaar", 5: "paanch", 6: "chhe", 7: "saat", 8: "aath", 9: "nau",
            10: "das", 11: "gyarah", 12: "barah", 15: "pandrah", 17: "satrah"}


def en_words(v):
    def under100(x):
        if x < 20:
            return EN_UNITS[x]
        return EN_TENS[x // 10] + ("" if x % 10 == 0 else " " + EN_UNITS[x % 10])
    if v % 1000 == 0:
        return under100(v // 1000) + " thousand"
    if v % 100 == 0 and v < 10000 and v // 100 < 100 and v // 100 % 10 != 0:
        return under100(v // 100) + " hundred"
    th, h = divmod(v, 1000)
    s = (under100(th) + " thousand " if th else "") + (EN_UNITS[h // 100] + " hundred" if h else "")
    return s.strip()


def price_words(v, rng, hindi):
    opts = [str(v), f"{v:,}", f"₹{v}", f"rs {v}", f"Rs. {v:,}", f"{v} rupees"]
    if v % 100 == 0:
        opts += [en_words(v)]
        if v % 1000 == 0:
            opts += [f"{v // 1000}k"]
        elif v % 100 == 0 and v >= 1000:
            opts += [f"{v / 1000:g}k"]
        if v == 1500:
            opts += ["one and a half thousand"]
        if v == 2500:
            opts += ["two and a half thousand"]
    cue = rng.choice(["under", "below", "within", "max", "up to", "budget", "less than", "not more than",
                      "for under", "no more than", "at most", "budget of", "maximum"])
    if hindi and v % 100 == 0:
        hv = None
        if v % 1000 == 0 and v // 1000 in HI_UNITS:
            hv = f"{HI_UNITS[v // 1000]} hazaar"
        elif v % 1000 == 500 and v // 1000 in HI_UNITS and v > 1500:
            hv = f"saadhe {HI_UNITS[v // 1000]} hazaar"
        elif v == 1500:
            hv = rng.choice(["dedh hazaar", "pandrah sau"])
        elif v == 2500:
            hv = "dhai hazaar"
        elif v // 100 in HI_UNITS:
            hv = f"{HI_UNITS[v // 100]} sau"
        if hv:
            return f"{hv} {rng.choice(['tak', 'se kam', 'ke andar'])}"
    return f"{cue} {rng.choice(opts)}"


def size_words(size, rng, hindi, cat):
    if size in LETTER:
        return rng.choice(LETTER[size])
    n = int(size)
    if cat == "jeans":
        return rng.choice([f"waist {n}", f"{n} waist", f"size {n}", f"{n} inch waist"])
    opts = [f"size {n}", f"UK {n}", f"{n} UK", f"size {NUMW.get(n, n)}", f"size {n} UK"]
    if hindi and n in HI_NUMW:
        opts.append(f"{HI_NUMW[n]} number")
    return rng.choice(opts)


def phrase(field, value, rng, hindi, cat, unseen):
    if field == "category":
        words = CAT_WORDS[value] + (UNSEEN_CAT.get(value, []) if unseen else [])
        return rng.choice(words)
    if field == "colour":
        words = [w for w in COLOUR_WORDS[value] if hindi or w.isascii() and w not in ("kaala", "safed", "laal", "neela", "hara", "peela", "gulabi", "bhura")]
        words = words + (UNSEEN_COLOUR.get(value, []) if unseen else [])
        w = rng.choice(words)
        return rng.choice([w, f"in {w}", w])
    if field == "size":
        if CUES2 and rng.random() < 0.5:
            v = str(value)
            if v.isdigit():
                tmpl = SIZE2_WAIST if cat == "jeans" else SIZE2_NUM
                return rng.choice(tmpl).format(v=v, w=NUMW.get(int(v), v))
            return rng.choice(SIZE2_LETTER).format(v=v)
        return size_words(value, rng, hindi, cat)
    if field == "brand":
        return rng.choice([value, f"by {value}", f"from {value}", f"only {value}", f"{value} brand"]) + \
            (" ka" if hindi and rng.random() < 0.5 else "")
    if field == "max_price":
        return price_words(value, rng, hindi)


def unique(cat, filters):
    hits = [p for p in cat if all(
        (p[f] == v if f != "max_price" else p["price"] <= v) for f, v in filters.items() if v is not None)]
    return hits


def make(cat, rng, unseen):
    for _ in range(200):
        p = rng.choice(cat)
        f = {"category": p["category"], "colour": p["colour"], "size": p["size"] or None,
             "brand": p["brand"] if rng.random() < 0.8 else None, "max_price": None}
        if rng.random() < 0.75:
            step = 100 if p["price"] < 3000 else 500
            f["max_price"] = ((p["price"] + rng.choice([0, 1, 2]) * step) // step + 1) * step
        hits = unique(cat, f)
        if len(hits) == 1:
            break
    else:
        return None
    hindi = rng.random() < 0.15
    tags = ["code_mixed"] if hindi else []
    order = [k for k in ("colour", "brand", "category", "size", "max_price") if f[k] is not None]
    rng.shuffle(order)
    if "category" in order and rng.random() < 0.6:          # people usually name the thing early
        order.remove("category"); order.insert(rng.randint(0, min(2, len(order))), "category")
    parts = []
    kind = rng.random()
    late_field = order[-1] if kind < 0.17 and len(order) > 2 else None
    corr_field = rng.choice(order) if 0.17 <= kind < 0.37 else None
    corr_end = corr_field is not None and rng.random() < 0.5
    body = [o for o in order if o != late_field]
    wrong_value = None
    if corr_field:
        alts = {"colour": sorted(COLOUR_WORDS), "brand": sorted({r["brand"] for r in cat}),
                "size": sorted({r["size"] for r in cat if r["size"] and (r["size"].isdigit() == str(f["size"]).isdigit())}),
                "category": sorted(CAT_WORDS), "max_price": [f["max_price"] + 500, max(200, f["max_price"] - 300)] if f["max_price"] else []}[corr_field]
        alts = [a for a in alts if a != f[corr_field]]
        if f["category"] in ("jeans",) and corr_field == "size":
            alts = [a for a in alts if a.isdigit() and int(a) > 20]
        if alts:
            wrong_value = rng.choice(alts)
        else:
            corr_field = None
    if corr_field:
        tags.append("correction")
    for o in body:
        if o == corr_field and not corr_end:
            parts.append(phrase(o, wrong_value, rng, hindi, f["category"], unseen))
            parts.append(rng.choice(CORR2 if CUES2 else CORR) if not hindi else rng.choice((CORR2 if CUES2 else CORR) + ["nahi,", "matlab"]))
            parts.append(phrase(o, f[o], rng, hindi, f["category"], unseen))
        elif o == corr_field:
            parts.append(phrase(o, wrong_value, rng, hindi, f["category"], unseen))
        else:
            parts.append(phrase(o, f[o], rng, hindi, f["category"], unseen))
        if rng.random() < 0.3:
            parts[-1] += ","
    if corr_field and corr_end:
        parts[-1] = parts[-1].rstrip(",") + rng.choice([".", ",", ""])
        parts.append(rng.choice(CORR2 if CUES2 else CORR))
        parts.append(phrase(corr_field, f[corr_field], rng, hindi, f["category"], unseen))
    if late_field:
        tags.append("late_constraint")
        parts[-1] = parts[-1].rstrip(",") + rng.choice([".", ",", ""])
        parts.append(rng.choice(LATE2 if CUES2 else LATE))
        parts.append(phrase(late_field, f[late_field], rng, hindi, f["category"], unseen))
    opener = rng.choice(HI_OPEN if hindi else OPEN)
    fill = rng.choice(HI_FILL if hindi else FILL)
    text = " ".join(x for x in [opener, *parts, fill] if x).replace(" ,", ",")
    words = text.split()
    return {"text": text, "words": words, "filters": f, "target": p["product_id"], "tags": tags}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=600)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--unseen", action="store_true")
    ap.add_argument("--cues2", action="store_true", help="held-out correction cues and size phrasings")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    global CUES2
    CUES2 = a.cues2
    rng = random.Random(a.seed)
    cat = load_catalogue()
    out = []
    while len(out) < a.n:
        r = make(cat, rng, a.unseen)
        if r:
            r["id"] = f"stress-{len(out) + 1:04d}"
            out.append(r)
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        for r in out:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("wrote", len(out), "requests to", a.out)


if __name__ == "__main__":
    main()
