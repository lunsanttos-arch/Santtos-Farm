"""27/12: o gato ficou preso no muro indo ao vendedor: perto do ponto seguro o app ia em linha reta.
Agora as viagens sem caminho gravado seguem só pelos caminhos já gravados (rota + serviços)."""
import math, unittest
from prototype.navigation import Route, PathNetwork
from prototype.grind import GrindPolicy, GrindSettings
from prototype.survival import SurvivalSettings


def crosses_wall(points, start):
    """Muro em x=15, de y=-50 até y=25 (o caminho gravado contorna por cima, em y=30)."""
    pts = [start]+list(points)
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if (x1-15)*(x2-15) < 0:
            y = y1+(y2-y1)*(15-x1)/(x2-x1)
            if -50 <= y <= 25:
                return True
    return False


def walled_route():
    r = Route(name='muro', map_id=1, waypoints=[(-40.0+i*8, -40.0) for i in range(4)]+[(-16.0, -32.0), (-16.0, -20.0),
              (-24.0, -12.0), (-32.0, -12.0), (-40.0, -20.0), (-40.0, -32.0)], safe=(0.0, 0.0), loop=True)
    r.vendor_path = [(0.0, 10.0), (0.0, 20.0), (0.0, 30.0), (10.0, 30.0), (20.0, 30.0), (30.0, 30.0),
                     (30.0, 20.0), (30.0, 10.0)]
    r.vendor = (30.0, 2.0)
    return r


class KnownPathTests(unittest.TestCase):
    def test_plan_goes_around_the_wall_by_the_recorded_path(self):
        net = PathNetwork(walled_route())
        start = (28.0, 4.0)                        # ao lado do vendedor, 28 m do ponto seguro
        plan = net.plan(start, (0.0, 0.0))
        self.assertFalse(crosses_wall(plan, start), plan)
        self.assertIn((30.0, 30.0), plan)
        self.assertEqual(plan[-1], (0.0, 0.0))

    def test_policy_goes_to_vendor_by_the_path_even_near_the_safe_point(self):
        policy = GrindPolicy(walled_route(), GrindSettings(survival=SurvivalSettings(food_key='8')))
        policy.axis = 0
        here = (20.0, -2.0)                        # 20 m do ponto seguro, do lado do vendedor (atrás do muro)
        nav = type('Nav', (), {'x': here[0], 'y': here[1], 'facing': 0.0})()
        policy.point = lambda p: (float(p[0]), float(p[1]))
        policy.position = lambda n: (n.x, n.y)
        policy.to_vendor(0.0, nav, 'Bolsas cheias.', queue=['vendor'])
        self.assertFalse(crosses_wall(policy.trip, here), policy.trip)
        self.assertEqual(policy.trip[-1], (30.0, 2.0))

    def test_no_known_link_goes_straight(self):
        net = PathNetwork(Route(name='x', waypoints=[(0.0, 0.0), (8.0, 0.0)], safe=(0.0, 0.0)))
        self.assertEqual(net.plan((100.0, 100.0), (8.0, 0.0))[-1], (8.0, 0.0))


if __name__ == '__main__':
    unittest.main()
