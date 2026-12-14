"""Showing a product before it is the only match, and waiting where people take things back."""
import collections
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import evaluate as E                                    # noqa: E402
from anticipate.agent import Agent, possible_targets   # noqa: E402
from anticipate.parser import FIELDS                   # noqa: E402
from search import load_catalogue                      # noqa: E402


def reading(max_price=None, min_price=None, open_fields=()):
    return types.SimpleNamespace(open_fields=set(open_fields),
                                 constraints={"max_price": max_price, "min_price": min_price})


def twins():
    """Two catalogue products alike in everything but price, and one product unlike any other."""
    groups = collections.defaultdict(list)
    for p in load_catalogue():
        groups[tuple(p[f] for f in FIELDS)].append(p)
    pair = next(sorted(g, key=lambda p: p["price"]) for g in groups.values()
                if len(g) == 2 and g[0]["price"] != g[1]["price"])
    single = next(g[0] for g in groups.values() if len(g) == 1)
    return pair, single


def commits(text):
    agent = Agent(E.Tools())
    agent.start("t")
    seen = []
    for n, w in enumerate(text.split(), 1):
        out = agent.observe(w) or {}
        if out.get("commit"):
            seen.append((n, out["commit"]))
    return seen, agent.finish()


class Twins(unittest.TestCase):
    def test_a_budget_can_only_single_out_the_cheaper_twin(self):
        (cheap, dear), single = twins()
        self.assertEqual(possible_targets([dear, cheap, single], reading()), [cheap, single])

    def test_twins_left_inside_a_stated_budget_are_both_ruled_out(self):
        (cheap, dear), single = twins()
        self.assertEqual(possible_targets([cheap, dear, single], reading(max_price=10 ** 6)), [single])

    def test_equal_prices_leave_no_one(self):
        (cheap, dear), _ = twins()
        same = dict(dear, price=cheap["price"])
        self.assertEqual(possible_targets([cheap, same], reading()), [])

    def test_no_guess_while_a_phrase_is_open_or_a_floor_is_set(self):
        (cheap, dear), _ = twins()
        self.assertEqual(possible_targets([cheap, dear], reading(open_fields=["colour"])), [cheap, dear])
        self.assertEqual(possible_targets([cheap, dear], reading(min_price=100)), [cheap, dear])

    def test_shown_before_the_budget_is_said(self):
        seen, final = commits("show me size 9 Kudova blue jogging shoes not more than 2.5k")
        self.assertEqual([pid for _, pid in seen], ["P0048"])
        self.assertLess(seen[0][0], 8)
        self.assertEqual(final, "P0048")


class Boundary(unittest.TestCase):
    def test_waits_through_a_full_stop(self):
        seen, final = commits("can you find me red bag pack under ₹1000. wait, I meant in black")
        self.assertEqual([pid for _, pid in seen], ["P0919"])
        self.assertEqual(final, "P0919")

    def test_waits_after_a_colour_said_last(self):
        seen, final = commits("Strydo jogging shoes not more than twenty five hundred size 10 UK in white "
                              "make that in red need it this week")
        self.assertEqual([pid for _, pid in seen], ["P0073"])
        self.assertEqual(final, "P0073")


if __name__ == "__main__":
    unittest.main()
