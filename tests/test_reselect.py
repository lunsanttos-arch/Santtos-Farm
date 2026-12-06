"""0.7.2: a seleção sai do corpo sozinha (macro /targetenemy ou /cleartarget) — log do usuário em 20/11."""
import unittest
from prototype.simulator import World, Mob, SimConfig, run
from prototype.sim_scenarios import policy
from tests.test_grind import play as play_route


def clears_target_after_loot(w):
    """Rota 1: logo depois do saque a seleção some."""
    original = w.tick
    def tick(dt):
        before = {t for t, m in w.mobs.items() if m.looted}
        original(dt)
        if any(m.looted and t not in before for t, m in w.mobs.items()):
            w.set_target(0)
    w.tick = tick


def macro_targets_bystander_on_death(w):
    """Rota 2: quando o mob morre, a macro seleciona outro mob que não está atacando."""
    original = w.damage
    def damage(m, amount):
        original(m, amount)
        if not m.alive and m.token == 1 and w.mobs[9].alive and not w.mobs[9].aggro:
            w.set_target(9)
    w.damage = damage


def mobs():
    return [Mob(1, pos=(10, 0)), Mob(9, npc_id=555, pos=(18, 12))]


class ReselectTests(unittest.TestCase):
    def check(self, patch):
        for mode in ('cycle', 'farm'):
            with self.subTest(mode=mode):
                w = World(mobs())
                patch(w)
                r = run(policy(mode), w, stop_on_next_after=0)
                self.assertIn(1, r.skinned, r.final.reason)
                self.assertNotIn(9, [t for _, a, t in r.actions if a in ('attack', 'interact')])

    def test_selection_cleared_after_loot_returns_to_corpse_and_skins(self):
        self.check(clears_target_after_loot)

    def test_macro_selecting_bystander_on_death_returns_to_corpse(self):
        self.check(macro_targets_bystander_on_death)

    def test_route_survives_both(self):
        for patch in (clears_target_after_loot, macro_targets_bystander_on_death):
            with self.subTest(patch=patch.__name__):
                route_mobs = [Mob(1, pos=(32, 6)), Mob(9, npc_id=555, pos=(40, 40)), Mob(2, pos=(62, 22))]
                w = World(route_mobs, SimConfig(tab_cone=1.2), target=0)
                patch(w)
                from prototype.grind import GrindPolicy, GrindSettings
                from prototype.survival import SurvivalSettings
                from tests.test_grind import route
                pol = GrindPolicy(route(), GrindSettings(survival=SurvivalSettings(food_key='8')))
                r = run(pol, w, limit=120)
                self.assertTrue({1, 2} <= r.skinned, pol.summary())


if __name__ == '__main__':
    unittest.main()


def forever_clears_target_on_death(w):
    """WoW Forever (log de 20/11 12:50): na morte o jogo limpa a seleção; com outro
    agressor vivo, a seleção passa para ele."""
    original = w.damage
    def damage(m, amount):
        original(m, amount)
        if not m.alive and w.target == m.token:
            others = [o for o in w.mobs.values() if o.alive and o.aggro]
            w.set_target(others[0].token if others else 0)
    w.damage = damage


class ForeverTwoMobsTests(unittest.TestCase):
    def test_both_corpses_collected_when_game_clears_and_switches_target(self):
        for mode in ('cycle', 'farm'):
            with self.subTest(mode=mode):
                w = World([Mob(1, pos=(10, 0)), Mob(2, pos=(30, 0), aggro_at=3.0)])
                forever_clears_target_on_death(w)
                r = run(policy(mode), w, stop_on_next_after=0)
                self.assertEqual(r.skinned, {1, 2}, r.final.reason)
                self.assertFalse(r.world.combat)

    def test_route_collects_both(self):
        from prototype.grind import GrindPolicy, GrindSettings
        from prototype.survival import SurvivalSettings
        from tests.test_grind import route
        w = World([Mob(1, pos=(32, 6), social=(2,)), Mob(2, pos=(36, 9))], SimConfig(tab_cone=1.2), target=0)
        forever_clears_target_on_death(w)
        pol = GrindPolicy(route(), GrindSettings(survival=SurvivalSettings(food_key='8')))
        r = run(pol, w, limit=90)
        self.assertEqual(r.skinned, {1, 2}, pol.summary())
        self.assertEqual(pol.skins, 2)


class VisionFlickerTests(unittest.TestCase):
    def test_target_bar_misread_on_final_blow_does_not_drop_the_mob(self):
        """Log de 20/11 13:03:19: barra do alvo vazia num quadro com o addon dizendo 'vivo'."""
        from dataclasses import replace as dc_replace
        for mode in ('cycle', 'farm'):
            with self.subTest(mode=mode):
                w = World([Mob(1, pos=(10, 0))])
                original = w.observation
                def observation():
                    o = original()
                    t = w.mob(w.target)
                    if t is not None and t.alive and t.hp/t.max_hp < .3:
                        return dc_replace(o, target_health=None, hostile=False)
                    return o
                w.observation = observation
                r = run(policy(mode), w, stop_on_next_after=0)
                self.assertEqual(r.skinned, {1}, r.final.reason)
