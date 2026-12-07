"""0.7.0: rota completa no simulador (patrulha, luta, coleta, fuga, descanso)."""
import unittest
from prototype.simulator import World, Mob, SimConfig, run
from prototype.navigation import Route, TRANSFORMS, AxisCalibration, Navigator, RouteRecorder
from prototype.grind import GrindPolicy, GrindSettings
from prototype.survival import SurvivalSettings

POINTS = [(0, 0), (30, 0), (60, 0), (60, 30), (30, 30), (0, 30)]


def route(axis=0, mode=None):
    def raw(p):
        if mode is None:
            return p
        swap, sx, sy = TRANSFORMS[mode]
        x, y = p[0]*sx, p[1]*sy
        return (y, x) if swap else (x, y)
    return Route(name='t', map_id=1411, waypoints=[raw(p) for p in POINTS], safe=raw((-10, 0)), axis=axis)


def play(mobs, cfg=None, r=None, hp=1.0, limit=150, survival=None):
    w = World(mobs, cfg or SimConfig(tab_cone=1.2), target=0)
    w.hp = hp
    policy = GrindPolicy(r or route(), GrindSettings(survival=survival or SurvivalSettings(potion_key='7', food_key='8')))
    return run(policy, w, limit=limit), policy, w


def four():
    return [Mob(1, pos=(32, 6)), Mob(2, pos=(62, 22)), Mob(3, pos=(25, 35)), Mob(4, pos=(5, 27))]


class GrindTests(unittest.TestCase):
    def test_patrol_kills_loots_skins_and_moves_on(self):
        r, policy, w = play(four())
        self.assertEqual(r.skinned, {1, 2, 3, 4})
        self.assertEqual(policy.kills, 4)
        self.assertFalse(w.dead)
        self.assertFalse(r.final.stop)

    def test_axis_calibration_finds_every_client_convention(self):
        for mode in range(8):
            w = World([], SimConfig(raw_axis_mode=mode), target=0)
            policy = GrindPolicy(route(axis=None, mode=mode))
            run(policy, w, limit=7)
            self.assertEqual(policy.axis, mode)

    def test_route_recorded_in_another_convention_still_collects(self):
        r, policy, w = play(four(), SimConfig(tab_cone=1.2, raw_axis_mode=5), r=route(axis=None, mode=5))
        self.assertEqual(r.skinned, {1, 2, 3, 4})

    def test_flees_from_strong_mob_rests_and_survives(self):
        strong = [Mob(1, pos=(32, 6), hp=40, max_hp=40, damage_per_s=0.06)]
        r, policy, w = play(strong)
        self.assertFalse(w.dead)
        self.assertGreaterEqual(policy.flees, 1)
        self.assertGreaterEqual(w.potions, 1)
        self.assertIn('DESCANSAR', [t['para'] for t in r.transitions])

    def test_wounded_start_eats_before_patrolling(self):
        r, policy, w = play(four(), hp=.4)
        first = [a for _, a, _ in r.actions if a in ('food', 'next')][0]
        self.assertEqual(first, 'food')
        self.assertEqual(r.skinned, {1, 2, 3, 4})

    def test_attacked_by_unknown_mob_during_patrol_defends(self):
        r, policy, w = play([Mob(7, npc_id=999, pos=(-20, 0), aggro_at=4.0), Mob(1, pos=(62, 22))])
        self.assertIn(7, r.looted)
        self.assertIn('DEFENDER', [t['para'] for t in r.transitions])

    def test_elite_is_never_attacked(self):
        r, policy, w = play([Mob(1, pos=(32, 6), classification=1), Mob(2, pos=(62, 22))])
        self.assertNotIn(1, [t for _, a, t in r.actions if a in ('attack', 'interact')])
        self.assertEqual(r.skinned, {2})

    def test_full_bags_return_to_safe_point_and_stop(self):
        r, policy, w = play(four(), SimConfig(tab_cone=1.2, free_bags=0))
        self.assertTrue(r.final.stop)
        self.assertEqual(r.final.state, 'PONTO SEGURO')
        self.assertLess(w.dist(w.pos, (-10, 0)), 4)

    def test_death_stops_the_route(self):
        deadly = [Mob(1, pos=(32, 6), hp=99, max_hp=99, damage_per_s=0.5, chase_speed=9)]
        r, policy, w = play(deadly, survival=SurvivalSettings(flee_enabled=False))
        self.assertTrue(r.final.stop)
        self.assertEqual(r.final.state, 'MORTO')

    def test_requires_navigation_row(self):
        from prototype.core import Observation
        from tests.test_automatic import packet
        policy = GrindPolicy(route())
        d = policy.step(Observation(0, 1, 0, None, False, False, False), packet(), None)
        self.assertTrue(d.stop)
        self.assertIn('0.7.0', d.reason)


class NavigationUnitTests(unittest.TestCase):
    def test_recorder_spacing_and_safe_point(self):
        rec = RouteRecorder('x')
        for i in range(30):
            rec.add((i, 0), 1411)
        rec.mark_safe((5, 5))
        self.assertEqual(len(rec.route.waypoints), 4)
        rec.route.validate()

    def test_recorder_rejects_map_change(self):
        rec = RouteRecorder('x')
        rec.add((0, 0), 1411)
        with self.assertRaises(ValueError):
            rec.add((20, 0), 1412)

    def test_route_roundtrip(self):
        import tempfile
        r = route()
        with tempfile.TemporaryDirectory() as tmp:
            loaded = Route.load(r.save(tmp))
        self.assertEqual(loaded.waypoints, r.waypoints)
        self.assertEqual(loaded.safe, r.safe)

    def test_navigator_turns_toward_goal_then_walks(self):
        nav = Navigator()
        nav.set_goal((0, 10), 0)
        first = nav.step(0, (0, 0), 0.0)
        self.assertTrue(first.action.startswith('turn_left:'))
        second = nav.step(1, (0, 0), 1.5708)
        self.assertEqual(second.action, 'fwd_down')


if __name__ == '__main__':
    unittest.main()


class FieldFeedbackTests(unittest.TestCase):
    """Teste do usuário em 20/11: Raptor ignorado e vai-e-volta com bolsa cheia."""

    def test_full_bags_under_attack_fights_then_goes_to_safe_point(self):
        far = Route(name='t', map_id=1411, waypoints=POINTS, safe=(-80, 0), axis=0)
        w = World([Mob(7, npc_id=999, pos=(-40, 8), aggro_at=3.0)], SimConfig(tab_cone=1.2, free_bags=0), target=0)
        policy = GrindPolicy(far, GrindSettings(survival=SurvivalSettings(food_key='8')))
        r = run(policy, w, limit=120)
        self.assertFalse(w.mobs[7].alive, 'o agressor precisa morrer')
        self.assertFalse(w.dead)
        self.assertEqual(r.final.state, 'PONTO SEGURO')
        flips = sum(1 for t in r.transitions if t['de'] == 'VOLTAR AO PONTO SEGURO' and t['para'] == 'DEFENDER')
        self.assertLessEqual(flips, 2)

    def test_known_skin_only_still_tries_unknown_beasts_but_not_humanoids(self):
        mobs = [Mob(1, npc_id=4000, pos=(32, 6), creature=1), Mob(2, npc_id=5000, pos=(62, 22), creature=2)]
        w = World(mobs, SimConfig(tab_cone=1.2, known_npcs=()), target=0)
        settings = GrindSettings(require_known_skin=True, survival=SurvivalSettings(food_key='8'))
        policy = GrindPolicy(route(), settings)
        r = run(policy, w, limit=120)
        self.assertIn(1, r.skinned)                      # fera nova: testada e esfolada
        self.assertNotIn(2, [t for _, a, t in r.actions if a in ('attack', 'interact')])
        self.assertIn(4000, w.known)                     # aprendeu o tipo


class FlickeringBar(World):
    """A barra de vida some da leitura em certos momentos (brilho, texto por cima)."""
    def __init__(self, *a, blank=(), **k):
        super().__init__(*a, **k)
        self.blank = blank

    def observation(self):
        from dataclasses import replace
        v = super().observation()
        if any(start <= self.now < end for start, end in self.blank):
            return replace(v, health=None, valid=False,
                           errors=('Vida não reconhecida; personagem morto, barra ausente ou calibração incompatível.',))
        return v


class UnreadableBarTests(unittest.TestCase):
    """06/12: o farm parava sozinho quando a barra de vida falhava por um único quadro."""
    def play(self, blank):
        w = FlickeringBar(four(), SimConfig(tab_cone=1.2), target=0, blank=blank)
        policy = GrindPolicy(route(), GrindSettings(survival=SurvivalSettings(potion_key='7', food_key='8')))
        return run(policy, w, limit=150), policy

    def test_short_glitches_do_not_stop_the_route(self):
        r, policy = self.play([(5.0, 5.2), (12.0, 13.5), (30.0, 30.4), (45.0, 47.0)])
        self.assertFalse(r.final.stop, r.final.reason)
        self.assertEqual(r.skinned, {1, 2, 3, 4})

    def test_bar_gone_for_good_still_stops_with_a_clear_reason(self):
        r, policy = self.play([(8.0, 999.0)])
        self.assertTrue(r.final.stop)
        self.assertIn('Barra de vida ilegível', r.final.reason)
        self.assertLess(r.elapsed, 8.0+6.0)
