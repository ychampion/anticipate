"""Incremental request parser.

parse(words, final) reads the words heard so far and returns, for each filter, the set of values
that are still possible. Three rules make it safe to act on a partial request:

1. Last mention wins. A correction ("black, no wait, white") or a late constraint simply mentions
   the field again, so every field keeps its most recent value.
2. Open phrases stay loose. A phrase that the next word could still change ("running ...",
   "under one thousand ...", "extra ...") contributes the union of everything it could become,
   so the candidate set is always a superset of the truth.
3. Ambiguous words give sets ("shoes" -> {running shoes, sneakers}), never a guess.
"""
import math
import re
from dataclasses import dataclass, field

from . import lexicon as L

FIELDS = ("category", "colour", "size", "brand")
INF = float("inf")
# words before "no" that make it a correction ("wait no black"), not a negation ("no black")
SOFT_CUES = {"no", "wait", "oh", "sorry", "oops", "nahi", "arre", "hmm", "actually", "er", "um", "uh"}


@dataclass
class Token:
    raw: str
    text: str          # lower case, edge punctuation removed
    stop: bool         # the word ended with , . ! ? ; (a pause)
    rupee: bool        # it carried a ₹ sign


def tokenize(word):
    raw = word
    stop = bool(re.search(r"(?:[,.!?;—–]|--)$", raw)) and not re.search(r"\d\.\d*k?$", raw.lower())
    rupee = "₹" in raw
    neg_num = bool(re.match(r"^[₹(\[\"']*-\d", raw))
    t = raw.lower().replace("₹", "").replace("’", "'")
    t = re.sub(r"^[^\w]+|[^\w]+$", "", t)
    t = t.replace("'s", "").replace("'", "")
    if neg_num and t and t[0].isdigit():
        t = "-" + t
    return Token(raw, t, stop, rupee)


@dataclass
class Mention:
    field: str
    values: object         # set of values, or an int bound for max_price
    start: int
    end: int               # index of the last token used
    open: bool = False     # could still change with the next word
    bound: float = None    # for an open price: the loosest value it can still reach
    guess: object = None   # preferred reading; never a hard constraint


@dataclass
class Reading:
    constraints: dict      # field -> set of allowed values or None (any); max_price -> number/None
    best: dict             # field -> one value (for reporting)
    open_fields: set       # fields whose latest mention is still open
    corrections: int       # correction cues heard
    last_correction: int   # token index of the last correction cue, or -1
    excluded: dict         # field -> values the shopper ruled out ("not black")
    mentions: list = field(default_factory=list)
    restart_at: int = -1   # token index of the last "start over"/"reset", or -1
    restart_word: int = 0  # word index in original words after the last restart
    ends_value: bool = False
    addition: bool = False
    repair: str = None


class Parser:
    def __init__(self, brands, sizes, category_hints=None, dedicated_sizes=None):
        self.brands = {b.lower(): b for b in brands}
        self.category_hints = category_hints or {}
        self.dedicated_sizes = dedicated_sizes or {}
        self.brand_first = {}
        for b in brands:
            parts = b.lower().split()
            if len(parts) > 1:
                self.brand_first[parts[0]] = (parts, b)
        self.sizes = set(sizes)
        self.known_words = (set(L.CATEGORY_WORDS) | set(L.CATEGORY_PHRASES) | set(L.COLOUR_WORDS)
                            | set(L.EN_UNITS) | set(L.EN_TENS) | set(L.HI_NUMS) | set(L.MULTIPLIERS))
        self._fuzzy_cache = {}
        self._word_cache = {}

    def _preprocess_word(self, raw_w):
        cached = self._word_cache.get(raw_w)
        if cached is not None:
            return cached
        if len(self._word_cache) > 4096:
            self._word_cache.clear()
        if any(ch in raw_w for ch in ",;—– \t\n\r") or ".." in raw_w or "--" in raw_w:
            pieces = [p for seg in raw_w.split()
                      for p in re.split(r"(?<=[;—–])|(?<=--)|(?<!\d)(?<=,)(?!\d)|(?<=\.\.)(?!\.)", seg) if p]
        else:
            pieces = (raw_w,)
        out = []
        for w in pieces:
            w_s = w.strip()
            if w_s in (">", ">="):
                out.append((w, "above", False, False))
                continue
            gt = re.match(r"^>=?\s*(.+)$", w_s)
            if gt:
                out.append((w, "above", False, False))
                w = gt.group(1)
            tk = tokenize(L.romanise(w))
            base, _, suffix = tk.text.rpartition("-")
            if suffix in L.SHADE_SUFFIXES and base in L.COLOUR_WORDS:
                tk.text = base
            elif base in L.EN_TENS and 0 < L.EN_UNITS.get(suffix, 0) < 10:
                out.append((tk.raw, base, False, tk.rupee))
                tk.text = suffix
            rm = re.fullmatch(
                r"(?:(?:rs|inr)\.?)?(\d[\d,]*(?:\.\d+)?k?)-(?:(?:rs|inr)\.?)?(\d[\d,]*(?:\.\d+)?k?)",
                tk.text,
            )
            if rm:
                lo_s, hi_s = rm.group(1), rm.group(2)
                if lo_s.endswith("k") or hi_s.endswith("k") or (float(lo_s.replace(",", "")) >= 100 and float(hi_s.replace(",", "")) >= 100):
                    out.append((tk.raw, "between", False, False))
                    out.append((tk.raw, lo_s, False, tk.rupee))
                    out.append((tk.raw, "and", False, False))
                    out.append((tk.raw, hi_s, tk.stop, tk.rupee))
                    continue
            sm = re.fullmatch(r"(size|sz|uk|us|eu|waist)[:=\-]([a-z0-9]+(?:-[a-z0-9]+)?)", tk.text)
            if not sm:
                sm = re.fullmatch(r"(max|budget|under|below|min)[:=](-?\d[\d,]*(?:\.\d+)?k?)", tk.text)
            if sm:
                out.append((tk.raw, sm.group(1), False, False))
                tk = Token(tk.raw, sm.group(2), tk.stop, tk.rupee)
            m = re.fullmatch(r"(?:(?:rs|inr)\.?)?(-?\d[\d,]*(?:\.\d+)?k?)(?:rs|rupees|inr|/-)?", tk.text)
            if m and m.group(1) != tk.text:
                tk.text, tk.rupee = m.group(1), True
            elif "/-" in tk.raw and re.fullmatch(r"\d[\d,]*(?:\.\d+)?k?", tk.text):
                tk.rupee = True
            out.append((tk.raw, tk.text, tk.stop, tk.rupee))
        res = tuple(out)
        self._word_cache[raw_w] = res
        return res

    def _fuzzy_brand(self, t):
        if t not in self._fuzzy_cache:
            if len(self._fuzzy_cache) > 4096:
                self._fuzzy_cache.clear()
            close = [b for k, b in self.brands.items() if " " not in k and _edit1(t, k)]
            self._fuzzy_cache[t] = close[0] if len(close) == 1 else None
        return self._fuzzy_cache[t]

    # -- numbers ---------------------------------------------------------------------------------
    def number_at(self, toks, i, final):
        """Read a number phrase starting at toks[i].

        Returns (value, end_index, open, bound) or None. open: the phrase reaches the last word
        heard and the next word could extend it; bound: the largest value it could still become.
        """
        n = len(toks)
        t = toks[i].text
        m = re.fullmatch(r"(-?\d[\d,]*(?:\.\d+)?)(k)?", t)
        if m:
            v = float(m.group(1).replace(",", ""))
            if not math.isfinite(v) or abs(v) > 1e15:
                return None
            if m.group(2):
                v *= 1000
                if not math.isfinite(v) or abs(v) > 1e15:
                    return None
                return int(round(v)), i, False, v
            j = i
            if i + 1 < n and toks[i + 1].text in L.MULTIPLIERS and not toks[i].stop:
                v *= L.MULTIPLIERS[toks[i + 1].text]
                if not math.isfinite(v) or abs(v) > 1e15:
                    return None
                j = i + 1
                return int(round(v)), j, False, v
            is_frac = v != int(v) and 0 < v < 60
            at_end = (i == n - 1) and not final and not toks[i].stop
            if at_end and 0 <= v < 100:
                return (v if is_frac else int(v)), i, True, INF
            return (v if is_frac else int(v)), i, False, v
        # Hindi: [fraction] number multiplier, or dedh/dhai multiplier, or "number" (sizes)
        if t in L.HI_FIXED or t in L.HI_FRACTIONS or t in L.HI_NUMS:
            j, frac, base = i, 0.0, None
            if t in L.HI_FIXED:
                base = L.HI_FIXED[t]
            else:
                if t in L.HI_FRACTIONS:
                    frac = L.HI_FRACTIONS[t]
                    j += 1
                    if j >= n:
                        return (None, j - 1, True, INF) if not final else None
                if toks[j].text not in L.HI_NUMS:
                    return None
                base = L.HI_NUMS[toks[j].text] + frac
            if j + 1 >= n:
                if not final and not toks[j].stop:
                    return None, j, True, INF
                return (int(base), j, False, base) if base == int(base) and t not in ("do", "che") else None
            mult = toks[j + 1].text
            if mult in L.MULTIPLIERS and L.MULTIPLIERS[mult] >= 100:
                v = base * L.MULTIPLIERS[mult]
                end = j + 1
                # "teen hazaar paanch sau" = 3500
                if (end + 2 < n and toks[end + 1].text in L.HI_NUMS
                        and toks[end + 2].text in ("sau",) and not toks[end].stop):
                    v += L.HI_NUMS[toks[end + 1].text] * 100
                    end += 2
                is_open = end == n - 1 and not final and not toks[end].stop and L.MULTIPLIERS[mult] >= 1000
                return int(round(v)), end, is_open, v + 999 if is_open else v
            if mult == "number" or (mult == "no" and "." in toks[j + 1].raw):
                sval = int(base) if base == int(base) else base
                return ("size", sval), j + 1, False, None
            return None
        # English words
        if t in L.EN_UNITS or t in L.EN_TENS:
            if t == "a" and not (i + 1 < n and toks[i + 1].text in ("hundred", "thousand")):
                return None
            total, cur, j, last_mult = 0, 0, i, None
            while j < n:
                w = toks[j].text
                if w == "a" and j > i and j + 1 < n and toks[j + 1].text in ("half", "hundred", "thousand"):
                    pass                                # "and a half"
                elif w in L.EN_UNITS and not (w == "a" and j > i):
                    cur += L.EN_UNITS[w]
                elif w in L.EN_TENS:
                    cur += L.EN_TENS[w]
                elif w in ("hundred",):
                    cur = (cur or 1) * 100
                    last_mult = 100
                elif w in ("thousand", "k", "grand"):
                    total += (cur or 1) * 1000
                    cur = 0
                    last_mult = 1000
                elif w == "and" and j > i and j + 1 < n and (toks[j + 1].text in L.EN_UNITS | L.EN_TENS or toks[j + 1].text == "a"):
                    pass
                elif w == "half" and j > i and toks[j - 1].text in ("a", "and"):
                    cur += 0.5                      # "two and a half thousand" = 2500
                elif w == "point" and j + 1 < n and toks[j + 1].text in L.EN_UNITS and toks[j + 1].text != "a":
                    cur += L.EN_UNITS[toks[j + 1].text] / 10   # "two point five k"
                    j += 1
                else:
                    break
                if toks[j].stop:
                    j += 1
                    break
                j += 1
            end = j - 1
            raw_v = total + cur
            v = raw_v if (last_mult is None and raw_v != int(raw_v)) else int(round(raw_v))
            reaches_end = end == n - 1 and not final and not toks[end].stop
            if not reaches_end:
                return v, end, False, v
            if last_mult is None:
                return v, end, True, INF                # "seven ..." could be 7, 700, 7000
            if last_mult == 1000 and cur == 0:
                return v, end, True, v + 999            # "one thousand ..." up to 1999
            if last_mult == 100:
                return v, end, True, v + 99             # "fifteen hundred ..." up to 1599
            return v, end, True, INF
        return None

    # -- the main pass ---------------------------------------------------------------------------
    def parse(self, words, final=False):
        toks, tok_word, carry = [], [], False
        for wi, raw_w in enumerate(words):
            for raw, text, stop, rupee in self._preprocess_word(raw_w):
                if not text:
                    carry = carry or rupee            # a lone "₹" belongs to the next word
                    if stop and toks:
                        toks[-1].stop = True
                    continue
                if carry:
                    rupee, carry = True, False
                toks.append(Token(raw, text, stop, rupee))
                tok_word.append(wi)
        n = len(toks)
        mentions, excluded = [], {f: set() for f in FIELDS}
        corrections, last_corr, restart_at, restart_word = 0, -1, -1, 0
        used = set()          # token indexes consumed by a number phrase
        negated_pos = set()   # token indexes that were negated ("avoid Pacevo and Strydo")

        def nxt(i):
            return toks[i + 1].text if i + 1 < n else None

        def is_last(i):
            return i == n - 1 and not final

        def add_mention(m):
            if not m.open and m.values is not None and m.field in excluded:
                excluded[m.field] -= m.values
            mentions.append(m)

        def add_excluded(f, vals, pos):
            excluded[f] |= vals
            negated_pos.add(pos)
            # If the shopper negates the value they just asked for ("black ..., actually not black"),
            # release that field instead of leaving a self-contradiction.
            prev_m = [m for m in mentions if m.field == f and not m.open]
            if prev_m and prev_m[-1].values is not None and prev_m[-1].values <= excluded[f]:
                mentions.append(Mention(f, None, pos, pos))

        def negated(i):
            """'not black', 'except Pacevo', 'anything but red', 'no black' (without a pause)."""
            saw_verb = False
            for back in (1, 2, 3, 4):
                k = i - back
                if k < 0:
                    break
                w = toks[k].text
                if toks[k].stop:
                    break
                if w in ("and", "or", "nor") and back == 1 and k - 1 in negated_pos and not toks[k - 1].stop:
                    return True
                if w == "of" and k > 0 and toks[k - 1].text == "instead" and not toks[k - 1].stop:
                    return True
                if w == "but":
                    # "anything but red" rules red out; "size 9 but in red" asks for it
                    return k > 0 and toks[k - 1].text in ("anything", "everything", "any", "all")
                if w in ("not", "except", "without", "excluding", "avoid", "never"):
                    if w == "not" and k + 1 < n and toks[k + 1].text in ("more", "above", "over"):
                        return False
                    return True
                if w in ("dont", "cant", "wont") and saw_verb:
                    return True
                if w == "no" and back == 1 and not (k > 0 and toks[k - 1].text in SOFT_CUES):
                    return True
                if w in ("want", "like", "need", "show", "get", "give"):
                    saw_verb = True
                    continue
                if w not in ("in", "from", "by", "the", "a", "any", "size", "sz", "uk", "waist", "colour", "color", "brand"):
                    break
            return False

        i = 0
        while i < n:
            tk, t = toks[i], toks[i].text
            # correction cues
            if t in L.CORRECTION_CUES or (t == "no" and (tk.stop or nxt(i) == "no")) or \
               (t == "i" and nxt(i) in ("mean", "meant")) or (t == "or" and nxt(i) == "rather"):
                if t in ("mean", "meant", "rather") or t in ("change", "make") and nxt(i) in ("that", "it", None):
                    corrections += 1; last_corr = i
                elif t == "no" and i and (
                    toks[i - 1].text in ("size", "sz")
                    or ("." in tk.raw and not toks[i - 1].stop and (
                        toks[i - 1].text in self.sizes or toks[i - 1].text in L.EN_UNITS or toks[i - 1].text in L.HI_NUMS))
                ):
                    pass                                    # "size no. 9" or "9 no." is "number 9"
                elif t == "instead":
                    corrections += 1
                    # "make it XL instead" follows its replacement; only hold mid-stream if unresolved
                    already_resolved = last_corr >= 0 and any(m.start > last_corr and not m.open for m in mentions)
                    if not final and nxt(i) != "of" and not already_resolved:
                        last_corr = i
                elif t in ("oops", "sorry", "wait", "actually", "nahi", "nahin", "matlab", "scratch",
                           "correction", "nope", "galti", "err", "erm", "rephrase", "mistake",
                           "retract") or t == "no" or \
                        (t == "strike" and nxt(i) in ("that", "it")) or \
                        (t == "back" and i >= 2 and toks[i - 2].text == "take") or \
                        (t == "switch" and nxt(i) in ("to", "it", "that")) or \
                        (t == "hold" and nxt(i) == "on") or (t == "bad" and i and toks[i - 1].text == "my"):
                    corrections += 1; last_corr = i
            # "start over", "cancel that": everything said before no longer holds
            if (t == "start" and nxt(i) in ("over", "again", "afresh")) or t == "reset" or \
               (t in ("cancel", "scrap", "discard") and nxt(i) in ("that", "everything", "all", "it", "this")) or \
               (t == "forget" and nxt(i) in ("everything", "all", "it", "that")) or \
               (t == "scratch" and nxt(i) in ("everything", "all")):
                mentions.clear()
                for f in excluded:
                    excluded[f].clear()
                negated_pos.clear()
                corrections += 1; last_corr = i
                restart_at = i if t == "reset" else i + 1
                restart_word = tok_word[min(restart_at, n - 1)] + 1
            if i in used:
                i += 1
                continue

            # slash alternatives: "black/navy", "M/L" -> union of both values
            if "/" in t and "/-" not in tk.raw:
                parts = [p for p in t.split("/") if p]
                if len(parts) >= 2:
                    if all(p in L.COLOUR_WORDS for p in parts):
                        vals = set().union(*(L.COLOUR_WORDS[p] for p in parts))
                        add_excluded("colour", vals, i) if negated(i) else add_mention(Mention("colour", vals, i, i))
                        i += 1; continue
                    if all(p in L.LETTER_SIZES or p in L.SIZE_WORDS or p in self.sizes for p in parts):
                        vals = {L.LETTER_SIZES.get(p) or L.SIZE_WORDS.get(p) or p for p in parts}
                        vals.discard(None)
                        if vals:
                            add_excluded("size", vals, i) if negated(i) else add_mention(Mention("size", vals, i, i))
                            i += 1; continue
                    if all(p in L.CATEGORY_WORDS for p in parts):
                        vals = set().union(*(L.CATEGORY_WORDS[p] for p in parts))
                        add_excluded("category", vals, i) if negated(i) else add_mention(Mention("category", vals, i, i))
                        i += 1; continue
                    if all(p in self.brands for p in parts):
                        vals = {self.brands[p] for p in parts}
                        add_excluded("brand", vals, i) if negated(i) else add_mention(Mention("brand", vals, i, i))
                        i += 1; continue

            # a field taken back: "any colour", "brand doesn't matter", "forget the size"
            if t in L.FIELD_NAMES and self._released(toks, i):
                mentions.append(Mention(L.FIELD_NAMES[t], None, i, i))

            # brand
            if t in self.brands or t in self.brand_first:
                b = self.brands[t] if t in self.brands else self.brand_first[t][1]
                if negated(i):
                    add_excluded("brand", {b}, i)       # "not Pacevo", "except Strydo"
                else:
                    add_mention(Mention("brand", {b}, i, i))
            elif len(t) >= 5 and t not in self.known_words and t.isalpha():
                b = self._fuzzy_brand(t)
                if b:
                    if negated(i):
                        add_excluded("brand", {b}, i)
                    else:
                        add_mention(Mention("brand", {b}, i, i))

            # colour
            if t in L.COLOUR_WORDS:
                prev = toks[i - 1].text if i else None
                if prev in L.COLOUR_ATTACH and t in L.COLOUR_ATTACH[prev] and not toks[i - 1].stop:
                    pass                                    # "navy blue": already counted as navy
                elif prev in L.COLOUR_WORDS and not toks[i - 1].stop and L.COLOUR_WORDS[t] < L.COLOUR_WORDS[prev]:
                    pass                                    # "moss green", "sage green": keep the shade's full set
                elif (prev, t) in L.COLOUR_MODIFIED and not toks[i - 1].stop:
                    vals = set(L.COLOUR_MODIFIED[(prev, t)])
                    if negated(i - 1):
                        add_excluded("colour", vals, i)
                    else:
                        add_mention(Mention("colour", vals, i - 1, i))
                elif negated(i):
                    add_excluded("colour", set(L.COLOUR_WORDS[t]), i)
                else:
                    vals = set(L.COLOUR_WORDS[t])
                    open_ = is_last(i) and t in L.COLOUR_ATTACH and not tk.stop
                    if open_:
                        # "navy" could become "navy blue" (still navy); "rose" could be "rose gold"
                        nexts = L.COLOUR_ATTACH[t]
                        if t == "rose":
                            vals |= {"gold"}
                    order = L.SHADE_CHOICES.get(t)
                    add_mention(Mention("colour", vals, i, i, guess=order[0] if order else None))
            elif t in L.COLOUR_MODIFIERS and t not in L.COLOUR_WORDS and is_last(i) and not tk.stop:
                mentions.append(Mention("colour", None, i, i, open=True))

            # category
            if t in L.CATEGORY_PHRASES:
                table, default = L.CATEGORY_PHRASES[t]
                soft = t in L.SOFT_PHRASES
                if t == "lower" and i and toks[i - 1].text in (
                        "something", "anything", "nothing", "much", "even", "way", "bit", "little", "still", "go", "be"):
                    default = None
                if t == "pair":
                    pass
                elif is_last(i) and not tk.stop and soft:
                    pass                                    # "in"/"one"/...: decided by the next word
                elif is_last(i) and not tk.stop:
                    poss = set().union(*[v for v in table.values() if v]) | (default or set())
                    mentions.append(Mention("category", poss if default else None, i, i, open=True))
                else:
                    nx = nxt(i) if not tk.stop else None
                    if nx in table:
                        if table[nx]:
                            vals = set(table[nx])
                            if negated(i):
                                add_excluded("category", vals, i + 1)
                            else:
                                add_mention(Mention("category", vals, i, i + 1))
                            used.add(i + 1)
                    elif default:
                        vals = set(default)
                        if negated(i):
                            add_excluded("category", vals, i)
                        else:
                            add_mention(Mention("category", vals, i, i))
            elif t in L.CATEGORY_WORDS:
                prev = toks[i - 1].text if i else None
                after = nxt(i)
                if after in L.CATEGORY_BREAKERS and t == "shoe" and not tk.stop:
                    pass
                elif prev in L.CATEGORY_WORDS and not toks[i - 1].stop and L.CATEGORY_WORDS[prev] < L.CATEGORY_WORDS[t]:
                    pass                                    # "jogger pants", "jeans pants": keep the specific one
                elif prev == "kurta" and t in ("pajama", "pyjama") and not toks[i - 1].stop:
                    pass                                    # "kurta pajama" is kurtas, not track pants
                elif negated(i):
                    add_excluded("category", set(L.CATEGORY_WORDS[t]), i)
                elif t in ("shirt", "shirts") and is_last(i) and not tk.stop:
                    # "shirt" could start "shirt dress"; keep it simple: a shirt.
                    add_mention(Mention("category", {"shirts"}, i, i))
                else:
                    add_mention(Mention("category", set(L.CATEGORY_WORDS[t]), i, i))

            if i and t in self.category_hints and not toks[i - 1].stop:
                modifier = toks[i - 1].text.rsplit("-", 1)[-1]
                hint = self.category_hints[t].get(modifier)
                if hint and not any(m.field == "category" and m.start > last_corr for m in mentions):
                    if negated(i - 1):
                        add_excluded("category", {hint}, i)
                    else:
                        add_mention(Mention("category", {hint}, i - 1, i))

            # sizes
            self._sizes(toks, i, final, mentions, used, negated, add_mention, add_excluded)

            # prices
            self._price(toks, i, final, mentions, used)
            i += 1

        return self._resolve(mentions, excluded, corrections, last_corr, toks, restart_at, restart_word)

    @staticmethod
    def _released(toks, i):
        n = len(toks)
        w = [toks[k].text if 0 <= k < n else "" for k in range(i - 3, i + 4)]   # w[3] is toks[i]
        stop_before = i > 0 and toks[i - 1].stop
        if not stop_before and (w[2] in L.RELEASE_BEFORE or (w[2] == "bhi" and w[1] == "koi")
                                or w[2] in L.RELEASE_VERBS
                                or (w[2] in ("the", "that", "my") and w[1] in L.RELEASE_VERBS)
                                or (w[2] == "mind" and w[1] == "never")
                                or (w[2] in ("the", "that", "my") and w[1] == "mind" and w[0] == "never")
                                or (w[2] == "no" and w[3] == "budget" and w[4] != "of")):
            return True
        if toks[i].stop:
            return False
        return ((w[4] in ("doesnt", "dont") and w[5] in ("matter", "care"))
                or (w[4] == "does" and w[5] == "not" and w[6] == "matter")
                or (w[4] == "koi" and w[5] == "bhi") or (w[4] == "no" and w[5] in ("bar", "limit", "cap")))

    @staticmethod
    def _is_min(toks, i, end):
        """The number at toks[i..end] is a lower bound: "above 3000", "at least 2k", "3000 se zyada"."""
        n = len(toks)
        b = [toks[k].text if k >= 0 else "" for k in (i - 1, i - 2, i - 3, i - 4)]
        if b[0] in ("rs", "inr", "rupees"):
            b = b[1:]
        if b[0] in L.MIN_CUES:
            before = b[1]
        elif (b[0] == "than" and b[1] == "more") or (b[0] == "least" and b[1] == "at"):
            before = b[2]
        elif b[0] == "from" and end + 2 < n and toks[end + 1].text == "to" and not toks[end].stop and not toks[end + 1].stop:
            before = b[1]
        else:
            return end + 2 < n and toks[end + 1].text == "se" and toks[end + 2].text in L.MIN_AFTER
        return before not in L.NEGATORS

    def _sizes(self, toks, i, final, mentions, used, negated, add_mention, add_excluded):
        n, t = len(toks), toks[i].text
        prev = toks[i - 1].text if i else None
        prev_stop = toks[i - 1].stop if i else True
        is_last = i == n - 1 and not final and not toks[i].stop
        if t in ("extra", "double", "triple", "2x", "x") and is_last:
            domain = None
            if not negated(i):
                if t in ("double", "2x"):
                    domain = {"XXL"}
                elif t == "extra" and prev in L.SIZE_CUES and not prev_stop:
                    domain = set(L.EXTRA_SIZES.values())
            mentions.append(Mention("size", domain, i, i, open=True))
            return
        labelled = (prev in ("size", "sz") and not prev_stop or
                    i + 1 < n and toks[i + 1].text in ("size", "sz") and not toks[i].stop)
        if (labelled and len(t) >= 4 and t not in self.known_words and t not in self.brands
                and t not in L.SIZE_WORDS):
            matches = [form for form, size in L.SIZE_WORDS.items() if size and _edit1(t, form)]
            if len(matches) == 1:
                t = matches[0]
        if t in L.LETTER_SIZES or t in L.SIZE_WORDS:
            if t in ("s", "m", "l") and prev in ("a", "the", "mr", "ms"):
                return
            val = L.LETTER_SIZES.get(t) or L.SIZE_WORDS.get(t)
            if prev == "extra" and not prev_stop and t in L.EXTRA_SIZES:
                val = L.EXTRA_SIZES[t]
            elif prev in ("double", "2x", "2") and not prev_stop and t in ("xl", "large"):
                val = "XXL"
            if prev == "extra" and not prev_stop and t == "large" and i >= 2 and \
                    toks[i - 2].text in ("double", "2x") and not toks[i - 2].stop:
                val = "XXL"                         # "double extra large"
            elif prev == "x" and t in ("xl", "large") and not prev_stop:
                val = "XXL"
            if val:
                if negated(i):
                    add_excluded("size", {val}, i)
                else:
                    add_mention(Mention("size", {val}, i, i))
            return
        # glued size tokens: W30, 34W, UK9, 9UK, size9
        gm = re.fullmatch(r"(?:w|uk|us|eu|size|sz)(\d{1,2})|(\d{1,2})(?:w|uk|us|eu)", t)
        if gm:
            val = gm.group(1) or gm.group(2)
            if val in self.sizes:
                if negated(i):
                    add_excluded("size", {val}, i)
                else:
                    add_mention(Mention("size", {val}, i, i))
                return
        # numbers after a size cue, or followed by one ("7 UK", "32 waist", "das number")
        if i in used:
            return
        cue_before = prev in L.SIZE_CUES and not prev_stop and prev != "no"
        prev2 = toks[i - 2] if i >= 2 else None
        if prev == "no" and prev2 is not None and prev2.text in ("size", "sz"):
            cue_before = True                       # "size no. 9"
        elif (prev in ("is", "a", "an", "of", "was") and not prev_stop and prev2 is not None
              and not prev2.stop and prev2.text in L.SIZE_CUES | {"wear", "wears", "fits", "fit"}):
            cue_before = True                       # "my size is nine", "I wear a nine"
        # "size eight actually six": a bare number right after a correction cue replaces the
        # field that was just corrected.
        if not cue_before and i and _is_correction_tail(toks, i) and mentions and mentions[-1].field == "size":
            cue_before = True
        num = self.number_at(toks, i, final)
        if not num:
            return
        value, end, open_, bound = num
        if isinstance(value, tuple):             # Hindi "das number" / "saadhe aath number"
            v = value[1]
            sval = str(int(v)) if v == int(v) else f"{v:g}"
            if negated(i):
                add_excluded("size", {sval}, end)
            else:
                add_mention(Mention("size", {sval}, i, end))
            used.update(range(i, end + 1))
            return
        if value is None or value <= 0:
            return
        after = toks[end + 1].text if end + 1 < n else None
        if value == 2 and after in ("xl", "xxl", "x", "extra", "large") and not toks[end].stop:
            return                               # "size 2 XL" handled at "XL"
        after_no = after == "no" and "." in toks[end + 1].raw
        cue_after = (after in ("uk", "waist", "size", "number", "us", "inch", "inches", "in.") or after_no) and not toks[end].stop
        sval = str(int(value)) if value == int(value) else f"{value:g}"
        if t == sval and t in self.dedicated_sizes and not toks[i].rupee:
            # A category-specific numeral can supply its own unit right after the description.
            if (not cue_before and mentions and mentions[-1].end == i - 1
                    and mentions[-1].field in ("category", "brand", "colour")
                    and after not in L.HI_PRICE_AFTER and not any(m.field == "size" for m in mentions)):
                category = next((m.values for m in reversed(mentions) if m.field == "category"), None)
                cue_before = category == self.dedicated_sizes[t]
            if cue_before:
                open_ = False
        looks_size = (sval in self.sizes or cue_before or cue_after) and value < 100
        if (cue_before or cue_after) and looks_size and not open_:
            if negated(i):
                add_excluded("size", {sval}, end)
            else:
                add_mention(Mention("size", {sval}, i, end))
            used.update(range(i, end + 1))
        elif (cue_before or cue_after) and looks_size and open_:
            m = Mention("size", None, i, end, open=True)
            m.guess = sval if sval in self.sizes else None
            if (m.guess and i == end and not negated(i) and t not in L.EN_TENS
                    and (prev in ("uk", "us", "eu", "waist") or t in L.EN_UNITS)):
                m.values = {sval}
            mentions.append(m)

    def _price(self, toks, i, final, mentions, used):
        n, t = len(toks), toks[i].text
        if i in used:
            return
        num = self.number_at(toks, i, final)
        if not num:
            return
        value, end, open_, bound = num
        if isinstance(value, tuple):
            return
        if value is not None and self._is_min(toks, i, end):
            used.update(range(i, end + 1))
            if not open_:
                mentions.append(Mention("min_price", value, i, end))
            return
        # context: a cue in the two words before, a ₹ sign, a k suffix, or a Hindi cue after
        before = []
        for k in range(i - 1, max(-1, i - 4), -1):
            if k in used or (toks[k].stop and toks[k].text not in ("rs", "inr")):
                break
            before.append(toks[k])
        before.reverse()
        cue = toks[i].rupee or toks[i].text.endswith("k") or any(
            b.text in L.PRICE_CUES or b.rupee for b in before[-2:])
        cue = cue or any(" ".join(x.text for x in before[-len(p):]) == " ".join(p)
                         for p in L.PRICE_PHRASES)
        after = toks[end + 1].text if end + 1 < n else None
        cue = cue or (after in L.HI_PRICE_AFTER)
        prev = toks[i - 1].text if i else None
        size_cued = prev in L.SIZE_CUES and not toks[i - 1].stop
        if size_cued and not (value is not None and value >= 100):
            return                           # "size 9"; but "32 number dedh hazaar" is a price
        if value is None:                    # open Hindi phrase
            if cue:
                mentions.append(Mention("max_price", None, i, end, open=True, bound=INF))
            return
        if not cue and value < 200:
            return
        has_mult = any(toks[k].text in L.MULTIPLIERS for k in range(i, end + 1))
        if not cue and toks[i].text.isalpha() and not (has_mult and value >= 200):
            return                           # bare number words without a cue: not a price
        used.update(range(i, end + 1))
        mentions.append(Mention("max_price", value, i, end, open=open_, bound=bound))

    def _resolve(self, mentions, excluded, corrections, last_corr, toks, restart_at=-1, restart_word=0):
        cons, best, open_fields = {}, {}, set()
        for f in FIELDS + ("max_price",):
            ms = [m for m in mentions if m.field == f]
            closed = [m for m in ms if not m.open]
            last_closed = closed[-1] if closed else None
            opens = [m for m in ms if m.open and (last_closed is None or m.start > last_closed.end)]
            if f == "max_price":
                cur = last_closed.values if last_closed else None
                if opens:
                    open_fields.add(f)
                    b = opens[-1].bound
                    cur = None if b in (None, INF) or cur is not None and b == INF else \
                        max(b, cur) if cur is not None else b
                cons[f] = cur
                best[f] = last_closed.values if last_closed else None
                if opens and isinstance(opens[-1].values, int):
                    best[f] = opens[-1].values          # report the value heard so far
                continue
            said = last_closed.values if last_closed else None      # None: never said, or taken back
            cur = set(said) if said is not None else None
            best[f] = sorted(said)[0] if said is not None and len(said) == 1 else None
            if last_closed and last_closed.guess:
                best[f] = last_closed.guess
            if opens and opens[-1].guess:
                best[f] = opens[-1].guess
            if opens:
                open_fields.add(f)
                o = opens[-1].values
                if f == "size" and o and not last_closed:
                    cur = set(o)
                else:
                    cur = None if (o is None or cur is None) else cur | set(o)
            cons[f] = cur
        mins = [m for m in mentions if m.field == "min_price"]
        cons["min_price"] = mins[-1].values if mins else None
        ends_value = bool(mentions and mentions[-1].end == len(toks) - 1 and mentions[-1].values is not None)
        addition = (ends_value and not open_fields and len(mentions) > 1
                    and any(token.text in L.ADDITIONS for token in toks[mentions[-2].end + 1:mentions[-1].start])
                    and all(earlier.field != mentions[-1].field for earlier in mentions[:-1]))
        return Reading(cons, best, open_fields, corrections, last_corr, excluded, mentions, restart_at,
                       restart_word, ends_value, addition, _repair_span(toks, mentions, last_corr))


def _repair_span(toks, mentions, cue):
    """An inline replacement closes a slot; successive comma-separated values may still be a list."""
    if cue < 0:
        return None
    before = [m for m in mentions if m.end < cue and not m.open and m.values]
    after = {m.field for m in mentions if m.start > cue and not m.open and m.values}
    if not before or not after:
        return None
    last = before[-1]
    if last.field in after:
        if len(after) > 1 or not any(token.stop for token in toks[last.end:cue]):
            return "settled"
    elif last.field == "size" and len(after) == 1 and any(m.field in after for m in before):
        return "reopened"
    return None


def _is_correction_tail(toks, i):
    """The words just before toks[i] end a correction cue ("actually", "I mean", "make that")."""
    w1 = toks[i - 1].text
    w2 = toks[i - 2].text if i >= 2 else ""
    return (w1 in ("actually", "oops", "sorry", "wait", "nahi", "matlab", "meant", "mean", "rather", "instead",
                   "correction", "mistake", "rephrase", "back", "nope")
            or (w1 in ("that", "it", "to") and w2 in ("make", "change", "that", "strike"))
            or (w1 == "no" and toks[i - 1].stop))


def _edit1(a, b):
    """True when a and b differ by at most one edit (and are not equal)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        diff = [k for k in range(len(a)) if a[k] != b[k]]
        return len(diff) == 1 or (len(diff) == 2 and diff[1] == diff[0] + 1
                                  and a[diff[0]] == b[diff[1]] and a[diff[1]] == b[diff[0]])
    if len(a) > len(b):
        a, b = b, a
    for k in range(len(b)):
        if b[:k] + b[k + 1:] == a:
            return True
    return False
