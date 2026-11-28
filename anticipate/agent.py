"""The anticipatory shopping agent.

Per request:
  observe(word) -> re-parse the words so far into constraints (parser.py)
                -> when two filters are known, fetch a candidate pool with ONE counted search
                -> narrow the pool in memory to the products every constraint still allows
                -> commit when exactly one product is left and the gate (gate.py) says the
                   chance that a later correction changes it is low enough
  finish()      -> re-parse the full request and check the answer against it; search again only
                   if the pool cannot answer
"""
import os

from search import load_catalogue

from .gate import Gate, pending_correction, word_features
from .llm import Resolver
from .parser import FIELDS, Parser

POOL_K = 300          # products one pooled search may return



class Agent:
    def __init__(self, tools, gate=None, max_wasted=None):
        self.tools = tools
        cat = load_catalogue()              # vocabulary only: brand and size names
        self.parser = Parser({r["brand"] for r in cat}, {r["size"] for r in cat if r["size"]})
        self.gate = gate or Gate()
        if max_wasted is None and os.environ.get("AGENTX_MAX_WASTED"):
            max_wasted = int(os.environ["AGENTX_MAX_WASTED"])
        self.max_wasted = max_wasted        # tunable cap on searches beyond the first (None: no cap)
        self.resolver = Resolver()          # optional; off unless AGENTX_LLM=1

    # -- lifecycle -------------------------------------------------------------------------------
    def start(self, request_id):
        self.words, self.pool, self.pool_key = [], None, None
        self.searches = 0
        self.committed = None
        self.onset = None           # word index (1-based) where the current unique product began
        self.unique = None
        self.history = []           # per word: (pause?, request complete?, introduces a value?)
        self.trace = []
        self.last_gate = None       # the gate's reading at the last word (for the demo UI)

    def observe(self, word):
        self.words.append(word)
        rd = self.parser.parse(self.words)
        cands = self._candidates(rd, final=False)
        out = {"filters": dict(rd.best), "confidence": 0.0}
        unique = cands[0] if cands is not None and len(cands) == 1 and not rd.open_fields else None
        pid = unique["product_id"] if unique else None
        self.history.append(word_features(word, rd, unique))
        if pid != self.unique:
            self.unique, self.onset = pid, len(self.words)
        self.last_gate = None
        if pid:
            conf, ev, state, held = self.gate.confidence(self.history, rd, unique, self.onset)
            share = (ev + 1 - conf) / (0.6 * conf) if conf else 0.0
            self.last_gate = {"p": round(conf, 3), "share": round(share, 3), "ev": round(ev, 3),
                              "state": state, "held": held, "min_ev": self.gate.min_ev}
            out["confidence"] = conf
            out["state"] = state
            if self.committed != pid and self.gate.should_commit(ev):
                self.committed = pid
                out["commit"] = pid
        self.trace.append((len(self.words), None if cands is None else len(cands), sorted(rd.open_fields),
                           out.get("commit")))
        return out

    def finish(self):
        rd = self.parser.parse(self.words, final=True)
        if pending_correction(rd):
            # "school bag, no, change that to <a word we don't know>": the field corrected last
            # is no longer what was said before the cue, so stop holding the shopper to it.
            before = [m for m in rd.mentions if m.end < rd.last_correction and not m.open]
            if before:
                rd.constraints[before[-1].field] = None
        cands = self._candidates(rd, final=True)
        if cands is not None and len(cands) == 1:
            return cands[0]["product_id"]
        release_pool = None
        after_cue = {m.field for m in rd.mentions if m.start > rd.last_correction and not m.open}
        before_cue = {m.field for m in rd.mentions if m.end < rd.last_correction and not m.open}
        unreadable_fix = rd.last_correction >= 0 and not (after_cue & before_cue)
        if unreadable_fix:
            # A correction whose new value we could not read ("casual shoes, or rather <unknown>,
            # brown"): one field said before the cue no longer holds, and its old value is ruled
            # out. Try each such field; if every try that leaves one product agrees, that is the
            # answer. Otherwise keep the products the tries left, for the resolver or the fallback.
            before = [m for m in rd.mentions if m.end < rd.last_correction and not m.open]
            uniques, union, seen = [], {}, set()
            for m in reversed(before):                  # nearest the cue first
                f = m.field
                if f in seen:
                    continue
                seen.add(f)
                saved = rd.constraints[f]
                rd.constraints[f] = None
                old_ex = None
                if f != "max_price":
                    old_ex = set(rd.excluded.get(f, set()))
                    rd.excluded[f] = old_ex | set(m.values)
                got = self._candidates(rd, final=True)
                rd.constraints[f] = saved
                if old_ex is not None:
                    rd.excluded[f] = old_ex
                if got:
                    if len(got) == 1:
                        uniques.append(got[0]["product_id"])
                    for p in got:
                        union[p["product_id"]] = p
            nothing_fits = not cands                    # what was said contradicts itself
            if nothing_fits and uniques and len(set(uniques)) == 1:
                return uniques[0]
            if union:
                release_pool = list(union.values())
                if nothing_fits and uniques and not self.resolver.enabled:
                    return uniques[0]                   # offline: the field nearest the cue
        if cands == [] and self.pool and not self.pool_truncated:
            # nothing fits: one filter was probably misheard. Drop one at a time, least sure first.
            for f in ("size", "max_price", "colour", "category"):
                saved = rd.constraints[f]
                rd.constraints[f] = None
                relaxed = self._candidates(rd, final=True)
                rd.constraints[f] = saved
                if relaxed and len(relaxed) == 1:
                    return relaxed[0]["product_id"]
        if self.resolver.enabled:
            pool = cands
            if release_pool:                            # let the resolver weigh both readings
                ids = {p["product_id"] for p in cands or []}
                pool = (cands or []) + [p for p in release_pool if p["product_id"] not in ids]
            if not pool and self.pool and not self.pool_truncated:
                for f in ("colour", "category", "size"):     # widen until something fits
                    rd.constraints[f] = None
                    pool = self._candidates(rd, final=True)
                    if pool:
                        break
            pid = self.resolver.pick(" ".join(self.words), pool or [])
            if pid:
                return pid
        return self._fallback(rd, cands) or self.committed

    def snapshot(self):
        """What the agent believes right now (for the demo UI). Uses only the pool already fetched."""
        rd = self.parser.parse(self.words)
        cands = self._candidates(rd, final=False) if self.words else None
        cons = {k: (sorted(v) if isinstance(v, set) else v) for k, v in rd.constraints.items()}
        return {"words": self.words, "constraints": cons, "open": sorted(rd.open_fields),
                "corrections": rd.corrections, "searches": self.searches,
                "candidates": None if cands is None else len(cands),
                "top": [{k: p[k] for k in ("product_id", "title", "brand", "category", "colour", "size", "price")} for p in (cands or [])[:5]],
                "committed": self.committed, "gate": self.last_gate}

    # -- searching -------------------------------------------------------------------------------
    def _search(self, query, filters, k):
        self.searches += 1
        return self.tools.search(query=query, filters=filters, k=k)

    def _budget_left(self):
        return self.max_wasted is None or self.searches < 1 + self.max_wasted

    def _pool_key(self, rd):
        for f in ("brand", "category", "colour"):
            c = rd.constraints[f]
            if c is not None and len(c) == 1 and f not in rd.open_fields:
                return (f, next(iter(c)))
        return None

    def _candidates(self, rd, final):
        """Products every constraint allows, from the pool; None if the pool can't say yet."""
        known = sum(rd.constraints[f] is not None for f in FIELDS) + (rd.constraints["max_price"] is not None)
        key = self._pool_key(rd)
        if self.pool is not None and self.pool_key is not None:
            f, v = self.pool_key
            c = rd.constraints[f]
            if c is not None and v not in c:          # a correction moved us off the pool
                if key and key != self.pool_key and (self.searches == 0 or self._budget_left()):
                    self._fetch_pool(key)
                else:
                    return None
            elif c is None and final and key and key != self.pool_key and self._budget_left():
                self._fetch_pool(key)                 # the pool's own filter was released
        elif key and (known >= 2 or final):
            self._fetch_pool(key)
        if self.pool is None or self.pool_truncated:
            return None
        out = []
        for p in self.pool:
            ok = True
            for f in FIELDS:
                c = rd.constraints[f]
                if c is not None and p[f] not in c and not (f == "size" and not p[f]):
                    ok = False; break       # (a product without sizes passes any size)
                if p[f] in rd.excluded.get(f, ()):
                    ok = False; break
            if ok and rd.constraints["max_price"] is not None and p["price"] > rd.constraints["max_price"]:
                ok = False
            if ok:
                out.append(p)
        return out

    def _fetch_pool(self, key):
        f, v = key
        self.pool = self._search("", {f: v}, POOL_K)
        self.pool_key = key
        self.pool_truncated = len(self.pool) >= POOL_K

    def _fallback(self, rd, cands):
        """The pool can't settle it: one search with every single-valued filter and the words as
        the query, dropping the least reliable filters if nothing matches (like the baseline)."""
        if not self._budget_left() and self.searches:
            return cands[0]["product_id"] if cands else None
        filters = {}
        for f in FIELDS:
            c = rd.constraints[f]
            if c is not None and len(c) == 1:
                filters[f] = next(iter(c))
        if rd.constraints["max_price"] is not None:
            filters["max_price"] = rd.constraints["max_price"]
        text = " ".join(self.words)
        if cands:                                     # several left: let keyword ranking choose
            ids = {p["product_id"] for p in cands}
            hits = self._search(text, filters, 50)
            for h in hits:
                if h["product_id"] in ids:
                    return h["product_id"]
            return cands[0]["product_id"]
        for drop in (None, "max_price", "size", "colour", "brand", "category"):
            filters.pop(drop, None)
            if not self._budget_left() and self.searches:
                break
            hits = self._search(text, filters, 1)
            if hits:
                return hits[0]["product_id"]
        return None
