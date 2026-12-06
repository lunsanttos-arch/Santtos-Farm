from dataclasses import asdict
import tempfile
from pathlib import Path
import unittest
from PIL import Image, ImageDraw
from prototype.vision import calibrate, bar_fraction, observe, validate_profile, save_profile
import json


class VisionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.directory = Path(self.temp.name)
        self.frame = Image.new("RGB", (300, 150), "#101010")
        self.boxes = {"health": [10, 10, 110, 20], "energy": [10, 30, 110, 40],
                      "target": [160, 10, 260, 20], "hostile": [160, 30, 190, 40],
                      "cat": [10, 80, 20, 90], "combat": [40, 80, 50, 90]}
        draw = ImageDraw.Draw(self.frame)
        colors = {"health": "#00cc40", "energy": "#e5cc00", "target": "#00cc40",
                  "hostile": "#ff2020", "cat": "#aa50e5", "combat": "#ffbb20"}
        self.profile = {"geometry": [0, 0, 300, 150], "regions": {}}
        for name, box in self.boxes.items():
            draw.rectangle(box, fill=colors[name])
            self.profile["regions"][name] = asdict(calibrate(self.frame, name, box, self.directory))

    def tearDown(self):
        self.temp.cleanup()

    def test_full_bars_and_indicators(self):
        o = observe(self.frame, self.profile, self.directory, 0)
        self.assertTrue(o.valid)
        self.assertEqual(o.health, 1)
        self.assertEqual(o.energy, 1)
        self.assertTrue(o.hostile and o.cat and o.combat)

    def test_half_health(self):
        draw = ImageDraw.Draw(self.frame)
        draw.rectangle([60, 10, 110, 20], fill="#101010")
        o = observe(self.frame, self.profile, self.directory, 0)
        self.assertAlmostEqual(o.health, .5, places=2)

    def test_empty_health_is_unknown_not_alive(self):
        ImageDraw.Draw(self.frame).rectangle(self.boxes["health"], fill="#101010")
        o = observe(self.frame, self.profile, self.directory, 0)
        self.assertFalse(o.valid)
        self.assertIsNone(o.health)

    def test_zero_energy_allowed(self):
        ImageDraw.Draw(self.frame).rectangle(self.boxes["energy"], fill="#101010")
        o = observe(self.frame, self.profile, self.directory, 0)
        self.assertTrue(o.valid)
        self.assertEqual(o.energy, 0)

    def test_scattered_color_rejected_as_health(self):
        draw = ImageDraw.Draw(self.frame)
        draw.rectangle(self.boxes["health"], fill="#101010")
        draw.rectangle([105, 10, 109, 19], fill="#00cc40")
        self.assertFalse(observe(self.frame, self.profile, self.directory, 0).valid)

    def test_nonhostile_name_ignored(self):
        ImageDraw.Draw(self.frame).rectangle(self.boxes["hostile"], fill="#00ff00")
        self.assertFalse(observe(self.frame, self.profile, self.directory, 0).hostile)

    def test_inactive_templates_false(self):
        draw = ImageDraw.Draw(self.frame)
        draw.rectangle(self.boxes["cat"], fill="#101010")
        draw.rectangle(self.boxes["combat"], fill="#101010")
        o = observe(self.frame, self.profile, self.directory, 0)
        self.assertFalse(o.cat or o.combat)

    def test_profile_requires_all_regions(self):
        del self.profile["regions"]["combat"]
        with self.assertRaises(ValueError):
            validate_profile(self.profile, self.directory)

    def test_template_path_traversal_rejected(self):
        self.profile["regions"]["cat"]["template"] = "../outside.png"
        with self.assertRaises(ValueError):
            validate_profile(self.profile, self.directory)

    def test_out_of_bounds_region_rejected(self):
        self.profile["regions"]["health"]["box"] = [-1, 10, 20, 20]
        with self.assertRaises(ValueError):
            validate_profile(self.profile, self.directory)

    def test_full_profile_valid_and_round_trip(self):
        validate_profile(self.profile, self.directory)
        path = self.directory / "profile.json"
        save_profile(path, self.profile)
        self.assertEqual(json.loads(path.read_text()), self.profile)
        self.assertFalse(path.with_suffix(".tmp").exists())

    def test_neutral_patch_not_calibratable_as_bar(self):
        frame = Image.new("RGB", (100, 20), "#222222")
        with self.assertRaises(ValueError):
            calibrate(frame, "health", [0, 0, 100, 20], self.directory)

    def test_hostile_must_be_red(self):
        with self.assertRaises(ValueError):
            calibrate(self.frame, "hostile", self.boxes["health"], self.directory)

    def test_warlock_profile_does_not_require_cat(self):
        self.profile["class"] = "warlock"
        del self.profile["regions"]["cat"]
        validate_profile(self.profile, self.directory)
        o = observe(self.frame, self.profile, self.directory, 0)
        self.assertFalse(o.cat)
        self.assertEqual(o.mana, 1)

    def test_warlock_reads_blue_mana_without_cat(self):
        self.profile["class"] = "warlock"
        del self.profile["regions"]["cat"]
        ImageDraw.Draw(self.frame).rectangle(self.boxes["energy"], fill="#0055ff")
        r = calibrate(self.frame, "energy", self.boxes["energy"], self.directory)
        self.profile["regions"]["energy"] = asdict(r)
        ImageDraw.Draw(self.frame).rectangle([60, 30, 110, 40], fill="#101010")
        o = observe(self.frame, self.profile, self.directory, 0)
        self.assertTrue(o.valid)
        self.assertAlmostEqual(o.mana, .5)


if __name__ == "__main__":
    unittest.main()
