"""Behaviour tests for the parser and gate:  python -m unittest discover tests"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import evaluate as E                                   # noqa: E402
from anticipate.agent import Agent                    # noqa: E402

agent = Agent(E.Tools())
P = agent.parser


def cons(text, final=True):
    return P.parse(text.split(), final=final).constraints


class ParserTests(unittest.TestCase):
    def test_size_phrasings(self):
        self.assertEqual(cons("sneakers my size is nine")["size"], {"9"})
        self.assertEqual(cons("sneakers I wear a nine")["size"], {"9"})
        self.assertEqual(cons("sneakers size: 9")["size"], {"9"})
        self.assertEqual(cons("sneakers size no. 9")["size"], {"9"})
        self.assertEqual(cons("hoodie extra-large")["size"], {"XL"})
        self.assertEqual(cons("hoodie size double extra large")["size"], {"XXL"})
        self.assertEqual(cons("hoodie 2 XL")["size"], {"XXL"})

    def test_more_correction_cues(self):
        self.assertEqual(cons("sneakers size 9 strike that 10")["size"], {"10"})
        self.assertEqual(cons("sneakers size 9 correction 10")["size"], {"10"})
        self.assertEqual(cons("sneakers size 9 nahi nahi das")["size"], {"10"})
        self.assertEqual(cons("sneakers white wait no black")["colour"], {"black"})
        self.assertEqual(cons("sneakers no black")["colour"], None)        # still a negation

    def test_unreadable_correction_releases_the_old_value(self):
        a = Agent(E.Tools())
        a.start("t")
        for w in "I'd like within Rs. 5,000 casual shoes or rather layer, brown XL Zentrail".split():
            a.observe(w)
        self.assertEqual(a.finish(), "P0749")                             # the brown Zentrail jacket

    def test_last_mention_wins(self):
        self.assertEqual(cons("black -- no wait, white sneakers")["colour"], {"white"})
        self.assertEqual(cons("size eight actually six slides")["size"], {"6"})

    def test_compound_colour_is_one_colour(self):
        self.assertEqual(cons("navy blue tee")["colour"], {"navy"})
        self.assertEqual(cons("olive green jacket")["colour"], {"olive"})

    def test_phrases(self):
        self.assertEqual(cons("running sneakers")["category"], {"running shoes"})
        self.assertEqual(cons("casual shoes")["category"], {"sneakers"})
        self.assertEqual(cons("tee shirt")["category"], {"t-shirts"})
        self.assertEqual(cons("shoes")["category"], {"running shoes", "sneakers"})

    def test_prices(self):
        self.assertEqual(cons("under forty five hundred")["max_price"], 4500)
        self.assertEqual(cons("below one thousand five hundred")["max_price"], 1500)
        self.assertEqual(cons("saadhe teen hazaar tak")["max_price"], 3500)
        self.assertEqual(cons("pandrah sau se kam")["max_price"], 1500)
        self.assertEqual(cons("within 1.1k")["max_price"], 1100)
        self.assertEqual(cons("budget ₹ 1,500")["max_price"], 1500)
        self.assertEqual(cons("two and a half thousand max")["max_price"], 2500)

    def test_open_price_stays_loose(self):
        # "under one thousand ..." may still become 1500: the bound must not cut it off
        rd = P.parse("under one thousand".split(), final=False)
        self.assertIn("max_price", rd.open_fields)
        self.assertGreaterEqual(rd.constraints["max_price"], 1999)

    def test_sizes(self):
        self.assertEqual(cons("UK 10")["size"], {"10"})
        self.assertEqual(cons("double XL")["size"], {"XXL"})
        self.assertEqual(cons("32 waist jeans")["size"], {"32"})
        self.assertEqual(cons("das number sneakers")["size"], {"10"})

    def test_hindi_do_is_not_a_number_alone(self):
        self.assertIsNone(cons("do you have black caps")["max_price"])

    def test_negation_excludes(self):
        rd = P.parse("caps not black".split(), final=True)
        self.assertIn("black", rd.excluded["colour"])


class AgentTests(unittest.TestCase):
    def run_words(self, text):
        agent.start("t")
        commits = [o["commit"] for w in text.split() if (o := agent.observe(w)) and o.get("commit")]
        return commits, agent.finish()

    def test_never_commits_while_correction_pending(self):
        agent.start("t")
        for w in "I need Pacevo navy tshirt medium, below eight hundred. no,".split():
            out = agent.observe(w)
        self.assertNotIn("commit", out)

    def test_one_search_per_plain_request(self):
        agent.start("t")
        agent.tools.searches = 0
        for w in "show me olive Urbanyx size 6 UK slides not more than seven hundred".split():
            agent.observe(w)
        agent.finish()
        self.assertEqual(agent.tools.searches, 1)


if __name__ == "__main__":
    unittest.main()
