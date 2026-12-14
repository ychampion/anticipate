"""The commit gate: is the one product left safe to show now?

If only one product can be singled out, a correction is the remaining risk. The gate
estimates the chance of that correction from the words heard so far:

  pending        a correction cue was heard and its new value hasn't arrived     -> never commit
  resolved       a correction already happened; a second one is rare
  projected      only one match can become unique, and the request is continuing
  boundary       a risky phrase ending or a possible correction lead: price one word of waiting
  complete_pause the request is complete and the shopper paused (",", ".") -- the
                 moment people say "no, change that to XL"
  pause          a pause since the product became unique
  introducer     this word introduces a value ("only", "from", "by", "under"...)
  complete       every filter given, no pause
  plain          anything else

Each (state, words held since the state began, capped at 2) has a confidence P: the smoothed share
of such moments in the training requests where the unique product really was the target, and s,
the share at stake (one word at a boundary, otherwise the typical remaining share).
The score pays 0.6 x share for an early right commit and takes 1.0 for a wrong one, so the agent
commits when the expected gain P*0.6*s - (1-P) clears min_ev.
"""
import json
import os
from pathlib import Path
from typing import NamedTuple

from . import lexicon as L
from .parser import FIELDS, tokenize

SIZELESS = {"caps", "watches", "headphones", "wallets", "backpacks"}
INTRODUCERS = {"only", "from", "by", "in", "size", "uk", "waist", "budget", "under", "below",
               "within", "max", "and", "also", "or", "make", "change", "of", "ka", "the", "brand",
               "colour", "color", "not", "less", "up", "upto", "rs", "for", "than", "aur", "matlab",
               "number", "like", "um", "uh", "hmm", "oh", "plus", "with", "wala", "wali"}
TABLE_PATH = Path(__file__).with_name("gate_table.json")
STATES = ("resolved", "projected", "boundary", "complete_pause", "pause", "introducer", "complete", "plain")
PRICE_START = L.PRICE_CUES | {"up"} | set(L.HI_FIXED) | set(L.HI_FRACTIONS)
REPAIR_START = {"no", "not", "or", "i", "my", "hold", "change"}


class Features(NamedTuple):
    stop: bool
    complete: bool
    text: str
    projected: bool
    hard_stop: bool
    final_colour: bool


def described(rd, product):
    constraints = rd.constraints
    return bool(constraints["category"] and constraints["colour"] and (
        constraints["size"] or product["category"] in SIZELESS))


def complete(rd, product):
    """Every filter a shopper can give has been given, so only filler or a correction can follow."""
    c = rd.constraints
    return described(rd, product) and c["brand"] is not None and c["max_price"] is not None


def can_anticipate(word, rd, product, history, candidates):
    """Don't rely on a future filter at the very place a shopper might retract a value."""
    token = tokenize(L.romanise(word))
    if pending_correction(rd) or token.text in REPAIR_START:
        return False
    if rd.corrections or token.text in ("also", "and", "plus", "aur"):
        return True
    if (rd.ends_value and described(rd, product) and rd.constraints["brand"]
            and rd.constraints["max_price"] is None
            and all(item[field] == product[field] for item in candidates for field in FIELDS)):
        # No remaining attribute except the budget can separate these rows.
        tiers = {item["price"] for item in candidates}
        if rd.mentions[-1].field == "brand" or (len(tiers) == 2 and not token.stop):
            return True
    if token.stop or word.endswith("."):
        return False
    if "max_price" in rd.open_fields or not described(rd, product):
        return True
    if rd.constraints["max_price"] is not None:
        return False
    if token.text in PRICE_START:
        return not history or not history[-1].stop or history[-1].text in L.SIZE_CUES
    return bool(history and not history[-1].stop and rd.mentions[-1].field in ("brand", "category"))


def pending_correction(rd):
    """A correction cue with no new value after it yet ("... size 8, sorry, ...")."""
    return rd.last_correction >= 0 and not any(m.start > rd.last_correction and not m.open
                                               for m in rd.mentions)


def at_boundary(history, rd, onset, pauses):
    """A trailing shade or size can still have a suffix before the correction cue."""
    first, current = history[onset - 1], history[-1]
    fresh = len(history) == onset
    if current.text in ("only", "from", "by") and not rd.constraints["brand"]:
        return True
    if first.final_colour and current.final_colour:
        if fresh or current.stop or current.text in L.COLOUR_WORDS:
            return True
        if pauses and current.text in PRICE_START | {"to", "more"}:
            return True
    if rd.mentions and rd.mentions[-1].field == "size":
        if current.complete and "size" in rd.open_fields and rd.best["size"]:
            return True
        if fresh and current.stop and not current.complete:
            return True
        labelled = onset > 1 and history[onset - 2].text in L.SIZE_CUES
        if first.complete and first.text in L.LETTER_SIZES and not labelled:
            return fresh or current.text == "size"
    return False


class Gate:
    def __init__(self, min_ev=None, table=None, wait_complete=None):
        self.min_ev = float(os.environ.get("AGENTX_MIN_EV", "0.0")) if min_ev is None else min_ev
        # hold one word when the request has just become complete with no pause yet
        self.wait_complete = (os.environ.get("AGENTX_WAIT_COMPLETE") == "1") if wait_complete is None \
            else wait_complete
        if table is None:
            table = json.loads(TABLE_PATH.read_text()) if TABLE_PATH.exists() else {}
        self.table = table

    @staticmethod
    def state(history, rd, product, onset):
        """Return the decision state and words held since onset or the latest pause."""
        t = len(history)
        if pending_correction(rd):
            return "pending", 0
        current = history[-1]
        if current.hard_stop or current.text in REPAIR_START:
            return "boundary", 0
        if rd.corrections > 0:
            if current.stop and t == onset:
                return "boundary", 0
            return "resolved", min(t - onset, 2)
        if current.projected:
            return "projected", 0
        pauses = [k for k in range(onset, t + 1) if history[k - 1].stop]
        if at_boundary(history, rd, onset, pauses):
            return "boundary", 0
        if pauses:
            p = pauses[-1]
            return ("complete_pause" if history[p - 1].complete else "pause"), min(t - p, 2)
        if current.text in INTRODUCERS:
            return "introducer", 0
        if current.complete:
            return "complete", min(t - onset, 2)
        return "plain", min(t - onset, 2)

    def confidence(self, history, rd, product, onset):
        name, held = self.state(history, rd, product, onset)
        if name == "pending" or (self.wait_complete and name == "complete" and held == 0):
            return 0.0, -1.0, name, held
        p, s = self.table.get(name, {}).get(str(held), (0.0, 0.0))
        return p, p * 0.6 * s - (1 - p), name, held

    def should_commit(self, ev):
        return ev > self.min_ev


def word_features(word, rd, product, projected=False):
    tk = tokenize(L.romanise(word))
    hard_stop = word.endswith((".", "!", "?", ";", "—", "–", "--"))
    final_colour = bool(product and rd.mentions and rd.mentions[-1].field == "colour"
                        and rd.constraints["brand"] and described(rd, product))
    return Features(tk.stop or hard_stop, bool(product) and complete(rd, product), tk.text,
                    projected, hard_stop, final_colour)
