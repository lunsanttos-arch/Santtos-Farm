"""27/12: "coloque a poção de mana também"."""
import unittest
from prototype.survival import SurvivalSettings, PotionTimer
from prototype.simulator import World, Mob, SimConfig, run
from prototype.grind import GrindPolicy, GrindSettings
from tests.test_grind import route


class ManaPotionTests(unittest.TestCase):
    def test_timer_uses_mana_potion_and_shares_the_wait_with_the_health_potion(self):
        s = SurvivalSettings(potion_key='7', mana_potion_key='6', mana_potion_below=.3)
        t = PotionTimer()
        self.assertFalse(t.want_mana(s, 0, None, True), 'mana desconhecida')
        self.assertFalse(t.want_mana(s, 0, .5, True))
        self.assertFalse(t.want_mana(s, 0, .2, False), 'fora de combate')
        self.assertTrue(t.want_mana(s, 0, .2, True))
        self.assertFalse(t.want(s, 10, .1, True), 'mesma espera de 2 min')
        self.assertTrue(t.want(s, 121, .1, True))

    def test_same_key_twice_is_refused(self):
        with self.assertRaises(ValueError):
            SurvivalSettings(potion_key='7', mana_potion_key='7').validate()

    def test_policy_presses_mana_potion_in_combat(self):
        policy = GrindPolicy(route(), GrindSettings(survival=SurvivalSettings(food_key='8', mana_potion_key='6')))
        w = World([Mob(1, pos=(10, 0))], SimConfig(tab_cone=1.2, mana=.2))
        r = run(policy, w, limit=300)
        acts = [a for _, a, _ in r.actions]
        self.assertEqual(acts.count('mana_potion'), 1, 'uma vez (espera de 2 min)')
        self.assertTrue(any('poção de mana' in t['motivo'] for t in r.transitions))


if __name__ == '__main__':
    unittest.main()
