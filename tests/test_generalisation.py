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


class TypedSizes(Requests):
    def test_near_spelling_only_in_a_size_slot(self):
        for size, spellings in [
            ("S", "smalz smail smaal smoll smadl smally smaall smalx samll smafl"),
            ("M", "midium meidum mediom medimu mediun mediium meedium mediam mdeium meduim"),
            ("L", "laarge larje largy lerge largg lagre larhe largr lrage larrge"),
        ]:
            for index, word in enumerate(spellings.split()):
                label = f"size {word}" if index % 2 else f"{word} size"
                text = f"Tanaro maroon kurta {label} under 1400 for my recital"
                with self.subTest(text=text):
                    commits, product = self.ask(text)
                    self.assertEqual(product["size"], size)
                    self.assertEqual([pid for _, pid in commits], [product["product_id"]])
                    self.assertIsNone(self.agent.parser.parse([word], final=True).best["size"])

    def test_typed_numbers_before_another_filter(self):
        for cue in ("uk:", "uk=", "uk-", "size:", "sz=", "sz-"):
            for number, word in enumerate("seven eight nine ten eleven".split(), 7):
                prefix = f"Show me Strydo blue running shoes {cue}{word}"
                with self.subTest(prefix=prefix):
                    commits, product = self.ask(prefix + " under 9000 for cross-country practice")
                    self.assertEqual(product["size"], str(number))
                    self.assertEqual(commits, [(len(prefix.split()), product["product_id"])])

    def test_size_degree_before_the_unit(self):
        for shade, item in [("navy", "Tanaro shirt"), ("white", "Loomsy shirt"), ("beige", "Loomsy shirt"),
                            ("maroon", "Tanaro kurta"), ("yellow", "Mehrin kurta")]:
            for suffix in ("hued", "ish", "tinted", "toned", "coloured", "shaded"):
                prefix = f"Find {shade}-{suffix} {item} size double"
                with self.subTest(prefix=prefix):
                    commits, product = self.ask(prefix + " XL for an excursion")
                    self.assertEqual(product["size"], "XXL")
                    self.assertEqual(commits, [(len(prefix.split()), product["product_id"])])

    def test_open_size_can_still_have_several_completions(self):
        for text in ("Tanaro maroon kurta size extra", "Tanaro blue jeans waist thirty"):
            self.agent.start("test")
            for word in text.split():
                self.assertNotIn("commit", self.agent.observe(word))
            self.assertIn("size", self.agent.snapshot()["open"])


class RequiredBudget(Requests):
    def check_before_budget(self, cases):
        for shade, detail, limit in cases:
            for suffix in ("hued", "ish", "tinted", "toned", "coloured", "shaded"):
                prefix = f"Find {shade}-{suffix} {detail}"
                with self.subTest(prefix=prefix):
                    commits, product = self.ask(f"{prefix} under {limit} for my trip")
                    self.assertEqual(self.agent.outcome["status"], "exact")
                    self.assertEqual(commits, [(len(prefix.split()), product["product_id"])])
                    self.assertGreater(self.agent.trace[len(prefix.split()) - 2][1], 1)

    def test_price_required_even_after_a_brand_pause(self):
        self.check_before_budget([
            ("grey", "backpack from Zentrail,", 1100), ("black", "backpack by Packwise,", 1000),
            ("green", "backpack from Urbanyx,", 1500), ("red", "backpack by Zentrail,", 1500),
            ("blue", "headphones by Wavlo,", 800),
        ])

    def test_unbroken_price_pair(self):
        self.check_before_budget([
            ("gulabi", "Tanaro shirt size M", 1000), ("ebony", "Mehrin dress size M", 1500),
            ("alabaster", "Tanaro kurta size M", 1100), ("graphite", "Urbanyx hoodie size M", 1100),
            ("sandy", "Zentrail jacket size M", 3700),
        ])
