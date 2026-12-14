"""Odd inputs a shopper might type: the agent must never crash, and must read these the way a person would."""
import random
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
    commits = []
    for w in text.split():
        out = agent.observe(w) or {}
        if out.get("commit"):
            commits.append(out["commit"])
    final = agent.finish()
    return agent, commits, CAT.get(final)


class Robust(unittest.TestCase):
    def test_never_crashes_on_noise(self):
        rng = random.Random(404)
        vocab = ["black", "no", "wait", "size", "under", "Pacevo", "9", "₹", "k", "2.5k", "not", "any", "colour",
                 "start", "over", "between", "and", "half", "extra", "double", "XL", ",", ".", "!!", "", "\t",
                 "काले", "जूते", "हज़ार", "डेढ़", "🙂", "a" * 300, "1e9", "-5", "0", "₹₹", "nahi", "matlab",
                 "forget", "the", "brand", "running", "shoes", "t", "shirt", "sau", "saadhe", "se", "zyada"]
        for _ in range(400):
            words = [rng.choice(vocab) for _ in range(rng.randint(0, 25))]
            tools = E.Tools()
            agent = Agent(tools)
            agent.start("fuzz")
            for w in words:
                agent.observe(w)
            agent.finish()
            agent.snapshot()

    def test_brand_ruled_out(self):
        agent, commits, p = ask("not Pacevo black running shoes size 9 under 4000")
        self.assertEqual(commits, [])
        self.assertEqual(agent.outcome["status"], "closest")
        self.assertIn("brand", agent.outcome["misses"])

    def test_but_is_not_a_negation(self):
        _, _, p = ask("running shoes size 9 but in black from Pacevo")
        self.assertEqual((p["colour"], p["brand"]), ("black", "Pacevo"))

    def test_field_taken_back(self):
        agent, commits, _ = ask("Loomsy shirt navy M under 2000 brand doesn't matter")
        self.assertEqual(commits, [])
        self.assertEqual(agent.outcome["status"], "several")

    def test_start_over(self):
        _, _, p = ask("Loomsy shirt navy M, start over, Tikkra watch blue under 5000")
        self.assertEqual((p["brand"], p["category"], p["colour"]), ("Tikkra", "watches", "blue"))

    def test_price_floor(self):
        agent, _, p = ask("Pacevo running shoes size 9 between 3000 and 4000 black")
        rd = agent.parser.parse(agent.words, final=True)
        self.assertEqual((rd.constraints["min_price"], rd.constraints["max_price"]), (3000, 4000))
        self.assertEqual(p["product_id"], "P0063")

    def test_devanagari(self):
        _, commits, p = ask("मुझे काले रनिंग शूज चाहिए साइज़ ९ ४००० तक")
        self.assertEqual(p["product_id"], "P0063")
        self.assertEqual(commits, ["P0063"])
        agent, _, _ = ask("नीली जींस 32 नंबर डेढ़ हज़ार के अंदर")
        rd = agent.parser.parse(agent.words, final=True)
        self.assertEqual((rd.constraints["size"], rd.constraints["max_price"]), ({"32"}, 1500))

    def test_budget_that_nothing_meets(self):
        # the only black size-9 running shoe costs 3,899: the agent says so instead of pretending
        agent, _, p = ask("black running shoes size nine under two thousand")
        self.assertEqual(agent.outcome, {"status": "closest", "misses": ["max_price"], "fits": 0})
        self.assertEqual(p["product_id"], "P0063")


if __name__ == "__main__":
    unittest.main()
