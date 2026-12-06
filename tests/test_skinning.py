from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json
import logging
import queue
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from contextlib import nullcontext
from PIL import Image, ImageDraw
from prototype.core import Observation
from prototype.app import App
from prototype.skinning import (SkinningObservation, SkinningPolicy, read_markers,
                               validate_skinning, import_reference, is_glyph)
from prototype.windows import Windows


REFERENCE = Path(__file__).resolve().parents[1] / "reference"


def reference_frame(loot=False, skinnable=True, shift=(0, 0)):
    config = json.loads((REFERENCE / "reference.json").read_text())
    frame = Image.new("RGB", tuple(config["size"]), "#161616")
    for name, marker in config["markers"].items():
        if name == "loot_open" and not loot:
            continue
        if name == "skinnable" and not skinnable:
            continue
        with Image.open(REFERENCE / marker["template"]) as im:
            x, y = marker["box"][:2]
            if name == "skinnable":
                x, y = x+shift[0], y+shift[1]
            frame.paste(im.convert("RGB"), (x, y))
    return frame, config


class SkinningPolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = SkinningPolicy()
        self.policy.reset(0)
        self.base = SkinningObservation(0, True, True, (700, 350))

    def step(self, t, **changes):
        return self.policy.step(replace(self.base, timestamp=t, **changes), t)

    def ready(self):
        self.step(0)
        self.step(.15)
        return self.step(.30)

    def test_requires_stable_recognition(self):
        self.assertIsNone(self.step(0).action)
        self.assertIsNone(self.step(.15).action)
        self.assertEqual(self.step(.30).action, "right_click")

    def test_only_one_click(self):
        self.assertEqual(self.ready().action, "right_click")
        for t in (.5, 1, 3, 6):
            self.assertIsNone(self.step(t).action)
        self.assertTrue(self.step(8).stop)
        self.assertIsNone(self.step(9).action)

    def test_loot_window_blocks_even_with_green_tooltip(self):
        for t in (0, 1, 2, 3):
            d = self.step(t, loot_open=True)
            self.assertIsNone(d.action)
            self.assertEqual(d.state, "SKINNING · AGUARDAR SAQUE")

    def test_loot_window_after_click_stops_without_claiming_success(self):
        self.ready()
        d = self.step(1, loot_open=True)
        self.assertTrue(d.stop)
        self.assertEqual(d.state, "SKINNING · ITENS ABERTOS")
        self.assertNotIn("sucesso", d.reason)

    def test_missing_dead_never_clicks(self):
        for t in (0, 1, 2):
            self.assertIsNone(self.step(t, dead=False).action)

    def test_missing_skinnable_never_clicks(self):
        for t in (0, 1, 2):
            self.assertIsNone(self.step(t, skinnable=False).action)

    def test_cursor_move_resets_stability(self):
        self.step(0)
        self.step(.15)
        self.assertIsNone(self.step(.30, cursor=(730, 350)).action)
        self.assertIsNone(self.step(.45, cursor=(730, 350)).action)
        self.assertEqual(self.step(.60, cursor=(730, 350)).action, "right_click")

    def test_combat_blocks(self):
        self.assertTrue(self.step(0, combat=True).stop)

    def test_focus_and_geometry_block(self):
        self.assertTrue(self.step(0, focused=False).stop)
        self.policy.reset(0)
        self.assertTrue(self.step(0, geometry_ok=False).stop)

    def test_bad_health_blocks(self):
        for value in (None, .1, 1.5, float("nan")):
            self.policy.reset(0)
            self.assertTrue(self.step(0, health=value).stop)

    def test_stale_capture_blocks(self):
        self.assertTrue(self.policy.step(self.base, 2).stop)

    def test_detection_timeout(self):
        self.assertTrue(self.step(16, skinnable=False).stop)

    def test_result_requires_manual_check(self):
        self.ready()
        d = self.step(8, skinnable=False)
        self.assertTrue(d.stop)
        self.assertIn("confira", d.reason.lower())
        self.assertIn("não confirma", d.reason.lower())


class SkinningVisionTests(unittest.TestCase):
    def test_real_glyphs_from_user_capture(self):
        frame, config = reference_frame()
        flags, scores = read_markers(frame, config, REFERENCE)
        self.assertTrue(flags["dead"] and flags["skinnable"])
        self.assertFalse(flags["loot_open"])

    def test_itens_marker_from_second_capture(self):
        frame, config = reference_frame(loot=True)
        flags, scores = read_markers(frame, config, REFERENCE)
        self.assertTrue(flags["loot_open"])

    def test_variable_tooltip_width_and_position(self):
        frame, config = reference_frame(shift=(-90, -12))
        self.assertTrue(read_markers(frame, config, REFERENCE)[0]["skinnable"])

    def test_blank_frame_is_not_corpse(self):
        frame, config = reference_frame()
        blank = Image.new("RGB", frame.size, "#161616")
        self.assertFalse(any(read_markers(blank, config, REFERENCE)[0].values()))

    def test_solid_green_is_not_esfolavel(self):
        frame, config = reference_frame(skinnable=False)
        ImageDraw.Draw(frame).rectangle(config["markers"]["skinnable"]["box"], fill="#44bb33")
        self.assertFalse(read_markers(frame, config, REFERENCE)[0]["skinnable"])

    def test_import_geometry_mismatch(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ValueError):
                import_reference(REFERENCE, [0, 0, 800, 450], folder)

    def test_import_and_path_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            config = import_reference(REFERENCE, [0, 0, 1642, 773], folder)
            validate_skinning(config, [0, 0, 1642, 773], folder)
            config["markers"]["dead"]["template"] = "../outside.png"
            with self.assertRaises(ValueError):
                validate_skinning(config, [0, 0, 1642, 773], folder)


class SkinningInputTests(unittest.TestCase):
    def api(self):
        api = Windows.__new__(Windows)
        api.user = SimpleNamespace(GetAsyncKeyState=lambda key: 0)
        api.emergency = lambda: False
        api.focused = lambda hwnd: True
        api.cursor_position = lambda hwnd: (700, 350)
        api.mouse_held = False
        calls = []
        api._mouse_button = lambda up=False: calls.append(up)
        return api, calls

    def test_right_click_has_down_and_up(self):
        api, calls = self.api()
        api.right_click(123, (700, 350), threading.Event())
        self.assertEqual(calls, [False, True])
        self.assertFalse(api.mouse_held)

    def test_cursor_race_cancels_click(self):
        api, calls = self.api()
        with self.assertRaises(RuntimeError):
            api.right_click(123, (720, 350), threading.Event())
        self.assertEqual(calls, [])

    def test_focus_loss_cancels_click(self):
        api, calls = self.api()
        api.focused = lambda hwnd: False
        with self.assertRaises(RuntimeError):
            api.right_click(123, (700, 350), threading.Event())
        self.assertEqual(calls, [])

    def test_emergency_cancels_click(self):
        api, calls = self.api()
        api.emergency = lambda: True
        with self.assertRaises(RuntimeError):
            api.right_click(123, (700, 350), threading.Event())
        self.assertEqual(calls, [])

    def test_physical_mouse_button_held_cancels(self):
        api, calls = self.api()
        api.user.GetAsyncKeyState = lambda key: 0x8000 if key == 0x02 else 0
        with self.assertRaises(RuntimeError):
            api.right_click(123, (700, 350), threading.Event())
        self.assertEqual(calls, [])


class SkinningRunnerTests(unittest.TestCase):
    def test_skinning_reference_does_not_invalidate_combat_diagnostic(self):
        app = App.__new__(App)
        base = {"class": "warlock", "geometry": [0, 0, 1642, 773], "regions": {}, "keys": {"attack": "1"}}
        extended = dict(base, skinning={"size": [1642, 773], "markers": {}})
        self.assertEqual(app.combat_signature(base), app.combat_signature(extended))

    def run_session(self, live):
        frame, config = reference_frame()
        app = App.__new__(App)
        app.data = REFERENCE
        app.events = queue.Queue()
        app.log = logging.getLogger("test-skinning")
        class FiniteEvent(threading.Event):
            def __init__(self):
                super().__init__()
                self.ticks = 0
            def wait(self, timeout=None):
                self.ticks += 1
                if self.ticks >= 7:
                    self.set()
                return self.is_set()
        app.stop_event = FiniteEvent()
        calls = []
        geometry = [0, 0, 1642, 773]
        app.windows_api = SimpleNamespace(emergency=lambda: False, focused=lambda hwnd: True,
                                          cursor_position=lambda hwnd: (700, 350),
                                          capture=lambda hwnd, screen: (frame, geometry),
                                          geometry=lambda hwnd: geometry, release=lambda: None,
                                          right_click=lambda hwnd, point, stop: calls.append(point))
        profile = {"geometry": geometry, "skinning": config, "regions": {}}
        def observation(*args):
            return Observation(time.monotonic(), 1, 1, None, False, False, False)
        with patch.dict('sys.modules', {'mss': SimpleNamespace(mss=lambda: nullcontext())}):
            with patch('prototype.app.observe', side_effect=observation):
                app.run_skinning(123, profile, live)
        return calls, list(app.events.queue)

    def test_skin_diagnostic_never_clicks(self):
        calls, events = self.run_session(False)
        self.assertEqual(calls, [])
        self.assertTrue(any(e[0] == "skin_tick" and e[2].action for e in events))

    def test_skin_live_only_clicks_once(self):
        calls, events = self.run_session(True)
        self.assertEqual(calls, [(700, 350)])


if __name__ == "__main__":
    unittest.main()
