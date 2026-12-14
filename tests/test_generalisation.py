"""Fresh vocabulary in full requests, including the prefix decisions."""
import unittest

from anticipate.agent import Agent
from evaluate import Tools


class Requests(unittest.TestCase):
    def setUp(self):
        self.agent = Agent(Tools())

    def ask(self, text):
        self.agent.start("test")
        commits = []
        for index, word in enumerate(text.split(), 1):
            result = self.agent.observe(word)
            if result.get("commit"):
                commits.append((index, result["commit"]))
        return commits, self.agent.seen.get(self.agent.finish())


class ShadeReadings(Requests):
    forms = (
        "Find {shade}-hued {item} for a recital",
        "What about {item} in a {shade}-toned finish",
        "I'll take {shade}-tinted {item}",
        "Something {shade}-ish please, {item}",
        "Can you get {item} in something {shade}-coloured",
        "Looking for {shade}-shaded {item} for my cousin",
    )

    def check_readings(self, cases, fits):
        for shade, item, expected in cases:
            for form in self.forms:
                text = form.format(shade=shade, item=item)
                with self.subTest(text=text):
                    commits, product = self.ask(text)
                    self.assertEqual(product["colour"], expected)
                    self.assertEqual(commits, [])
                    self.assertEqual(self.agent.outcome["status"], "several")
                    self.assertGreaterEqual(self.agent.outcome["fits"], fits)
                    self.assertEqual(self.agent.searches, 1)

    def test_one_isolating_reading(self):
        self.check_readings([
            ("indigo", "Strydo running shoes UK 8", "blue"),
            ("teal", "running shoes UK 10", "green"),
            ("ivory", "Tanaro kurtas size M", "beige"),
            ("khaki", "shirts size XL", "olive"),
            ("off-white", "kurtas size XS", "beige"),
        ], 3)

    def test_primary_shade_breaks_a_tie_only_at_finish(self):
        self.check_readings([
            ("indigo", "Strydo running shoes UK 7", "navy"),
            ("teal", "Strydo running shoes UK 8", "blue"),
            ("ivory", "Loomsy shirts size M", "white"),
            ("khaki", "Loomsy shirt size L", "beige"),
            ("off-white", "Loomsy sneakers size 10", "white"),
        ], 2)

    def test_a_specific_correction_overrides_the_shade(self):
        _, product = self.ask("ivory-toned Loomsy shirt size M, actually beige")
        self.assertEqual(product["colour"], "beige")
        self.assertEqual(self.agent.outcome["status"], "exact")


class PriceWindows(Requests):
    def test_partial_ceiling_can_eliminate_twins(self):
        units = "one two three four five six seven eight nine".split()
        for tens, digits, detail, item in [
            ("twenty", units, "grey size 8", "Urbanyx sandals"),
            ("thirty", units, "grey size 8", "Urbanyx sandals"),
            ("forty", units[1:], "green size 7", "Loomsy sneakers"),
            ("fifty", units[:4], "green size 7", "Loomsy sneakers"),
        ]:
            for digit in digits:
                prefix = f"Find {detail} under {tens}-{digit} hundred"
                text = f"{prefix} and forty rupees, {item} please"
                with self.subTest(text=text):
                    commits, product = self.ask(text)
                    self.assertEqual(commits, [(len(prefix.split()), product["product_id"])])
                    self.assertEqual(self.agent.outcome["status"], "exact")
                    self.assertEqual(self.agent.trace[len(prefix.split()) - 1][2], ["max_price"])
                    self.assertEqual(self.agent.searches, 1)

    def test_budget_suffix_can_still_admit_another_brand(self):
        prefix = "green size 7 under two thousand"
        for word in prefix.split():
            self.assertNotIn("commit", self.agent.observe(word))
        self.assertIn("max_price", self.agent.snapshot()["open"])
        _, first = self.ask(prefix + " rupees, running shoes")
        _, other = self.ask(prefix + " five hundred rupees, sneakers")
        self.assertNotEqual(first["brand"], other["brand"])


class CategoryPhrases(Requests):
    def test_unseen_compounds_in_ambiguous_pools(self):
        for filters, category, head, descriptors in [
            ("Loomsy white size M", "shirts", "top",
             "stonewashed-linen pressed-poplin double-button slub-linen micro-poplin"),
            ("Loomsy white size M", "t-shirts", "top",
             "lineart-graphic paisley-print micro-ribbed scoop-neck twice-combed"),
            ("Pacevo navy XXL", "hoodies", "top",
             "heather-brushed contrast-hood heavyweight-kangaroo embossed-logo sherpa-hood"),
            ("Pacevo navy XXL", "track pants", "bottoms",
             "ankle-cuffed twin-drawcord extra-stretchy ultralight-elastic mesh-lightweight"),
            ("Kudova navy UK 7", "sandals", "footwear",
             "contoured-footbed river-trek arch-cushion beach-flip moulded-footbed"),
            ("Tanaro maroon size XS", "kurtas", "wear",
             "mirror-embroidery mulberry-silk hand-embroidery brocade-silk heritage-churidar"),
        ]:
            for descriptor in descriptors.split():
                text = f"Show me {filters}, {descriptor} {head} for my cousin"
                with self.subTest(text=text):
                    commits, product = self.ask(text)
                    self.assertEqual(product["category"], category)
                    self.assertEqual(self.agent.outcome["status"], "exact")
                    self.assertEqual([pid for _, pid in commits], [product["product_id"]])

    def test_description_does_not_replace_an_explicit_category(self):
        _, product = self.ask("Loomsy white shirt size M for winter wear")
        self.assertEqual(product["category"], "shirts")
        reading = self.agent.parser.parse("brushed footwear".split(), final=True)
        self.assertIsNone(reading.constraints["category"])

    def test_consistent_noun_beats_a_material_or_style(self):
        for head, filters, category, modifiers in [
            ("bottoms", "Pacevo navy XXL", "track pants",
             "woven-satin triple-brushed polka-print crush-linen pinwale-corduroy "
             "double-quilted webbed-silk home-relaxed vintage-washed self-embroidery"),
            ("pack", "Urbanyx red", "backpacks",
             "weekender-cotton vegetable-leather carry-minimal cross-strap ripstop-fabric "
             "foam-padded distressed-washed small-field secure-pocket camp-adjustable"),
            ("phones", "Wavlo white", "headphones",
             "bass-adjustable ultra-slim ventilated-leather braided-strap boosted-bass "
             "low-profile-studio studio-wireless commute-bluetooth fold-flat hybrid-gaming"),
        ]:
            for modifier in modifiers.split():
                text = f"I'm after {modifier} {head}, {filters} please"
                with self.subTest(text=text):
                    _, product = self.ask(text)
                    self.assertEqual(self.agent.snapshot(True)["constraints"]["category"], [category])
                    self.assertEqual(product["category"], category)


class MissingNoun(Requests):
    def test_budget_ties_stay_off_screen(self):
        for filters, expected, words in [
            ("Urbanyx navy XS under 3100", "jackets", "anorak blouson cagoule windshirt macintosh"),
            ("Loomsy maroon M under 1000", "hoodies", "hoodjumper sweattop hoodup fleecezip kangaroo-top"),
            ("Loomsy black XS under 2300", "dresses", "pinafore kaftan chemise minidress promwear"),
            ("Kudova white UK 9 under 5700", "sneakers", "courtshoes streetkicks skate-shoes creepers plimsoll"),
            ("Pacevo grey XS under 2500", "track pants", "jogpants leisurepants warmups athleisure-trousers sweats"),
            ("Loomsy white XL under 1600", "shirts", "button-front dressshirt buttonthrough overshirts buttonup"),
        ]:
            for word in words.split():
                text = f"Could you get me {word} from {filters} for an outing"
                with self.subTest(text=text):
                    commits, product = self.ask(text)
                    self.assertEqual(commits, [])
                    self.assertEqual(self.agent.outcome["status"], "several")
                    self.assertEqual(product["category"], expected)

    def test_title_evidence_outweighs_spending_the_budget(self):
        _, product = self.ask("Urbanyx navy XS logo style under 3100")
        self.assertEqual(product["category"], "hoodies")
