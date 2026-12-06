from dataclasses import replace
import unittest
from prototype.core import Observation, FeralPolicy, PolicySettings
from prototype.windows import Windows, parse_key
import threading
from types import SimpleNamespace


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.policy = FeralPolicy()
        self.policy.reset(0)
        self.base = Observation(0, 1.0, 1.0, 1.0, True, True, True)

    def obs(self, t, **kwargs):
        return replace(self.base, timestamp=t, **kwargs)

    def ready(self, **kwargs):
        for i in range(5):
            t = i * 0.15
            result = self.policy.step(self.obs(t, **kwargs), t)
        return result

    def test_requires_five_frames(self):
        for i in range(4):
            d = self.policy.step(self.obs(i * 0.1), i * 0.1)
            self.assertIsNone(d.action)
            self.assertEqual(d.state, "VALIDANDO")
        self.assertEqual(self.policy.step(self.obs(.6), .6).action, "attack")

    def test_no_commands_after_focus_loss(self):
        self.ready()
        self.assertTrue(self.policy.step(self.obs(1, focused=False), 1).stop)
        self.assertIsNone(self.policy.step(self.obs(2), 2).action)

    def test_geometry_change_stops(self):
        self.assertTrue(self.policy.step(self.obs(0, geometry_ok=False), 0).stop)

    def test_stale_capture_stops(self):
        self.assertTrue(self.policy.step(self.obs(0), 2).stop)

    def test_future_capture_stops(self):
        self.assertTrue(self.policy.step(self.obs(5), 0).stop)

    def test_nan_health_stops(self):
        self.assertTrue(self.policy.step(self.obs(0, health=float("nan")), 0).stop)

    def test_invalid_energy_stops(self):
        self.assertTrue(self.policy.step(self.obs(0, energy=None), 0).stop)

    def test_critical_health_stops(self):
        self.assertTrue(self.policy.step(self.obs(0, health=.24), 0).stop)

    def test_low_health_combat_stops_without_healing(self):
        decision = self.ready(health=.6)
        self.assertTrue(decision.stop)
        self.assertIsNone(decision.action)

    def test_heal_outside_combat_and_wait(self):
        decision = self.ready(health=.6, combat=False)
        self.assertEqual(decision.action, "heal")
        self.assertIsNone(self.policy.step(self.obs(2, health=.65, combat=False), 2).action)
        self.assertEqual(self.policy.step(self.obs(11, health=.9, combat=False, cat=False), 11).action, "cat")

    def test_combat_during_recovery_stops(self):
        self.ready(health=.6, combat=False)
        self.assertTrue(self.policy.step(self.obs(2), 2).stop)

    def test_failed_heals_limited(self):
        self.ready(health=.6, combat=False)
        self.assertEqual(self.policy.step(self.obs(11, health=.6, combat=False), 11).action, "heal")
        self.assertTrue(self.policy.step(self.obs(22, health=.6, combat=False), 22).stop)

    def test_ignores_nonhostile_target(self):
        d = self.ready(combat=False, hostile=False)
        self.assertIsNone(d.action)
        self.assertFalse(d.stop)

    def test_combat_with_unknown_target_stops(self):
        self.assertTrue(self.ready(hostile=False).stop)

    def test_wait_for_energy(self):
        self.assertIsNone(self.ready(energy=.1).action)

    def test_attack_interval(self):
        self.assertEqual(self.ready().action, "attack")
        self.assertIsNone(self.policy.step(self.obs(.8), .8).action)
        self.assertEqual(self.policy.step(self.obs(1.8), 1.8).action, "attack")

    def test_no_damage_timeout(self):
        self.ready()
        self.assertTrue(self.policy.step(self.obs(16), 16).stop)

    def test_damage_resets_timeout(self):
        self.ready()
        self.policy.step(self.obs(14, target_health=.8), 14)
        self.assertFalse(self.policy.step(self.obs(20, target_health=.8), 20).stop)

    def test_target_disappears_ends_session(self):
        self.ready()
        self.assertTrue(self.policy.step(self.obs(2, target_health=None, combat=False), 2).stop)

    def test_no_target_does_not_acquire_or_attack(self):
        d = self.ready(target_health=None, combat=False, hostile=False)
        self.assertEqual(d.state, "SEM ALVO")
        self.assertIsNone(d.action)

    def test_form_switch_attempts_limited(self):
        self.assertEqual(self.ready(cat=False, combat=False).action, "cat")
        self.assertEqual(self.policy.step(self.obs(4, cat=False, combat=False), 4).action, "cat")
        self.assertTrue(self.policy.step(self.obs(8, cat=False, combat=False), 8).stop)

    def test_session_limit(self):
        self.assertTrue(self.policy.step(self.obs(120), 120).stop)

    def test_invalid_policy_rejected(self):
        for setting in (PolicySettings(maximum_session=900), PolicySettings(critical_health=.9), PolicySettings(heal_wait=-1)):
            with self.assertRaises(ValueError):
                FeralPolicy(setting)


class InputBoundaryTests(unittest.TestCase):
    def test_reserved_f8_rejected(self):
        with self.assertRaises(ValueError):
            parse_key("F8")

    def test_key_combination_rejected(self):
        with self.assertRaises(ValueError):
            parse_key("CTRL+1")

    def test_tap_refuses_unfocused_game(self):
        api = Windows.__new__(Windows)
        api.emergency = lambda: False
        api.focused = lambda hwnd: False
        api._key = lambda *args, **kwargs: self.fail("Não deve enviar nenhuma tecla.")
        with self.assertRaises(RuntimeError):
            api.tap("1", 123, threading.Event())

    def test_tap_refuses_emergency(self):
        api = Windows.__new__(Windows)
        api.emergency = lambda: True
        api.focused = lambda hwnd: True
        api._key = lambda *args, **kwargs: self.fail("Não deve enviar nenhuma tecla.")
        with self.assertRaises(RuntimeError):
            api.tap("1", 123, threading.Event())

    def test_key_up_after_stop_during_press(self):
        api = Windows.__new__(Windows)
        api.held = set()
        api.user = SimpleNamespace(GetAsyncKeyState=lambda key: 0)
        api.emergency = lambda: False
        api.focused = lambda hwnd: True
        calls = []
        api._key = lambda key, up=False: calls.append((key, up))
        event = threading.Event()
        class StopOnWait:
            def is_set(self): return False
            def wait(self, delay): event.set()
        api.tap("1", 123, StopOnWait())
        self.assertEqual(calls, [(0x31, False), (0x31, True)])
        self.assertEqual(api.held, set())

    def test_tap_refuses_pressed_modifier(self):
        api = Windows.__new__(Windows)
        api.user = SimpleNamespace(GetAsyncKeyState=lambda key: 0x8000 if key == 0x11 else 0)
        api.emergency = lambda: False
        api.focused = lambda hwnd: True
        api._key = lambda *args, **kwargs: self.fail("Não deve enviar nenhuma tecla.")
        with self.assertRaises(RuntimeError):
            api.tap("1", 123, threading.Event())


if __name__ == "__main__":
    unittest.main()
