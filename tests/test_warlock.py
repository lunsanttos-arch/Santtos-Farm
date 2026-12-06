from dataclasses import replace
import unittest
from prototype.core import Observation, WarlockPolicy, WarlockSettings


class WarlockTests(unittest.TestCase):
    def setUp(self):
        self.policy = WarlockPolicy()
        self.policy.reset(0)
        self.base = Observation(0, 1.0, 1.0, 1.0, True, False, False)

    def obs(self, t, **kwargs):
        return replace(self.base, timestamp=t, **kwargs)

    def ready(self, **kwargs):
        for i in range(5):
            t = i * .15
            d = self.policy.step(self.obs(t, **kwargs), t)
        return d

    def test_casts_without_cat_or_pet(self):
        self.assertEqual(self.ready().action, "attack")

    def test_mana_alias(self):
        self.assertEqual(self.base.mana, 1)

    def test_waits_for_mana_outside_combat(self):
        d = self.ready(energy=.1)
        self.assertEqual(d.state, "RECUPERANDO")
        self.assertIsNone(d.action)

    def test_recovery_hysteresis(self):
        self.ready(energy=.1)
        self.assertIsNone(self.policy.step(self.obs(2, energy=.4), 2).action)
        self.assertEqual(self.policy.step(self.obs(5, energy=.8), 5).action, "attack")

    def test_waits_for_health_outside_combat(self):
        self.assertEqual(self.ready(health=.7).state, "RECUPERANDO")

    def test_recovery_does_not_repeat_forever(self):
        self.ready(energy=.1)
        self.assertTrue(self.policy.step(self.obs(62, energy=.1), 62).stop)

    def test_low_mana_in_combat_stops(self):
        self.assertTrue(self.ready(energy=.1, combat=True).stop)

    def test_low_health_in_combat_stops(self):
        self.assertTrue(self.ready(health=.4, combat=True).stop)

    def test_combat_during_recovery_stops(self):
        self.ready(health=.7)
        self.assertTrue(self.policy.step(self.obs(2, combat=True), 2).stop)

    def test_cast_interval_respected(self):
        self.assertEqual(self.ready().action, "attack")
        self.assertIsNone(self.policy.step(self.obs(2, combat=True, target_health=.9), 2).action)
        self.assertEqual(self.policy.step(self.obs(4, combat=True, target_health=.8), 4).action, "attack")

    def test_loss_of_target_requires_manual_skinning_check(self):
        self.ready()
        d = self.policy.step(self.obs(2, target_health=None, hostile=False), 2)
        self.assertTrue(d.stop)
        self.assertEqual(d.state, "SAQUE / SKINNING")
        self.assertIsNone(d.action)
        self.assertIn("manual", d.reason)

    def test_no_skinning_action_when_still_in_combat(self):
        self.ready()
        d = self.policy.step(self.obs(2, target_health=None, combat=True), 2)
        self.assertTrue(d.stop)
        self.assertEqual(d.state, "PARADO")
        self.assertIsNone(d.action)

    def test_hostile_only(self):
        self.assertIsNone(self.ready(hostile=False).action)

    def test_no_damage_timeout(self):
        self.ready()
        self.assertTrue(self.policy.step(self.obs(16), 16).stop)

    def test_critical_health(self):
        self.assertTrue(self.ready(health=.1).stop)

    def test_fails_closed_on_bad_observation(self):
        for overrides in ({"focused": False}, {"geometry_ok": False}, {"health": None}, {"energy": None}, {"energy": float("nan")}):
            self.policy.reset(0)
            self.assertTrue(self.ready(**overrides).stop)

    def test_cannot_cast_after_halt(self):
        self.ready(focused=False)
        self.assertIsNone(self.policy.step(self.obs(2), 2).action)

    def test_session_limit(self):
        self.assertTrue(self.policy.step(self.obs(120), 120).stop)

    def test_invalid_cast_settings(self):
        for setting in (WarlockSettings(cast_interval=.1), WarlockSettings(minimum_mana=.9), WarlockSettings(maximum_session=900)):
            with self.assertRaises(ValueError):
                setting.validate()
