"""31/12: "Ele ficou um tempo gigante parado em uma parede tentando ir ao vendedor". O mapa de caminhos
ligava a rota ao caminho do vendedor onde os dois passam perto, mas com parede no meio."""
import unittest
from prototype.simulator import World, Mob, SimConfig, run
from prototype.navigation import Route, PathNetwork
from prototype.grind import GrindPolicy, GrindSettings
from prototype.survival import SurvivalSettings
from prototype.transitions import TransitionRecorder

WALL = ((4.0, 2.5), (56.0, 2.5))
VENDOR = (10.0, 6.0)


def wall_route():
    # Rota em y=0; o caminho gravado do vendedor volta por y=6, do outro lado de um muro em y=2,5.
    r = Route(name='muro', map_id=1411, waypoints=[(float(x), 0.0) for x in range(10, 61, 5)],
              safe=(60.0, 0.0), loop=False)
    r.vendor_path = [(60.0, 6.0)]+[(float(x), 6.0) for x in range(55, 14, -5)]
    r.vendor = VENDOR
    r.validate()
    return r


class WallTripTests(unittest.TestCase):
    def test_reroutes_around_the_wall_instead_of_staying_stuck(self):
        w = World([Mob(900, npc_id=3934, pos=(10.0, 7.5), friendly=True, level=30, reaction=5)],
                  SimConfig(tab_cone=1.2, vendor_api=True, free_bags=1, junk_per_loot=1, walls=(WALL,)), target=0)
        w.pos = (10.0, 0.0)
        policy = GrindPolicy(wall_route(), GrindSettings(survival=SurvivalSettings(food_key='8'), sell_below=1))
        r = run(policy, w, limit=400, recorder=TransitionRecorder(keep=5000))
        reasons = [t['motivo'] for t in r.transitions]
        self.assertTrue(any('outro caminho gravado' in m for m in reasons))
        arrived = next(t['t'] for t in r.transitions if 'Ao lado do vendedor' in t['motivo'])
        self.assertLess(arrived, 60, 'chega ao vendedor em menos de 1 minuto')
        self.assertEqual(w.sales, 1)

    def test_blocked_link_is_avoided_and_guess_is_undone_when_no_other_way(self):
        r = Route(name='t', map_id=1, waypoints=[(0.0, 0.0), (10.0, 0.0)], safe=(10.0, 0.0), loop=False)
        r.vendor_path = [(10.0, 5.0)]
        r.vendor = (0.0, 5.0)
        net = PathNetwork(r)
        self.assertNotIn((10.0, 5.0), net.plan((0.0, 0.0), (0.0, 5.0)))      # atalho direto (0,0)-(0,5)
        self.assertTrue(net.block((0.0, 0.0), (0.0, 5.0)))
        path = net.plan((0.0, 0.0), (0.0, 5.0), from_node=net.node_at((0.0, 0.0)))
        self.assertEqual(path[-1], (0.0, 5.0))
        self.assertIn((10.0, 5.0), path)                                          # volta pelo caminho gravado
        self.assertFalse(net.block((0.0, 0.0), (0.0, 5.0)), 'já bloqueado')


if __name__ == '__main__':
    unittest.main()
