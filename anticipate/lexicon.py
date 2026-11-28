"""Vocabulary: how shoppers say each filter value.

Built once from the catalogue's own values (brands, colours, categories, sizes) plus hand-written
synonym tables for English, Indian English and romanised Hindi. Nothing here reads requests or
test data.

Ambiguous words map to a *set* of values ("shoes" -> running shoes or sneakers). A set is always
safe: it keeps every product the shopper might mean, so it can delay a commit but never cause a
wrong one.
"""

# ---- categories -------------------------------------------------------------------------------
# Single words that name a category on their own.
CATEGORY_WORDS = {
    "sneakers": {"sneakers"}, "sneaker": {"sneakers"},
    "runners": {"running shoes"}, "runner": {"running shoes"},
    "shoes": {"running shoes", "sneakers"}, "shoe": {"running shoes", "sneakers"},
    "trainers": {"running shoes", "sneakers"}, "kicks": {"sneakers"},
    "sandals": {"sandals"}, "sandal": {"sandals"}, "slides": {"sandals"}, "slide": {"sandals"},
    "floaters": {"sandals"}, "floater": {"sandals"}, "flipflops": {"sandals"}, "slippers": {"sandals"},
    "chappal": {"sandals"}, "chappals": {"sandals"}, "sliders": {"sandals"},
    "hoodie": {"hoodies"}, "hoodies": {"hoodies"}, "hoody": {"hoodies"}, "sweatshirt": {"hoodies"},
    "sweatshirts": {"hoodies"},
    "tee": {"t-shirts"}, "tees": {"t-shirts"}, "tshirt": {"t-shirts"}, "tshirts": {"t-shirts"},
    "t-shirt": {"t-shirts"}, "t-shirts": {"t-shirts"}, "tshirts.": {"t-shirts"},
    "shirt": {"shirts"}, "shirts": {"shirts"},
    "trackpants": {"track pants"}, "trackpant": {"track pants"}, "joggers": {"track pants"},
    "jogger": {"track pants"}, "sweatpants": {"track pants"}, "trackies": {"track pants"},
    "lowers": {"track pants"},
    "jeans": {"jeans"}, "denims": {"jeans"}, "denim": {"jeans"},
    "backpack": {"backpacks"}, "backpacks": {"backpacks"}, "rucksack": {"backpacks"},
    "rucksacks": {"backpacks"}, "bagpack": {"backpacks"}, "daypack": {"backpacks"},
    "cap": {"caps"}, "caps": {"caps"}, "hat": {"caps"},
    "watch": {"watches"}, "watches": {"watches"}, "wristwatch": {"watches"}, "ghadi": {"watches"},
    "timepiece": {"watches"},
    "headphones": {"headphones"}, "headphone": {"headphones"}, "headset": {"headphones"},
    "headsets": {"headphones"}, "earphones": {"headphones"}, "earbuds": {"headphones"},
    "headphone": {"headphones"},
    "wallet": {"wallets"}, "wallets": {"wallets"}, "billfold": {"wallets"}, "purse": {"wallets"},
    "kurta": {"kurtas"}, "kurtas": {"kurtas"}, "kurti": {"kurtas"}, "kurtis": {"kurtas"},
    "dress": {"dresses"}, "dresses": {"dresses"}, "frock": {"dresses"}, "gown": {"dresses"},
    "jacket": {"jackets"}, "jackets": {"jackets"}, "windcheater": {"jackets"}, "bomber": {"jackets"},
    "parka": {"jackets"}, "windbreaker": {"jackets"}, "puffer": {"jackets"},
    "snapback": {"caps"}, "jean": {"jeans"}, "flipflop": {"sandals"}, "kurtaa": {"kurtas"},
    "tshirt.": {"t-shirts"}, "teeshirt": {"t-shirts"}, "polo": {"t-shirts", "shirts"},
    "rucksac": {"backpacks"}, "knapsack": {"backpacks"}, "wristwatches": {"watches"},
    "earbud": {"headphones"}, "headgear": set(), "cardholder": {"wallets"},
}
CATEGORY_WORDS.update({
    "pullover": {"hoodies"}, "pullovers": {"hoodies"}, "zipper": {"hoodies", "jackets"},
    "crewneck": {"t-shirts"}, "henley": {"t-shirts"}, "oxford": {"shirts"}, "flannel": {"shirts"},
    "onepiece": {"dresses"}, "sundress": {"dresses"}, "maxi": {"dresses"}, "midi": {"dresses"},
    "flip-flops": {"sandals"}, "flipflops": {"sandals"}, "outerwear": {"jackets"}, "coat": {"jackets"},
    "shacket": {"jackets"}, "gilet": {"jackets"}, "beanie": {"caps"}, "smartwatch": {"watches"},
    "chronograph": {"watches"}, "buds": {"headphones"}, "airpods": {"headphones"}, "cans": {"headphones"},
    "moneyclip": {"wallets"}, "pyjama": set(), "kurtha": {"kurtas"}, "kurtaset": {"kurtas"},
    "hoodi": {"hoodies"}, "tshrt": {"t-shirts"}, "jens": {"jeans"}, "snickers": {"sneakers"},
    "sneeker": {"sneakers"}, "sneekers": {"sneakers"}, "bagpacks": {"backpacks"}, "joger": {"track pants"},
    "jogers": {"track pants"}, "chappal": {"sandals"}, "juttis": set(),
})
CATEGORY_WORDS = {k: v for k, v in CATEGORY_WORDS.items() if v}

# Two-word phrases. The first word alone is "pending": it waits for the next word.
# second-word -> category, for each first word. "*" is what the first word means if the next
# word is anything else (None: it means nothing on its own).
CATEGORY_PHRASES = {
    "running": ({"shoes": {"running shoes"}, "shoe": {"running shoes"}, "sneakers": {"running shoes"},
                 "sneaker": {"running shoes"}, "trainers": {"running shoes"}}, None),
    "jogging": ({"shoes": {"running shoes"}, "shoe": {"running shoes"}, "sneakers": {"running shoes"},
                 "pants": {"track pants"}, "bottoms": {"track pants"}}, None),
    "sports": ({"shoes": {"running shoes", "sneakers"}, "shoe": {"running shoes", "sneakers"}}, None),
    "casual": ({"shoes": {"sneakers"}, "shoe": {"sneakers"}, "sneakers": {"sneakers"},
                "shirt": {"shirts"}, "shirts": {"shirts"}}, None),
    "t": ({"shirt": {"t-shirts"}, "shirts": {"t-shirts"}}, None),
    "hooded": ({"sweatshirt": {"hoodies"}, "sweatshirts": {"hoodies"}, "jacket": {"jackets"},
                "top": {"hoodies"}}, {"hoodies"}),
    "bag": ({"pack": {"backpacks"}}, {"backpacks", "wallets"}),
    "laptop": ({"bag": {"backpacks"}, "backpack": {"backpacks"}}, None),
    "school": ({"bag": {"backpacks"}}, None),
    "wrist": ({"watch": {"watches"}}, None),
    "flip": ({"flops": {"sandals"}}, None),
    "baseball": ({"cap": {"caps"}}, None),
    "pair": ({"of": None}, None),       # "pair of jeans": the next word decides
    "tee": ({"shirt": {"t-shirts"}, "shirts": {"t-shirts"}}, {"t-shirts"}),
    "back": ({"pack": {"backpacks"}}, None),
    "card": ({"holder": {"wallets"}, "wallet": {"wallets"}}, None),
    "polo": ({"shirt": {"t-shirts", "shirts"}, "tshirt": {"t-shirts"}, "t-shirt": {"t-shirts"},
              "tee": {"t-shirts"}}, {"t-shirts", "shirts"}),
    "over": ({"ear": {"headphones"}}, None),
    "button": ({"down": {"shirts"}}, None),
    "formal": ({"shirt": {"shirts"}, "shirts": {"shirts"}}, None),
    "sweat": ({"pants": {"track pants"}, "shirt": {"hoodies"}}, None),
    "lifestyle": ({"shoes": {"sneakers"}, "sneakers": {"sneakers"}}, None),
    "canvas": ({"shoes": {"sneakers"}, "sneakers": {"sneakers"}}, None),
    "denim": ({"jacket": {"jackets"}, "shirt": {"shirts"}, "jeans": {"jeans"}, "pants": {"jeans"}}, {"jeans"}),
    "open": ({"shoes": {"sandals"}, "toe": {"sandals"}, "footwear": {"sandals"}}, None),
    "peak": ({"cap": {"caps"}}, None),
    "money": ({"clip": {"wallets"}}, None),
    "crew": ({"neck": {"t-shirts"}}, None),
    "round": ({"neck": {"t-shirts"}}, None),
    "v": ({"neck": {"t-shirts"}}, None),
    "street": ({"shoes": {"sneakers"}, "sneakers": {"sneakers"}}, None),
    "skate": ({"shoes": {"sneakers"}}, None),
    "marathon": ({"shoes": {"running shoes"}, "sneakers": {"running shoes"}}, {"running shoes"}),
    "road": ({"shoes": {"running shoes"}, "running": {"running shoes"}}, None),
    "racing": ({"shoes": {"running shoes"}}, None),
    "training": ({"shoes": {"running shoes", "sneakers"}}, None),
    "gym": ({"pants": {"track pants"}, "shoes": {"running shoes", "sneakers"}, "bag": {"backpacks"},
             "joggers": {"track pants"}}, None),
    "zip": ({"hoodie": {"hoodies"}, "up": {"hoodies", "jackets"}, "jacket": {"jackets"}}, None),
    "ethnic": ({"top": {"kurtas"}, "kurta": {"kurtas"}, "wear": {"kurtas"}}, {"kurtas"}),
    "tracksuit": ({"bottoms": {"track pants"}, "pants": {"track pants"}, "jacket": {"jackets"}}, None),
    "track": ({"pants": {"track pants"}, "pant": {"track pants"}, "bottoms": {"track pants"}}, None),
    "in": ({"ear": {"headphones"}}, None),
    "one": ({"piece": {"dresses"}}, None),
    "wireless": ({"headphones": {"headphones"}, "earphones": {"headphones"}, "headset": {"headphones"}}, None),
    "phone": ({"cover": set()}, None),
    "night": ({"dress": {"dresses"}}, None),
}
CATEGORY_PHRASES = {k: ({a: (b if b else None) for a, b in t.items()}, d) for k, (t, d) in CATEGORY_PHRASES.items()}
# "track" and "in"/"one" also have other jobs; the phrase only fires on its exact second word.
SOFT_PHRASES = {"in", "one", "v", "phone", "night", "road", "training", "gym", "open", "money", "round"}
# Words that, when they come right after a category word, mean the phrase was something else.
# ("shirt dress" is a dress; "shoe" in "shoe size" is not a category mention.)
CATEGORY_BREAKERS = {"size", "number"}

# ---- colours ----------------------------------------------------------------------------------
COLOUR_WORDS = {
    "black": {"black"}, "white": {"white"}, "red": {"red"}, "blue": {"blue"}, "green": {"green"},
    "yellow": {"yellow"}, "pink": {"pink"}, "brown": {"brown"}, "beige": {"beige"},
    "grey": {"grey"}, "gray": {"grey"}, "navy": {"navy"}, "olive": {"olive"}, "maroon": {"maroon"},
    "tan": {"tan"}, "gold": {"gold"}, "golden": {"gold"}, "silver": {"silver"}, "silvery": {"silver"},
    "burgundy": {"maroon"}, "wine": {"maroon"}, "charcoal": {"grey"}, "cream": {"beige"},
    "khaki": {"beige", "olive"}, "camel": {"tan"}, "rose": {"pink"}, "mustard": {"yellow"},
    "chrome": {"silver"}, "cyan": {"blue"}, "crimson": {"red"}, "scarlet": {"red"},
    # Hindi (romanised)
    "kaala": {"black"}, "kala": {"black"}, "kaali": {"black"}, "kali": {"black"}, "kaale": {"black"},
    "safed": {"white"}, "safaid": {"white"}, "laal": {"red"}, "lal": {"red"},
    "neela": {"blue"}, "neeli": {"blue"}, "nila": {"blue"}, "neele": {"blue"}, "hara": {"green"},
    "hari": {"green"}, "hare": {"green"}, "peela": {"yellow"}, "peeli": {"yellow"}, "pila": {"yellow"},
    "gulabi": {"pink"}, "bhura": {"brown"}, "bhoora": {"brown"}, "bhuri": {"brown"},
    "sunehra": {"gold"}, "sunehri": {"gold"}, "chandi": {"silver"}, "chaandi": {"silver"},
    "mehroon": {"maroon"}, "mehrun": {"maroon"}, "aasmani": {"blue"}, "asmani": {"blue"},
    # less common English colour names, each mapped to every catalogue colour it could mean
    "midnight": {"navy"}, "indigo": {"navy", "blue"}, "cobalt": {"blue"}, "sapphire": {"blue"},
    "azure": {"blue"}, "denim-blue": {"blue"}, "teal": {"blue", "green"}, "turquoise": {"blue"},
    "sand": {"beige"}, "sandy": {"beige"}, "nude": {"beige"}, "ivory": {"white", "beige"},
    "offwhite": {"white", "beige"}, "off-white": {"white", "beige"}, "ecru": {"beige"},
    "ash": {"grey"}, "slate": {"grey"}, "graphite": {"grey"}, "smoke": {"grey"}, "steel": {"silver", "grey"},
    "metallic": {"silver"}, "platinum": {"silver"}, "champagne": {"gold"},
    "oxblood": {"maroon"}, "plum": {"maroon"}, "cherry": {"red"}, "ruby": {"red"}, "rust": {"brown", "red"},
    "chocolate": {"brown"}, "coffee": {"brown"}, "chestnut": {"brown"}, "mocha": {"brown"},
    "cognac": {"tan", "brown"}, "caramel": {"tan"}, "lemon": {"yellow"}, "emerald": {"green"},
    "mint": {"green"}, "lime": {"green"}, "sage": {"green", "olive"}, "army": {"olive"},
    "blush": {"pink"}, "magenta": {"pink"}, "fuchsia": {"pink"}, "peach": {"pink"},
    "dhoosar": {"grey"}, "sleti": {"grey"}, "kaththai": {"brown"}, "baadami": {"beige", "tan"},
    "badami": {"beige", "tan"}, "malai": {"beige"},
}
# Colour word followed by one of these is a single colour ("navy blue" is navy, not blue).
COLOUR_ATTACH = {"navy": {"blue"}, "olive": {"green"}, "wine": {"red"}, "rose": {"pink", "gold"},
                 "maroon": {"red"}, "charcoal": {"grey", "gray"}, "golden": {"yellow"},
                 "midnight": {"blue"}, "army": {"green"}, "cobalt": {"blue"}, "sapphire": {"blue"},
                 "emerald": {"green"}, "lemon": {"yellow"}, "cherry": {"red"}, "ash": {"grey", "gray"},
                 "slate": {"grey", "gray"}, "steel": {"grey", "gray"}, "chocolate": {"brown"},
                 "mint": {"green"}, "lime": {"green"}, "indigo": {"blue"}}
# Modifier + colour.
COLOUR_MODIFIED = {("dark", "blue"): {"navy", "blue"}, ("light", "blue"): {"blue"},
                   ("sky", "blue"): {"blue"}, ("royal", "blue"): {"blue"},
                   ("dark", "green"): {"green", "olive"}, ("army", "green"): {"olive"},
                   ("off", "white"): {"white", "beige"}, ("dark", "red"): {"maroon", "red"},
                   ("light", "brown"): {"tan", "brown", "beige"}, ("dark", "brown"): {"brown"},
                   ("light", "grey"): {"grey"}, ("dark", "grey"): {"grey"},
                   ("light", "gray"): {"grey"}, ("dark", "gray"): {"grey"},
                   ("baby", "pink"): {"pink"}, ("hot", "pink"): {"pink"},
                   ("jet", "black"): {"black"}, ("pitch", "black"): {"black"}, ("snow", "white"): {"white"},
                   ("bottle", "green"): {"green", "olive"}, ("forest", "green"): {"green", "olive"},
                   ("rose", "gold"): {"gold", "pink"}, ("dark", "navy"): {"navy"}, ("deep", "blue"): {"navy", "blue"},
                   ("light", "pink"): {"pink"}, ("pale", "pink"): {"pink"}, ("bright", "red"): {"red"},
                   ("dark", "maroon"): {"maroon"}, ("deep", "red"): {"maroon", "red"},
                   ("pure", "white"): {"white"}, ("dark", "olive"): {"olive"}, ("light", "beige"): {"beige"}}
COLOUR_MODIFIERS = {a for a, _ in COLOUR_MODIFIED}

# ---- sizes ------------------------------------------------------------------------------------
LETTER_SIZES = {"xs": "XS", "s": "S", "m": "M", "l": "L", "xl": "XL", "xxl": "XXL", "2xl": "XXL"}
SIZE_WORDS = {"small": "S", "medium": "M", "large": "L", "big": None, "extra-large": "XL", "extra-small": "XS",
              "x-large": "XL", "xx-large": "XXL", "x-small": "XS"}
EXTRA_SIZES = {"small": "XS", "large": "XL", "xl": "XXL"}          # "extra small", "extra XL"
DOUBLE_SIZES = {"xl": "XXL", "extra": None, "large": "XXL"}         # "double XL"
SIZE_CUES = {"size", "uk", "waist", "number", "no", "sized", "us", "eu"}

# ---- numbers ----------------------------------------------------------------------------------
EN_UNITS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
            "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
            "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
            "nineteen": 19, "a": 1}
EN_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fourty": 40, "fifty": 50, "sixty": 60,
           "seventy": 70, "eighty": 80, "ninety": 90}
HI_NUMS = {"ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6,
           "chhah": 6, "che": 6, "saat": 7, "sat": 7, "aath": 8, "ath": 8, "nau": 9, "das": 10,
           "gyarah": 11, "gyaarah": 11, "barah": 12, "baarah": 12, "terah": 13, "chaudah": 14,
           "pandrah": 15, "pandra": 15, "solah": 16, "satrah": 17, "satra": 17, "atharah": 18,
           "athara": 18, "unnis": 19, "bees": 20, "pachees": 25, "pachchis": 25, "tees": 30,
           "chalis": 40, "pachas": 50}
HI_FRACTIONS = {"saadhe": 0.5, "sadhe": 0.5, "sawa": 0.25, "paune": -0.25}
HI_FIXED = {"dedh": 1.5, "dhai": 2.5, "dhaai": 2.5, "adhai": 2.5}
MULTIPLIERS = {"hundred": 100, "thousand": 1000, "k": 1000, "grand": 1000, "lakh": 100000,
               "sau": 100, "hazaar": 1000, "hazar": 1000, "hajar": 1000, "hajaar": 1000}

# ---- price cues -------------------------------------------------------------------------------
# A number after one of these is the budget. Hindi puts the cue after the number.
PRICE_CUES = {"under", "below", "within", "max", "maximum", "upto", "budget", "cheaper",
              "around", "about", "approx", "rs", "inr", "rupees", "₹", "less", "most", "than",
              "beneath", "till", "under", "budgeted", "spend", "pay", "costing"}
PRICE_PHRASES = [("up", "to"), ("not", "more", "than"), ("no", "more", "than"), ("less", "than"),
                 ("at", "most"), ("upto",), ("not", "above"), ("not", "over"), ("cheaper", "than")]
HI_PRICE_AFTER = {"tak", "se", "ke", "andar", "kam", "mein", "rupaye", "rupay", "rupees", "rs",
                  "rupee", "bucks", "inr", "budget", "max", "maximum", "tops", "ka", "ki", "wala", "wali",
                  "neeche", "niche", "only", "limit"}

# ---- corrections ------------------------------------------------------------------------------
CORRECTION_CUES = {"oops", "sorry", "wait", "actually", "rather", "nahi", "nahin", "matlab",
                   "scratch", "instead", "correction", "mean", "meant", "change", "make", "switch",
                   "hold", "bad", "err", "erm", "nope", "galti", "update", "replace", "swap", "strike",
                   "rephrase", "mistake", "retract", "back"}


# ---- build-time extension -----------------------------------------------------------------------
# tools/expand_lexicon.py asked Claude once, offline, for more ways to say each catalogue category
# and colour; the answers are in lexicon_extra.json. Merged conservatively: hand-written entries
# win, a word the parser already uses for anything else is skipped, new two-word phrases are
# "soft" (they fire only on their exact second word, so they never hold a commit back), and
# every value set is the full set the word could mean. AGENTX_NO_EXTRA=1 turns it off.
def _merge_extra():
    import json
    import os
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lexicon_extra.json")
    if os.environ.get("AGENTX_NO_EXTRA") == "1" or not os.path.exists(path):
        return 0
    with open(path, encoding="utf-8") as f:
        extra = json.load(f)
    taken = (set(CATEGORY_WORDS) | set(CATEGORY_PHRASES) | set(COLOUR_WORDS) | COLOUR_MODIFIERS
             | set(EN_UNITS) | set(EN_TENS) | set(HI_NUMS) | set(HI_FRACTIONS) | set(HI_FIXED)
             | set(MULTIPLIERS) | PRICE_CUES | HI_PRICE_AFTER | CORRECTION_CUES | SIZE_CUES
             | set(LETTER_SIZES) | set(SIZE_WORDS) | {"extra", "double", "triple", "pair", "of", "and",
                                                      "or", "not", "no", "with", "for", "the", "a", "an"})
    cats, cols = extra.get("category", {}), extra.get("colour", {})
    both = set(cats) & set(cols)
    added = 0
    for phrase, vals in cats.items():
        ws = phrase.replace("-", " ").split()
        if phrase in both or not vals:
            continue
        if len(ws) == 1 and phrase not in taken:
            CATEGORY_WORDS[phrase] = set(vals); added += 1
        elif len(ws) == 2:
            a, b = ws
            if a in CATEGORY_PHRASES:
                table = CATEGORY_PHRASES[a][0]
                if b not in table:
                    table[b] = set(vals); added += 1
            elif a not in taken:
                CATEGORY_PHRASES[a] = ({b: set(vals)}, None)
                SOFT_PHRASES.add(a); added += 1
    for phrase, vals in cols.items():
        ws = phrase.split()
        if phrase in both or not vals:
            continue
        if len(ws) == 1 and phrase not in taken:
            COLOUR_WORDS[phrase] = set(vals); added += 1
        elif len(ws) == 2 and ws[1] in COLOUR_WORDS and (ws[0], ws[1]) not in COLOUR_MODIFIED:
            a, b = ws
            if a in COLOUR_WORDS or a not in taken:
                COLOUR_MODIFIED[(a, b)] = set(vals) | COLOUR_WORDS[b]
                if a not in COLOUR_WORDS:
                    COLOUR_MODIFIERS.add(a)
                added += 1
    return added


EXTRA_ADDED = _merge_extra()
