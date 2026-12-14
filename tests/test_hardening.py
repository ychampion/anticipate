"""Regression tests for parser, gate, lexicon, and agent hardening fixes."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import evaluate as E                       # noqa: E402
from anticipate.agent import Agent        # noqa: E402
from search import load_catalogue         # noqa: E402

CAT = {p["product_id"]: p for p in load_catalogue()}


def ask(text):
    tools = E.Tools()
    agent = Agent(tools)
    agent.start("t")
    words = text if isinstance(text, list) else text.split()
    commits = []
    for w in words:
        out = agent.observe(w) or {}
        if out.get("commit"):
            commits.append(out["commit"])
    final = agent.finish()
    return agent, commits, CAT.get(final)


class HardeningTests(unittest.TestCase):
    def test_trailing_instead_keeps_replacement(self):
        _, _, p = ask("lemon yellow crew neck tshirt in XL — hold on, make it 2XL instead")
        self.assertEqual(p["product_id"], "P0284")
        _, _, p2 = ask("Carrafel black cardholder under 1000 — wait, camel tan instead")
        self.assertEqual(p2["product_id"], "P1062")

    def test_instead_of_excludes_old_value(self):
        agent, _, _ = ask("white sneakers instead of black, size 8, Kudova")
        rd = agent.parser.parse(agent.words, final=True)
        self.assertEqual(rd.constraints["colour"], {"white"})
        self.assertIn("black", rd.excluded["colour"])

    def test_price_cue_does_not_bleed_into_one_more_thing(self):
        agent, _, p = ask("looking for Zentrail sweat pants in large under 2k. one more thing, smoke grey")
        rd = agent.parser.parse(agent.words, final=True)
        self.assertEqual(rd.constraints["max_price"], 2000)
        self.assertEqual(p["product_id"], "P0792")

    def test_glued_currency_prefixes(self):
        _, _, p1 = ask("chocolate brown leather bifold wallet by Carrafel, Rs.700 or less")
        self.assertEqual(p1["product_id"], "P1071")
        _, _, p2 = ask("jet black chronograph from Tikkra, below Rs.4300")
        self.assertEqual(p2["product_id"], "P1028")

    def test_em_dash_propagates_pause_before_correction(self):
        _, commits, p = ask("Strydo charcoal grey marathon shoes, under 5700, UK 7 — my bad, UK 8")
        self.assertEqual(commits, [])
        self.assertEqual(p["product_id"], "P0032")

    def test_size_formats_and_number_dot(self):
        agent, _, p1 = ask("sky blue straight jeans from Tanaro, W30, max Rs 3800")
        self.assertEqual(p1["product_id"], "P0421")
        _, _, p2 = ask("jet black slim jeans by Urbanyx, 34W, max 2000")
        self.assertEqual(p2["product_id"], "P0395")
        rd = agent.parser.parse("Zentrail grey joggers size-M below 1700".split(), final=True)
        self.assertEqual(rd.constraints["size"], {"M"})
        rd = agent.parser.parse("Strydo olive sandals size=9 below 1k".split(), final=True)
        self.assertEqual(rd.constraints["size"], {"9"})
        rd = agent.parser.parse("Kudova white sneakers, 9 no., under 6200".split(), final=True)
        self.assertEqual(rd.constraints["size"], {"9"})
        self.assertEqual(rd.corrections, 0)

    def test_compound_category_and_colour_preservation(self):
        agent = Agent(E.Tools())
        rd = agent.parser.parse("Zentrail navy jogger pants large under 2000".split(), final=True)
        self.assertEqual(rd.constraints["category"], {"track pants"})
        rd = agent.parser.parse("Northweft blue jeans pants waist 32".split(), final=True)
        self.assertEqual(rd.constraints["category"], {"jeans"})
        rd = agent.parser.parse("Tanaro green kurta pajama M".split(), final=True)
        self.assertEqual(rd.constraints["category"], {"kurtas"})
        rd = agent.parser.parse("moss green windbreaker from Northweft medium under 1750".split(), final=True)
        self.assertEqual(rd.constraints["colour"], {"green", "olive"})

    def test_indian_vocabulary_and_lower_guard(self):
        agent = Agent(E.Tools())
        rd = agent.parser.parse("Loomsy cream shirt small saade teen hazaar ke andar".split(), final=True)
        self.assertEqual(rd.constraints["max_price"], 3500)
        rd = agent.parser.parse("Urbanyx ke bhoore sandals 7 number".split(), final=True)
        self.assertEqual(rd.constraints["colour"], {"brown"})
        rd = agent.parser.parse("Strydo का ग्रे लोअर चाहिए साइज L 2000 तक".split(), final=True)
        self.assertEqual(rd.constraints["category"], {"track pants"})
        rd = agent.parser.parse("black running shoes lower than 4000".split(), final=True)
        self.assertEqual(rd.constraints["category"], {"running shoes"})
        self.assertEqual(rd.constraints["max_price"], 4000)

    def test_half_and_unavailable_sizes_are_not_rounded_to_exact(self):
        for q, expected_sz in [
            ("black Pacevo running shoes size 8.5 under 4000", {"8.5"}),
            ("black Pacevo running shoes size nine and a half under 4000", {"9.5"}),
            ("blue Northweft jeans waist 31 under 2000", {"31"}),
            ("Pacevo black running shoes saadhe aath number under 4000", {"8.5"}),
        ]:
            agent, _, _ = ask(q)
            rd = agent.parser.parse(agent.words, final=True)
            self.assertEqual(rd.constraints["size"], expected_sz, q)
            self.assertEqual(agent.outcome["status"], "closest", q)
            self.assertIn("size", agent.outcome["misses"], q)

    def test_negative_and_comparison_and_range_prices(self):
        agent, _, _ = ask("black Pacevo running shoes size 9 under -500")
        rd = agent.parser.parse(agent.words, final=True)
        self.assertEqual(rd.constraints["max_price"], -500)
        self.assertEqual(agent.outcome["status"], "closest")

        agent, _, _ = ask("Pacevo black running shoes size 9, >5000")
        rd = agent.parser.parse(agent.words, final=True)
        self.assertEqual(rd.constraints["min_price"], 5000)
        self.assertIsNone(rd.constraints["max_price"])
        self.assertEqual(agent.outcome["status"], "closest")
        self.assertIn("min_price", agent.outcome["misses"])

        agent, _, p = ask("Pacevo black running shoes size 9, 2000-4000")
        rd = agent.parser.parse(agent.words, final=True)
        self.assertEqual((rd.constraints["min_price"], rd.constraints["max_price"]), (2000, 4000))
        self.assertEqual(p["product_id"], "P0063")

        agent, _, _ = ask("Pacevo black running shoes size 9, from 5000 to 7000")
        rd = agent.parser.parse(agent.words, final=True)
        self.assertEqual((rd.constraints["min_price"], rd.constraints["max_price"]), (5000, 7000))
        self.assertEqual(agent.outcome["status"], "closest")

    def test_negations_across_fields_and_self_negation(self):
        agent, _, p = ask("black Pacevo running shoes size 9, actually not black")
        self.assertNotEqual(p["colour"], "black")
        self.assertEqual(agent.outcome["status"], "several")

        _, _, p = ask("running shoes not sneakers in black size 9")
        self.assertEqual(p["category"], "running shoes")

        agent, _, p = ask("black hoodies, avoid Pacevo and Strydo, size M")
        self.assertNotIn(p["brand"], ("Pacevo", "Strydo"))

        _, _, p = ask("running shoes size 9 never black under 5000")
        self.assertNotEqual(p["colour"], "black")

        agent, _, _ = ask("black running shoes size 9, not Pcevo")
        self.assertIn("Pacevo", agent.parser.parse(agent.words, final=True).excluded["brand"])
        self.assertEqual(agent.outcome["status"], "closest")

        _, _, p = ask("white sneakers size 8, except Loomsy")
        self.assertNotEqual(p["brand"], "Loomsy")

    def test_takebacks_and_restarts_and_empty_inputs(self):
        agent, _, _ = ask("Pacevo black running shoes size 9 under 4000, never mind the colour")
        self.assertEqual(agent.outcome["status"], "several")

        agent, _, p = ask("Pacevo black running shoes size 9 under 2000, budget no limit")
        self.assertEqual(p["product_id"], "P0063")
        self.assertEqual(agent.outcome["status"], "exact")

        agent, _, p = ask("black Pacevo running shoes size 9 under 4000, reset")
        self.assertIsNone(p)
        self.assertEqual(agent.outcome["status"], "unknown")

        for empty_inp in ([], ["   ", "\t", ""], "hello, are you open?"):
            agent, commits, p = ask(empty_inp)
            self.assertEqual(commits, [])
            self.assertIsNone(p)
            self.assertEqual(agent.outcome["status"], "unknown")

    def test_sizeless_category_does_not_match_size(self):
        agent, commits, p = ask("under 900 size 9 black Pacevo running shoes")
        self.assertEqual(commits, [])
        self.assertEqual(p["product_id"], "P0063")
        self.assertEqual(agent.outcome["status"], "closest")

        agent, _, p = ask("caps in size XL black Urbanyx")
        self.assertEqual(p["category"], "caps")
        self.assertEqual(agent.outcome["status"], "closest")
        self.assertIn("size", agent.outcome["misses"])

    def test_outcome_honest_on_ambiguous_category_and_stale_pool_release(self):
        agent, _, _ = ask("can I return shoes if size 9 doesn't fit?")
        self.assertEqual(agent.outcome["status"], "several")
        self.assertGreater(agent.outcome["fits"], 1)

        agent, _, _ = ask("Pacevo shoes size 9, any brand")
        self.assertEqual(agent.outcome["status"], "several")
        self.assertGreater(agent.outcome["fits"], 10)

    def test_glued_punctuation_and_slash_alternatives(self):
        _, _, p = ask("black;Pacevo;running shoes;size=9;max:4000")
        self.assertEqual(p["product_id"], "P0063")

        agent, _, _ = ask("Pacevo black hoodie M/L under 1500")
        rd = agent.parser.parse(agent.words, final=True)
        self.assertEqual(rd.constraints["size"], {"M", "L"})
        self.assertEqual(agent.outcome["status"], "several")

    def test_no_crashes_on_overflow_and_devanagari_newline_and_snapshot_zero_search(self):
        for bad in (["under", "9" * 400], ["under", "9" * 308 + "k"], ["काला\nजूता"]):
            agent, _, _ = ask(bad)
            self.assertIn(agent.outcome["status"], ("unknown", "several", "exact", "closest", "none"))

        tools = E.Tools()
        agent = Agent(tools)
        self.assertEqual(agent.snapshot()["words"], [])
        agent.start("s1")
        agent.observe("Pacevo")
        agent.observe("black")
        before = tools.searches
        agent.snapshot(final=True)
        self.assertEqual(tools.searches, before)

        # No state leak across requests
        agent.start("s2")
        self.assertIsNone(agent.finish())
        self.assertEqual(agent.outcome["status"], "unknown")


if __name__ == "__main__":
    unittest.main()
