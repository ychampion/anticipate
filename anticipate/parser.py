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
    stop = bool(re.search(r"[,.!?;]$", raw)) and not re.search(r"\d\.\d*k?$", raw.lower())
    rupee = "₹" in raw
    t = raw.lower().replace("₹", "").replace("’", "'")
    t = re.sub(r"^[^\w]+|[^\w]+$", "", t)
    t = t.replace("'s", "").replace("'", "")
    return Token(raw, t, stop, rupee)


@dataclass
class Mention:
    field: str
    values: object         # set of values, or an int bound for max_price
    start: int
    end: int               # index of the last token used
    open: bool = False     # could still change with the next word
    bound: float = None    # for an open price: the loosest value it can still reach
    guess: object = None   # for an open mention: its most likely value (reporting only)


@dataclass
class Reading:
    constraints: dict      # field -> set of allowed values or None (any); max_price -> number/None
    best: dict             # field -> one value (for reporting)
    open_fields: set       # fields whose latest mention is still open
    corrections: int       # correction cues heard
    last_correction: int   # token index of the last correction cue, or -1
    excluded: dict         # field -> values the shopper ruled out ("not black")
    mentions: list = field(default_factory=list)


class Parser:
    def __init__(self, brands, sizes):
        self.brands = {b.lower(): b for b in brands}
        self.brand_first = {}
        for b in brands:
            parts = b.lower().split()
            if len(parts) > 1:
                self.brand_first[parts[0]] = (parts, b)
        self.sizes = set(sizes)
        self.known_words = (set(L.CATEGORY_WORDS) | set(L.CATEGORY_PHRASES) | set(L.COLOUR_WORDS)
                            | set(L.EN_UNITS) | set(L.EN_TENS) | set(L.HI_NUMS) | set(L.MULTIPLIERS))

    # -- numbers ---------------------------------------------------------------------------------
    def number_at(self, toks, i, final):
        """Read a number phrase starting at toks[i].

        Returns (value, end_index, open, bound) or None. open: the phrase reaches the last word
        heard and the next word could extend it; bound: the largest value it could still become.
        """
        n = len(toks)
        t = toks[i].text
        m = re.fullmatch(r"(\d[\d,]*(?:\.\d+)?)(k)?", t)
        if m:
            v = float(m.group(1).replace(",", ""))
            if m.group(2):
                return int(round(v * 1000)), i, False, v * 1000
            j = i
            if i + 1 < n and toks[i + 1].text in L.MULTIPLIERS and not toks[i].stop:
                v *= L.MULTIPLIERS[toks[i + 1].text]
                j = i + 1
                return int(round(v)), j, False, v
            at_end = (i == n - 1) and not final and not toks[i].stop
            if at_end and v < 100:
                return int(v), i, True, INF
            return int(v), i, False, v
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
            if mult == "number":
                return ("size", int(base)), j + 1, False, None
            return None
        # English words
        if t in L.EN_UNITS or t in L.EN_TENS:
            if t == "a" and not (i + 1 < n and toks[i + 1].text in ("hundred", "thousand")):
                return None
            total, cur, j, last_mult = 0, 0, i, None
            while j < n:
                w = toks[j].text
                if w == "a" and j > i:
                    pass                                # "and a half"
                elif w in L.EN_UNITS:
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
                elif w == "point" and j + 1 < n and toks[j + 1].text in L.EN_UNITS:
                    cur += L.EN_UNITS[toks[j + 1].text] / 10   # "two point five k"
                    j += 1
                else:
                    break
                if toks[j].stop:
                    j += 1
                    break
                j += 1
            end = j - 1
            v = int(round(total + cur))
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
        toks, carry = [], False
        for w in words:
            tk = tokenize(w)
            m = re.fullmatch(r"(\d[\d,]*(?:\.\d+)?k?)(?:rs|rupees|inr|/-)", tk.text)
            if m:
                tk.text, tk.rupee = m.group(1), True
            if not tk.text:
                carry = carry or tk.rupee            # a lone "₹" belongs to the next word
                continue
            if carry:
                tk.rupee, carry = True, False
            toks.append(tk)
        n = len(toks)
        mentions, excluded = [], {f: set() for f in FIELDS}
        corrections, last_corr = 0, -1
        used = set()          # token indexes consumed by a number phrase

        def nxt(i):
            return toks[i + 1].text if i + 1 < n else None

        def is_last(i):
            return i == n - 1 and not final

        def negated(i):
            """'not black', 'except Pacevo', 'anything but red', 'no black' (without a pause)."""
            for back in (1, 2):
                k = i - back
                if k < 0:
                    break
                w = toks[k].text
                if w in ("not", "except", "without", "but", "excluding", "avoid") and not toks[k].stop:
                    if w == "not" and k + 1 < n and toks[k + 1].text in ("more", "above", "over"):
                        return False
                    return True
                if w == "no" and not toks[k].stop and back == 1 and not (k > 0 and toks[k - 1].text in SOFT_CUES):
                    return True
                if w not in ("in", "from", "by", "the", "a", "any"):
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
                elif t == "no" and i and toks[i - 1].text == "size":
                    pass                                    # "size no. 9" is "size number 9"
                elif t in ("oops", "sorry", "wait", "actually", "nahi", "nahin", "matlab", "scratch",
                           "instead", "correction", "nope", "galti", "err", "erm", "rephrase", "mistake",
                           "retract") or t == "no" or \
                        (t == "strike" and nxt(i) in ("that", "it")) or \
                        (t == "back" and i >= 2 and toks[i - 2].text == "take") or \
                        (t == "switch" and nxt(i) in ("to", "it", "that")) or \
                        (t == "hold" and nxt(i) == "on") or (t == "bad" and i and toks[i - 1].text == "my"):
                    corrections += 1; last_corr = i
            if i in used:
                i += 1
                continue

            # brand
            if t in self.brands:
                mentions.append(Mention("brand", {self.brands[t]}, i, i))
            elif t in self.brand_first:
                parts, b = self.brand_first[t]
                mentions.append(Mention("brand", {b}, i, i))
            elif len(t) >= 5 and t not in self.known_words and t.isalpha():
                close = [b for k, b in self.brands.items() if " " not in k and _edit1(t, k)]
                if len(close) == 1:
                    mentions.append(Mention("brand", {close[0]}, i, i))

            # colour
            if t in L.COLOUR_WORDS:
                prev = toks[i - 1].text if i else None
                if prev in L.COLOUR_ATTACH and t in L.COLOUR_ATTACH[prev] and not toks[i - 1].stop:
                    pass                                    # "navy blue": already counted as navy
                elif (prev, t) in L.COLOUR_MODIFIED and not toks[i - 1].stop:
                    m = Mention("colour", set(L.COLOUR_MODIFIED[(prev, t)]), i - 1, i)
                    mentions.append(m)
                elif negated(i):
                    excluded["colour"] |= L.COLOUR_WORDS[t]
                else:
                    vals = set(L.COLOUR_WORDS[t])
                    open_ = is_last(i) and t in L.COLOUR_ATTACH and not tk.stop
                    if open_:
                        # "navy" could become "navy blue" (still navy); "rose" could be "rose gold"
                        nexts = L.COLOUR_ATTACH[t]
                        if t == "rose":
                            vals |= {"gold"}
                    mentions.append(Mention("colour", vals, i, i, open=False))
            elif t in L.COLOUR_MODIFIERS and t not in L.COLOUR_WORDS and is_last(i) and not tk.stop:
                mentions.append(Mention("colour", None, i, i, open=True))

            # category
            if t in L.CATEGORY_PHRASES:
                table, default = L.CATEGORY_PHRASES[t]
                soft = t in L.SOFT_PHRASES
                if t == "pair":
                    pass
                elif is_last(i) and not tk.stop and soft:
                    pass                                    # "in"/"one"/...: decided by the next word
                elif is_last(i) and not tk.stop:
                    poss = set().union(*[v for v in table.values() if v]) | (default or set())
                    mentions.append(Mention("category", poss if default else None, i, i, open=True))
                else:
                    nx = nxt(i) if not tk.stop else None
                    if nx in table and table[nx]:
                        mentions.append(Mention("category", set(table[nx]), i, i + 1))
                        used.add(i + 1)
                    elif default:
                        mentions.append(Mention("category", set(default), i, i))
            elif t in L.CATEGORY_WORDS:
                prev = toks[i - 1].text if i else None
                after = nxt(i)
                if after in L.CATEGORY_BREAKERS and t.startswith("shoe") and not tk.stop:
                    pass
                elif t in ("shirt", "shirts") and is_last(i) and not tk.stop:
                    # "shirt" could start "shirt dress"; keep it simple: a shirt.
                    mentions.append(Mention("category", {"shirts"}, i, i))
                else:
                    mentions.append(Mention("category", set(L.CATEGORY_WORDS[t]), i, i))

            # sizes
            self._sizes(toks, i, final, mentions, used)

            # prices
            self._price(toks, i, final, mentions, used)
            i += 1

        return self._resolve(mentions, excluded, corrections, last_corr, n)

    def _sizes(self, toks, i, final, mentions, used):
        n, t = len(toks), toks[i].text
        prev = toks[i - 1].text if i else None
        prev_stop = toks[i - 1].stop if i else True
        is_last = i == n - 1 and not final and not toks[i].stop
        if t in ("extra", "double", "triple", "2x", "x") and is_last:
            mentions.append(Mention("size", None, i, i, open=True))
            return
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
                mentions.append(Mention("size", {val}, i, i))
            return
        # numbers after a size cue, or followed by one ("7 UK", "32 waist", "das number")
        if i in used:
            return
        cue_before = prev in L.SIZE_CUES and not prev_stop and prev != "no"
        prev2 = toks[i - 2] if i >= 2 else None
        if prev == "no" and prev2 is not None and prev2.text == "size":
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
        if isinstance(value, tuple):             # Hindi "das number"
            mentions.append(Mention("size", {str(value[1])}, i, end))
            used.update(range(i, end + 1))
            return
        if value is None:
            return
        after = toks[end + 1].text if end + 1 < n else None
        cue_after = after in ("uk", "waist", "size", "number", "us", "inch", "inches", "in.") and not toks[end].stop
        looks_size = str(value) in self.sizes and value < 60
        if (cue_before or cue_after) and looks_size and not open_:
            mentions.append(Mention("size", {str(value)}, i, end))
            used.update(range(i, end + 1))
        elif (cue_before or cue_after) and looks_size and open_:
            m = Mention("size", None, i, end, open=True)
            m.guess = str(value)
            mentions.append(m)
        elif cue_before and open_ and value is not None and value < 60:
            m = Mention("size", None, i, end, open=True)
            m.guess = str(value) if str(value) in self.sizes else None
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
        # context: a cue in the two words before, a ₹ sign, a k suffix, or a Hindi cue after
        before = [toks[k] for k in range(max(0, i - 3), i)]
        cue = toks[i].rupee or toks[i].text.endswith("k") or any(
            b.text in L.PRICE_CUES or b.rupee for b in before[-2:])
        cue = cue or any(" ".join(x.text for x in before[-len(p):]) == " ".join(p)
                         for p in L.PRICE_PHRASES)
        after = toks[end + 1].text if end + 1 < n else None
        cue = cue or (after in L.HI_PRICE_AFTER)
        prev = toks[i - 1].text if i else None
        size_cued = prev in L.SIZE_CUES and not toks[i - 1].stop
        if size_cued:
            return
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

    def _resolve(self, mentions, excluded, corrections, last_corr, n):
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
            cur = set(last_closed.values) if last_closed else None
            best[f] = sorted(last_closed.values)[0] if last_closed and len(last_closed.values) == 1 else None
            if opens and opens[-1].guess:
                best[f] = opens[-1].guess
            if opens:
                open_fields.add(f)
                o = opens[-1].values
                cur = None if (o is None or cur is None) else cur | set(o)
            cons[f] = cur
        return Reading(cons, best, open_fields, corrections, last_corr, excluded, mentions)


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
