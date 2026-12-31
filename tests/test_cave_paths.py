"""31/12: "Ele se perde na caverna e fica preso na parede". O ponto da rota mais perto em linha reta
ficava do outro lado da parede; depois da calibração ou de uma luta ele ia reto até lá."""
import unittest
from prototype.simulator import World, Mob, SimConfig, run
from prototype.navigation import Route
from prototype.grind import GrindPolicy, GrindSettings
from prototype.survival import SurvivalSettings

WALL = ((10.0, -10.0), (10.0, 34.0))


def cave():
    # Caverna em U: braço esquerdo (x=0) com poucos pontos, braço direito (x=20) com muitos, parede no meio.
    points = [(0.0, 0.0), (0.0, 40.0), (10.0, 42.0)]+[(20.0, 40.0-5*i) for i in range(9)]
    return Route(name='caverna', map_id=1411, waypoints=points, safe=(0.0, -5.0), loop=False)


def play(mobs, limit=160):
    world = World(mobs, SimConfig(tab_cone=1.2, walls=(WALL,)), target=0)
    policy = GrindPolicy(cave(), GrindSettings(survival=SurvivalSettings(food_key='8')))
    return world, run(policy, world, limit=limit)


class CaveTests(unittest.TestCase):
    def test_after_calibration_goes_back_the_same_way_not_through_the_wall(self):
        world, r = play([])
        self.assertEqual(getattr(world, 'wall_hits', 0), 0)
        self.assertTrue(any('Voltando pelo mesmo caminho' in t['motivo'] for t in r.transitions))

    def test_after_a_fight_near_the_wall_returns_by_the_trail(self):
        for spot in ((8.0, 20.0), (9.0, 25.0), (7.0, 15.0)):
            world, r = play([Mob(1, pos=spot, speed=0.0)])
            self.assertFalse(world.mobs[1].alive, spot)
            self.assertEqual(getattr(world, 'wall_hits', 0), 0, spot)
            self.assertFalse(any('Preso' in t['motivo'] for t in r.transitions), spot)


if __name__ == '__main__':
    unittest.main()
