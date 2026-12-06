"""Integração do loop: eventos de tela/teclado substituídos por adaptadores falsos."""
from dataclasses import replace
import logging
import queue
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from PIL import Image
from prototype.app import App
from prototype.core import Observation


class RunnerTests(unittest.TestCase):
    def run_session(self, live, warlock=False):
        app = App.__new__(App)
        app.demo = True
        app.snapshot = Image.new("RGB", (10, 10))
        app.data = "."
        app.events = queue.Queue()
        app.log = logging.getLogger("test")
        calls = []
        class FiniteEvent(threading.Event):
            def __init__(self):
                super().__init__()
                self.ticks = 0
            def wait(self, timeout=None):
                self.ticks += 1
                if self.ticks >= 6:
                    self.set()
                return self.is_set()
        app.stop_event = FiniteEvent()
        app.windows_api = SimpleNamespace(emergency=lambda: False,
                                          geometry=lambda hwnd: [0, 0, 10, 10],
                                          tap=lambda key, hwnd, stop: calls.append(key),
                                          release=lambda: None)
        profile = {"geometry": [0, 0, 10, 10], "keys": {"attack": "1", "cat": "3", "heal": "4"}}
        if warlock:
            profile.update({"class": "warlock", "profession": "Skinning"})
        def observation(*args):
            return Observation(time.monotonic(), 1, 1, 1, True, True, True)
        with patch("prototype.app.observe", side_effect=observation):
            app.run(1, profile, live)
        return app, calls

    def test_diagnostic_never_reaches_keyboard(self):
        app, calls = self.run_session(False)
        self.assertEqual(calls, [])
        self.assertTrue(app.stop_event.is_set())
        ticks = list(app.events.queue)
        self.assertTrue(any(t[0] == "tick" and t[2].action == "attack" for t in ticks))

    def test_live_passes_only_configured_key_to_adapter(self):
        app, calls = self.run_session(True)
        self.assertEqual(calls, ["1"])
        self.assertTrue(app.stop_event.is_set())

    def test_warlock_diagnostic_no_keyboard(self):
        app, calls = self.run_session(False, warlock=True)
        self.assertEqual(calls, [])

    def test_warlock_live_uses_attack_only(self):
        app, calls = self.run_session(True, warlock=True)
        self.assertEqual(calls, ["1"])


if __name__ == "__main__":
    unittest.main()
