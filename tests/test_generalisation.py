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
