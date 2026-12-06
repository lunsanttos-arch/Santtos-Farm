"""0.6.10: o 2º mob nunca faz o app parar em combate (teste do usuário em 18/11)."""
import unittest
from prototype.simulator import World, Mob, SimConfig, run
from prototype.sim_scenarios import policy


def play(mode, cfg, patch=None):
    w = World([Mob(1, pos=(10, 0)), Mob(2, pos=(30, 0), aggro_at=3.0)], cfg)
    if patch:
        patch(w)
    return run(policy(mode), w, stop_on_next_after=0)


def no_focus_confirmation(w):
    original = w.apply
    w.apply = lambda action: None if action == 'set_focus' else original(action)


def game_switches_target(w):
    original = w.damage
    def damage(m, amount):
        original(m, amount)
        if not m.alive and m.token == 1 and w.mobs[2].alive:
            w.set_target(2)
    w.damage = damage


class SecondMobTests(unittest.TestCase):
    def test_without_last_target_and_focus_keys_still_kills_and_collects_second(self):
        for mode in ('cycle', 'farm'):
            r = play(mode, SimConfig(focus_keys=False, last_key=False))
            self.assertFalse(r.world.combat)
            self.assertIn(2, r.skinned)

    def test_focus_not_confirmed_falls_back_to_last_target(self):
        for mode in ('cycle', 'farm'):
            r = play(mode, SimConfig(), no_focus_confirmation)
            self.assertEqual(r.skinned, {1, 2})

    def test_game_selecting_the_attacker_continues_the_fight(self):
        for mode in ('cycle', 'farm'):
            r = play(mode, SimConfig(), game_switches_target)
            self.assertEqual(r.skinned, {1, 2})
            self.assertFalse(r.world.combat)


if __name__ == '__main__':
    unittest.main()


def macro_retargets_with_gap(w):
    """Macro com /targetenemy: o alvo some um quadro e a macro pega o agressor seguinte."""
    original_damage, original_tick = w.damage, w.tick
    state = {'pending': 0}
    def damage(m, amount):
        original_damage(m, amount)
        if not m.alive and m.token == 1 and w.mobs[2].alive:
            w.target = 0
            state['pending'] = 2          # um quadro inteiro sem alvo, depois o agressor
    def tick(dt):
        original_tick(dt)
        if state['pending']:
            state['pending'] -= 1
            if not state['pending']:
                w.last_target = 1
                w.target = 2
    w.damage, w.tick = damage, tick


class MacroRetargetTests(unittest.TestCase):
    def test_macro_retarget_after_empty_frame_keeps_fighting_and_collects_both(self):
        for mode in ('cycle', 'farm'):
            with self.subTest(mode=mode):
                r = play(mode, SimConfig(), macro_retargets_with_gap)
                self.assertFalse(r.world.combat, r.final.reason)
                self.assertEqual(r.skinned, {1, 2}, r.final.reason)


def soft_interact_grabs_corpse(w):
    """01/12: com a Tecla de interação ligada, o F pegava o cadáver ao lado em vez do agressor."""
    original = w.apply
    def apply(action):
        corpse = w.mobs[1]
        if (action == 'interact' and w.target == 2 and w.mobs[2].alive and not corpse.alive
                and not corpse.skinned and w.dist(w.pos, corpse.pos) <= 6):
            w.set_target(1)
            w.drifts = getattr(w, 'drifts', 0)+1
            return None
        return original(action)
    w.apply = apply


class SoftInteractDriftTests(unittest.TestCase):
    def test_selection_jumping_to_corpse_returns_to_aggressor_and_finishes(self):
        for mode in ('cycle', 'farm'):
            r = play(mode, SimConfig(), soft_interact_grabs_corpse)
            self.assertEqual(r.skinned, {1, 2}, mode)
            self.assertFalse(r.world.combat)
            self.assertLessEqual(getattr(r.world, 'drifts', 0), 2, 'não fica preso no vai-e-volta')
            self.assertTrue(any('pulou para um cadáver' in t['motivo'] for t in r.transitions), mode)
