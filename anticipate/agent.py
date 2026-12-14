"""The anticipatory shopping agent.

Per request:
  observe(word) -> re-parse the words so far into constraints (parser.py)
                -> when two filters are known, fetch a candidate pool with ONE counted search
                -> narrow the pool in memory to the products every constraint still allows
                -> commit when only one product can be singled out and the gate (gate.py) says the
                   chance that a later correction changes it is low enough
  finish()      -> re-parse the full request and check the answer against it; search again only
                   if the pool cannot answer
"""
import os
from functools import lru_cache

from search import load_catalogue, tokens

from .gate import Gate, can_anticipate, pending_correction, word_features
from .lexicon import category_hints
from .llm import Resolver
from .parser import FIELDS, Parser

POOL_K = 300          # products one pooled search may return


@lru_cache(maxsize=1)
def vocabulary():
    rows = load_catalogue()
    domains = {}
    for row in rows:
        if row["size"]:
            domains.setdefault(row["size"], set()).add(row["category"])
    dedicated = {size: categories for size, categories in domains.items() if size.isdigit() and len(categories) == 1}
    return {row["brand"] for row in rows}, set(domains), category_hints(rows), dedicated


def bounded_price(rd):
    return (rd.open_fields == {"max_price"} and rd.constraints["min_price"] is None
            and rd.constraints["max_price"] is not None and rd.best["max_price"] is not None)


def possible_targets(candidates, rd):
    """Keep only products a completed request could isolate with the kit's five filters.

    The pool already enforces the highest possible ceiling. The lowest ceiling that can
    admit a group's cheapest row is the larger of its price and the amount already spoken.
    If that admits a second row, no completion can separate them.
    """
    if not candidates or len(candidates) == 1 or rd.constraints["min_price"] is not None:
        return candidates
    if rd.open_fields and not bounded_price(rd):
        return candidates
    lowest = rd.best["max_price"] if rd.open_fields else rd.constraints["max_price"]
    groups = {}
    for product in candidates:
        key = tuple(product[field] for field in FIELDS)
        groups.setdefault(key, []).append(product)
    possible = []
    for group in groups.values():
        if len(group) > 1:
            cheapest = min(product["price"] for product in group)
            limit = max(cheapest, lowest) if lowest is not None else cheapest
            group = [product for product in group if product["price"] <= limit]
        if len(group) == 1:
            possible.append(group[0])
    return possible


def isolated_readings(candidates, rd):
    """At finish a reading must isolate a row without adding a brand or tightening the budget."""
    groups = {}
    for product in candidates:
        key = product["category"], product["colour"]
        groups.setdefault(key, []).append(product)
    singles = [group[0] for group in groups.values() if len(group) == 1]
    preferred = [product for product in singles if product["colour"] == rd.best["colour"]]
    return preferred or singles


class Agent:
    def __init__(self, tools, gate=None, max_wasted=None):
        self.tools = tools
        self.parser = Parser(*vocabulary())
        self.gate = gate or Gate()
        if max_wasted is None and os.environ.get("AGENTX_MAX_WASTED"):
            max_wasted = int(os.environ["AGENTX_MAX_WASTED"])
        self.max_wasted = max_wasted        # tunable cap on searches beyond the first (None: no cap)
        self.resolver = Resolver()          # optional; off unless AGENTX_LLM=1
        self.start("")

    # -- lifecycle -------------------------------------------------------------------------------
    def start(self, request_id):
        self.words, self.pool, self.pool_key, self.pool_truncated = [], None, None, False
        self.searches = 0
        self.committed = None
        self.onset = None           # word index (1-based) where the current unique product began
        self.unique = None
        self.history = []
        self.trace = []
        self.last_gate = None       # the gate's reading at the last word (for the demo UI)
        self.seen = {}              # products returned by this request's searches
        self.outcome = None         # after finish(): how well the answer fits what was said
        self._final_n = None
        self._last_restart = -1

    def observe(self, word):
        self.words.append(word)
        rd = self.parser.parse(self.words)
        if rd.restart_at > self._last_restart:
            self._last_restart = rd.restart_at
            self.committed = None
        cands = self._candidates(rd, final=False)
        ready = not rd.open_fields or bounded_price(rd)
        projected = False
        if cands and len(cands) > 1 and ready:
            possible = possible_targets(cands, rd)
            if len(possible) == 1 and can_anticipate(word, rd, possible[0], self.history, cands):
                cands = possible
                projected = True
        out = {"filters": dict(rd.best), "confidence": 0.0}
        typed_size = rd.open_fields == {"size"} and rd.constraints["size"] is not None
        unique = cands[0] if cands and len(cands) == 1 and (ready or typed_size) else None
        pid = unique["product_id"] if unique else None
        self.history.append(word_features(word, rd, unique, projected))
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
        pid = self._finish()
        self.outcome = self._outcome(pid)
        return pid

    def _outcome(self, pid):
        """How the final answer relates to the request, without searching again:
        exact (the one product that fits), several (it fits, and so do others), closest (nothing
        fits everything; "misses" lists the filters this product breaks), unknown (no filter heard),
        none (no product)."""
        rd = self.parser.parse(self.words, final=True)
        c = rd.constraints
        if all(c[f] is None for f in FIELDS + ("max_price", "min_price")) and not any(rd.excluded.values()):
            return {"status": "unknown", "misses": [], "fits": None}
        p = self.seen.get(pid)
        if p is None:
            return {"status": "none", "misses": [], "fits": self._final_n}
        misses = [f for f in FIELDS
                  if (c[f] is not None and p[f] not in c[f])
                  or p[f] in rd.excluded.get(f, ())]
        if c["max_price"] is not None and p["price"] > c["max_price"]:
            misses.append("max_price")
        if c["min_price"] is not None and p["price"] < c["min_price"]:
            misses.append("min_price")
        status = "closest" if misses else "exact" if self._final_n == 1 else "several"
        return {"status": status, "misses": misses, "fits": self._final_n}

    def _finish(self):
        rd = self.parser.parse(self.words, final=True)
        c = rd.constraints
        if all(c[f] is None for f in FIELDS + ("max_price", "min_price")) and not any(rd.excluded.values()):
            return None
        if pending_correction(rd):
            # "school bag, no, change that to <a word we don't know>": the field corrected last
            # is no longer what was said before the cue, so stop holding the shopper to it.
            before = [m for m in rd.mentions if m.end < rd.last_correction and not m.open]
            if before:
                rd.constraints[before[-1].field] = None
        cands = self._candidates(rd, final=True)
        self._final_n = None if cands is None else len(cands)
        if cands is not None and len(cands) == 1:
            return cands[0]["product_id"]
        if cands and c["colour"] and not pending_correction(rd):
            readings = isolated_readings(cands, rd)
            if len(readings) == 1:
                return readings[0]["product_id"]
            if (readings and not c["category"] and c["max_price"] is not None and not rd.corrections
                    and c["min_price"] is None and all(not item["size"] or c["size"] for item in readings)):
                return self._fallback(rd, readings, use_budget=True)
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
                if f not in ("max_price", "min_price") and m.values is not None:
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
                if relaxed:
                    if len(relaxed) == 1:
                        return relaxed[0]["product_id"]
                    break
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
        return self._fallback(rd, cands) or (None if rd.restart_at >= 0 else self.committed)

    def snapshot(self, final=False):
        """What the agent believes right now (for the demo UI). Uses only the pool already fetched."""
        rd = self.parser.parse(self.words, final=final)
        cands = self._candidates(rd, final=final, fetch=False) if self.words else None
        cons = {k: (sorted(v) if isinstance(v, set) else v) for k, v in rd.constraints.items()}
        return {"words": self.words, "constraints": cons, "open": sorted(rd.open_fields),
                "corrections": rd.corrections, "searches": self.searches,
                "candidates": None if cands is None else len(cands),
                "top": [{k: p[k] for k in ("product_id", "title", "brand", "category", "colour", "size", "price")} for p in (cands or [])[:5]],
                "committed": self.committed, "gate": self.last_gate, "outcome": self.outcome}

    # -- searching -------------------------------------------------------------------------------
    def _search(self, query, filters, k):
        self.searches += 1
        hits = self.tools.search(query=query, filters=filters, k=k)
        for h in hits:
            self.seen[h["product_id"]] = h
        return hits

    def _budget_left(self):
        return self.max_wasted is None or self.searches < 1 + self.max_wasted

    def _pool_key(self, rd):
        for f in ("brand", "category", "colour"):
            c = rd.constraints[f]
            if c is not None and len(c) == 1 and f not in rd.open_fields:
                return (f, next(iter(c)))
        return None

    def _candidates(self, rd, final, fetch=True):
        """Products every constraint allows, from the pool; None if the pool can't say yet."""
        known = sum(rd.constraints[f] is not None for f in FIELDS) + (rd.constraints["max_price"] is not None)
        key = self._pool_key(rd)
        if self.pool is not None and self.pool_key is not None:
            f, v = self.pool_key
            c = rd.constraints[f]
            if c is not None and v not in c:          # a correction moved us off the pool
                if fetch and key and key != self.pool_key and (self.searches == 0 or self._budget_left()):
                    self._fetch_pool(key)
                else:
                    return None
            elif c is None and final:
                if fetch and key and key != self.pool_key and self._budget_left():
                    self._fetch_pool(key)             # the pool's own filter was released
                else:
                    return None
            elif c is None and not final and f not in rd.open_fields:
                # the shopper took the pool's filter back mid-request ("any brand", "start over"):
                # the pool no longer covers what they might mean
                if fetch and key and known >= 2 and self._budget_left():
                    self._fetch_pool(key)
                else:
                    return None
        elif fetch and key and (known >= 2 or final):
            self._fetch_pool(key)
        if self.pool is None or self.pool_truncated:
            return None
        out = []
        for p in self.pool:
            if self._matches(p, rd):
                out.append(p)
        return out

    @staticmethod
    def _matches(p, rd, ignore=(), check_excluded=True):
        for f in FIELDS:
            if f in ignore:
                continue
            c = rd.constraints[f]
            if c is not None and p[f] not in c:
                return False
            if check_excluded and p[f] in rd.excluded.get(f, ()):
                return False
        if "max_price" not in ignore and rd.constraints["max_price"] is not None and p["price"] > rd.constraints["max_price"]:
            return False
        if "min_price" not in ignore and rd.constraints["min_price"] is not None and p["price"] < rd.constraints["min_price"]:
            return False
        return True

    def _fetch_pool(self, key):
        f, v = key
        self.pool = self._search("", {f: v}, POOL_K)
        self.pool_key = key
        self.pool_truncated = len(self.pool) >= POOL_K

    def _fallback(self, rd, cands, use_budget=False):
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
        text = " ".join(self.words[rd.restart_word:]) if rd.restart_at >= 0 else " ".join(self.words)
        if cands:                                     # several left: let keyword ranking choose
            ids = {p["product_id"] for p in cands}
            if use_budget:
                title_words = {word for item in cands for word in tokens(item["title"])}
                title_words.difference_update(word for item in cands for field in FIELDS
                                              for word in tokens(item[field]))
                text = " ".join(word for word in tokens(text) if word in title_words)
                if not text:
                    return max(cands, key=lambda item: item["price"])["product_id"]
            hits = self._search(text, filters, POOL_K if use_budget else 50)
            if use_budget:
                hits.sort(key=lambda hit: (hit["score"], hit["price"]), reverse=True)
            for h in hits:
                if h["product_id"] in ids:
                    return h["product_id"]
            return cands[0]["product_id"]
        dropped = set()
        for drop in (None, "max_price", "size", "colour", "brand", "category"):
            if drop is not None:
                filters.pop(drop, None)
                dropped.add(drop)
            if not self._budget_left() and self.searches:
                break
            hits = self._search(text, filters, 50)
            if not hits:
                continue
            strict = [h for h in hits if self._matches(h, rd, ignore=dropped, check_excluded=True)]
            if strict:
                if drop is None and self._final_n is None:
                    self._final_n = len(strict)
                return strict[0]["product_id"]
            relaxed = [h for h in hits if self._matches(h, rd, ignore=dropped, check_excluded=False)]
            if relaxed:
                if drop is None and self._final_n is None:
                    self._final_n = 0
                return relaxed[0]["product_id"]
            if drop is not None:
                return hits[0]["product_id"]
        return None
