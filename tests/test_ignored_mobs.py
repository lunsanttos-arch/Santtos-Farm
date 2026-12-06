"""0.7.7: teste do usuário em 20/11 à noite — passou por ~10 mobs sem atacar.

Causa no log: Greater Plainstrider (3244, neutro/amarelo) ignorado 30 vezes porque o
perfil tinha "Incluir alvos amarelos" desligado; o filtro visual bloqueava a rota.
Também: mobs 1–2 níveis acima do personagem eram sempre descartados.
"""
from dataclasses import replace
import logging, queue, tempfile, threading, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from prototype.simulator import World, Mob, SimConfig, run
from prototype.navigation import Route
from prototype.grind import GrindPolicy, GrindSettings
from prototype.survival import SurvivalSettings
from prototype.profiles import druid_bear
from prototype.routeui import run_grind, DEFAULT_ROUTE, settings_from
from tests.test_grind import route
from tests.test_route_end_to_end import FakeWindows


def play(mobs, **kw):
    w = World(mobs, SimConfig(tab_cone=1.2), target=0)
    policy = GrindPolicy(route(), GrindSettings(survival=SurvivalSettings(food_key='8'), **kw))
    return run(policy, w, limit=120), policy, w


class IgnoredMobTests(unittest.TestCase):
    def test_neutral_mob_is_farmed_by_default(self):
        r, policy, w = play([Mob(1, npc_id=3244, pos=(32, 6), reaction=4)])
        self.assertIn(1, r.skinned)

    def test_neutral_mob_skipped_only_when_option_off_and_reason_logged(self):
        r, policy, w = play([Mob(1, npc_id=3244, pos=(32, 6), reaction=4)], allow_neutral=False)
        self.assertNotIn(1, r.skinned)
        reasons = [t['motivo'] for t in r.transitions if t['motivo'].startswith('Ignorando NPC 3244')]
        self.assertEqual(len(reasons), 1, 'motivo registrado uma vez por mob')

    def test_mob_two_levels_above_is_attacked(self):
        r, policy, w = play([Mob(1, pos=(32, 6), level=7)])      # personagem nível 5 no simulador
        self.assertIn(1, r.skinned)

    def test_mob_too_high_is_ignored_with_level_reason(self):
        r, policy, w = play([Mob(1, pos=(32, 6), level=8)])
        self.assertNotIn(1, r.skinned)
        self.assertTrue(any('Nível 8 alto demais' in t['motivo'] for t in r.transitions))

    def test_settings_defaults_and_old_saved_config(self):
        old = {k: v for k, v in DEFAULT_ROUTE.items() if k not in ('attack_neutral', 'level_above')}
        s = settings_from({**DEFAULT_ROUTE, **old}, 1.0)
        self.assertTrue(s.allow_neutral)
        self.assertEqual(s.level_above, 2)
        s = settings_from({**DEFAULT_ROUTE, 'attack_neutral': False, 'level_above': '0'}, 1.0)
        self.assertFalse(s.allow_neutral)
        self.assertEqual(s.level_above, 0)

    def test_runner_ignores_profile_yellow_switch_and_uses_route_option(self):
        """Perfil com amarelos desligado (como no PC do usuário): a rota ainda farma o neutro."""
        world = World([Mob(1, npc_id=3244, pos=(32, 6), reaction=4)], SimConfig(tab_cone=1.2), target=0)
        api = FakeWindows(world)

        class FiniteEvent(threading.Event):
            def wait(self, timeout=None):
                world.tick(.15)
                if world.now > 80:
                    self.set()
                return self.is_set()

        def observe(frame, profile, data, t, *a):
            o = world.observation()
            t_mob = world.mob(world.target)
            yellow = t_mob is not None and t_mob.reaction == 4
            allowed = o.hostile and (not yellow or profile['targeting']['attack_neutral'])
            return replace(o, timestamp=t, hostile=allowed)

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            path = Route(name='t', map_id=1411, waypoints=[(0, 0), (30, 0), (60, 0), (60, 30), (30, 30), (0, 30)],
                         safe=(-10, 0), axis=0).save(data)
            log = logging.getLogger('ignored-e2e'); log.disabled = True
            app = SimpleNamespace(data=data, events=queue.Queue(), stop_event=FiniteEvent(), log=log, windows_api=api)
            profile = druid_bear()
            profile.update(geometry=[0, 0, 216, 24], telemetry_box=[0, 0, 216, 18],
                           route={**{k: v for k, v in DEFAULT_ROUTE.items() if k != 'attack_neutral'}, 'food_key': '8'})
            profile['targeting'] = {'attack_neutral': False}
            profile['keys']['attack'] = '5'
            profile['automatic'] = {'cast_interval': 1.0}

            class Screen:
                def __enter__(self): return self
                def __exit__(self, *a): pass
            with patch.dict('sys.modules', {'mss': SimpleNamespace(mss=Screen)}), \
                    patch('prototype.routeui.time.monotonic', side_effect=lambda: world.now), \
                    patch('prototype.routeui.observe', side_effect=observe):
                run_grind(app, 1, profile, path)
        self.assertTrue(world.mobs[1].skinned)


if __name__ == '__main__':
    unittest.main()


class TappedMobTests(unittest.TestCase):
    """Log das 21:58: Savannah Huntress (hostil, nível 12) bloqueada pela cor da tela."""

    def run_world(self, mobs, tap_api):
        w = World(mobs, SimConfig(tab_cone=1.2, tap_api=tap_api), target=0)
        policy = GrindPolicy(route(), GrindSettings(survival=SurvivalSettings(food_key='8')))
        return run(policy, w, limit=120), w

    def test_new_addon_trusts_game_reaction_when_screen_color_fails(self):
        r, w = self.run_world([Mob(1, npc_id=3415, pos=(32, 6), visual_blocked=True)], tap_api=True)
        self.assertIn(1, r.skinned)

    def test_old_addon_keeps_screen_filter(self):
        r, w = self.run_world([Mob(1, npc_id=3415, pos=(32, 6), visual_blocked=True)], tap_api=False)
        self.assertNotIn(1, r.skinned)

    def test_mob_tagged_by_another_player_is_left_alone_with_clear_reason(self):
        mobs = [Mob(1, npc_id=3415, pos=(32, 6), tapped=True), Mob(2, npc_id=3415, pos=(62, 22))]
        r, w = self.run_world(mobs, tap_api=True)
        self.assertNotIn(1, [t for _, a, t in r.actions if a in ('attack', 'interact')])
        self.assertIn(2, r.skinned)
        self.assertTrue(any('marcado por outro jogador' in t['motivo'] for t in r.transitions))
