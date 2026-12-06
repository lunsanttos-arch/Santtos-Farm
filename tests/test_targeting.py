from dataclasses import asdict
from pathlib import Path
import tempfile
import unittest
from PIL import Image, ImageDraw
from prototype.vision import calibrate, observe, classify_target_patch, target_is_allowed
from prototype.core import WarlockPolicy


class TargetingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.folder = Path(self.temp.name)
        self.frame = Image.new("RGB", (300, 150), "#101010")
        boxes = {"health": [10, 10, 110, 20], "energy": [10, 30, 110, 40],
                 "target": [160, 10, 260, 20], "hostile": [160, 30, 220, 40],
                 "combat": [40, 80, 50, 90]}
        colors = {"health": "#00cc40", "energy": "#0055ff", "target": "#00cc40",
                  "hostile": "#ff2020", "combat": "#eebb20"}
        draw = ImageDraw.Draw(self.frame)
        self.profile = {"class": "warlock", "geometry": [0, 0, 300, 150], "regions": {}}
        self.box = boxes["hostile"]
        for name, box in boxes.items():
            draw.rectangle(box, fill=colors[name])
            self.profile["regions"][name] = asdict(calibrate(self.frame, name, box, self.folder))
        # O teste começa fora de combate.
        draw.rectangle(boxes["combat"], fill="#101010")

    def tearDown(self):
        self.temp.cleanup()

    def read_color(self, color, now=0):
        ImageDraw.Draw(self.frame).rectangle(self.box, fill=color)
        return observe(self.frame, self.profile, self.folder, now)

    def test_red_still_allowed(self):
        o = self.read_color("#ff2020")
        self.assertEqual(o.target_reaction, "red")
        self.assertTrue(o.attackable)

    def test_yellow_allowed_with_old_red_calibration(self):
        o = self.read_color("#ffff00")
        self.assertEqual(o.target_reaction, "yellow")
        self.assertTrue(o.attackable)

    def test_gold_neutral_name_allowed(self):
        self.assertTrue(self.read_color("#ffd100").attackable)

    def test_yellow_can_be_disabled(self):
        self.profile["targeting"] = {"attack_neutral": False}
        o = self.read_color("#ffff00")
        self.assertEqual(o.target_reaction, "yellow")
        self.assertFalse(o.attackable)
        self.assertTrue(self.read_color("#ff2020").attackable)

    def test_green_ignored_even_with_neutrals_enabled(self):
        self.profile["targeting"] = {"attack_neutral": True}
        o = self.read_color("#00ff00")
        self.assertEqual(o.target_reaction, "green")
        self.assertFalse(o.attackable)

    def test_blue_and_grey_are_not_permitted(self):
        for color in ("#0033ff", "#999999", "#101010"):
            self.assertFalse(self.read_color(color).attackable)

    def test_dark_brown_background_is_not_yellow_name(self):
        self.assertFalse(self.read_color("#804b18").attackable)

    def test_yellow_calibration_accepts_red_later(self):
        self.read_color("#ffff00")
        self.profile["regions"]["hostile"] = asdict(calibrate(self.frame, "hostile", self.box, self.folder))
        self.assertTrue(self.read_color("#ff2020").attackable)

    def test_green_calibration_rejected(self):
        self.read_color("#00ff00")
        with self.assertRaises(ValueError):
            calibrate(self.frame, "hostile", self.box, self.folder)

    def test_mixed_green_yellow_ambiguous_and_blocked(self):
        self.read_color("#00ff00")
        ImageDraw.Draw(self.frame).rectangle([160, 30, 189, 40], fill="#ffff00")
        o = observe(self.frame, self.profile, self.folder, 0)
        self.assertEqual(o.target_reaction, "ambiguous")
        self.assertFalse(o.attackable)

    def test_policy_attacks_neutral_then_red_target(self):
        policy = WarlockPolicy()
        policy.reset(0)
        for i in range(5):
            now = i*.15
            decision = policy.step(self.read_color("#ffff00", now), now)
        self.assertEqual(decision.action, "attack")
        self.assertEqual(policy.step(self.read_color("#ff2020", 4), 4).action, "attack")

    def test_policy_ignores_neutral_when_disabled(self):
        self.profile["targeting"] = {"attack_neutral": False}
        policy = WarlockPolicy()
        policy.reset(0)
        for i in range(5):
            now = i*.15
            decision = policy.step(self.read_color("#ffff00", now), now)
        self.assertEqual(decision.state, "ALVO IGNORADO")
        self.assertIsNone(decision.action)


if __name__ == "__main__":
    unittest.main()
