"""27/12: barra de vida ilegível na tela no meio da luta; a vida que o addon informa segura a rota."""
import unittest
from prototype.simulator import World, Mob, SimConfig, run
from prototype.telemetry import _make_packet, FIELDS
from tests.test_found_corpses import policy


class AddonHealthTests(unittest.TestCase):
    def test_unreadable_bar_stops_without_addon_health(self):
        w = World([Mob(1, pos=(12.0, 4.0))], SimConfig(tab_cone=1.2, hide_health=True))
        r = run(policy(skin_found=False), w, limit=120)
        self.assertTrue(any('ilegível há mais' in t['motivo'] for t in r.transitions))

    def test_addon_health_keeps_the_route_going(self):
        w = World([Mob(1, pos=(12.0, 4.0))], SimConfig(tab_cone=1.2, hide_health=True, addon_health=True))
        r = run(policy(skin_found=False), w, limit=200)
        self.assertFalse(any('ilegível' in t['motivo'] for t in r.transitions))
        self.assertFalse(w.mobs[1].alive)

    def test_health_is_decoded_from_the_click_to_move_field(self):
        values = [0]*len(FIELDS)
        values[FIELDS.index('click_to_move')] = 1+256*58
        p = _make_packet(values, (0, 0, 216, 18))
        self.assertEqual(p.click_to_move, 1)
        self.assertAlmostEqual(p.health_pct, .57)
        values[FIELDS.index('click_to_move')] = 1
        self.assertIsNone(_make_packet(values, (0, 0, 216, 18)).health_pct)


if __name__ == '__main__':
    unittest.main()
