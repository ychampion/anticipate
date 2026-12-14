"""The commit gate: is the one product left safe to show now?

If the constraints heard so far leave exactly one product, that product is provably the target
unless a later word *changes* a filter already given: a correction. So the gate only estimates
one thing, the chance that a correction is still coming, from how people talk:

  pending        a correction cue was heard and its new value hasn't arrived     -> never commit
  resolved       a correction already happened; a second one is rare
  complete_pause the request is complete and the shopper paused (",", ".") -- the
                 moment people say "no, change that to XL"
  pause          a pause since the product became unique
  introducer     this word introduces a value ("only", "from", "by", "under"...)
  complete       every filter given, no pause
  plain          anything else

Each (state, words held since the state began, capped at 2) has a confidence P: the smoothed share
of such moments in the training requests where the unique product really was the target, and s,
the typical share of the request still to come (tools/train_gate.py writes gate_table.json).
The score pays 0.6 x share for an early right commit and takes 1.0 for a wrong one, so the agent
commits when the expected gain P*0.6*s - (1-P) clears min_ev.
"""
import json
import os
from pathlib import Path

from . import lexicon as L
from .parser import tokenize

SIZELESS = {"caps", "watches", "headphones", "wallets", "backpacks"}
INTRODUCERS = {"only", "from", "by", "in", "size", "uk", "waist", "budget", "under", "below",
               "within", "max", "and", "also", "or", "make", "change", "of", "ka", "the", "brand",
               "colour", "color", "not", "less", "up", "upto", "rs", "for", "than", "aur", "matlab",
               "number", "like", "um", "uh", "hmm", "oh", "plus", "with", "wala", "wali"}
TABLE_PATH = Path(__file__).with_name("gate_table.json")
STATES = ("resolved", "complete_pause", "pause", "introducer", "complete", "plain")


def complete(rd, product):
    """Every filter a shopper can give has been given, so only filler or a correction can follow."""
    c = rd.constraints
    return all(c[f] is not None for f in ("category", "colour", "brand", "max_price")) and (
        c["size"] is not None or product["category"] in SIZELESS)


def pending_correction(rd):
    """A correction cue with no new value after it yet ("... size 8, sorry, ...")."""
    return rd.last_correction >= 0 and not any(m.start > rd.last_correction and not m.open
                                               for m in rd.mentions)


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
        """history: per word so far, (stop?, complete?) ; onset: word index (1-based) where the
        product became unique. Returns (state, words held)."""
        t = len(history)
        if pending_correction(rd):
            return "pending", 0
        if rd.corrections > 0:
            return "resolved", min(t - onset, 2)
        pauses = [k for k in range(onset, t + 1) if history[k - 1][0]]
        if pauses:
            p = pauses[-1]
            return ("complete_pause" if history[p - 1][1] else "pause"), min(t - p, 2)
        if history[-1][2]:
            return "introducer", 0
        if history[-1][1]:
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


def word_features(word, rd, product):
    tk = tokenize(L.romanise(word))
    return (tk.stop, bool(product) and complete(rd, product), tk.text in INTRODUCERS)
