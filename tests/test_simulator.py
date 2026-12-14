"""Regressões da v0.6.9 contra o simulador reativo (sem Windows nem WoW).

Cada teste corresponde a um defeito reproduzido na v0.6.8.
"""
import unittest
from prototype.simulator import World, Mob, SimConfig, run
from prototype.sim_scenarios import SCENARIOS, EXPECTED, play, policy
from prototype.transitions import TransitionRecorder


class ScenarioCatalogTests(unittest.TestCase):
    def test_every_scenario_in_both_modes(self):
        for name in SCENARIOS:
            for mode in ('cycle', 'farm'):
                with self.subTest(name=name, mode=mode):
                    r = play(name, mode)
                    self.assertEqual(r.looted, EXPECTED[name], r.final)
                    self.assertFalse(r.world.combat, 'terminou ainda em combate: '+r.final.reason)


class RegressionTests(unittest.TestCase):
    def assert_never_attacks(self, result, token):
        self.assertNotIn(token, [t for _, a, t in result.actions if a in ('attack', 'interact')])

    def test_bug1_three_aggressors_no_longer_stop_mid_combat(self):
        # 0.6.8: "Combate interrompeu a coleta" com o 3º mob batendo, nada saqueado.
        for mode in ('cycle', 'farm'):
            r = play('tres_social', mode)
            self.assertEqual(r.skinned, {1, 2, 3})
            self.assertIn('3 de 3', r.final.reason)

    def test_bug2_hidden_identity_in_combat_is_unknown_not_a_target_change(self):
        # 0.6.8: o farm contínuo parava em 1,8 s ("O alvo mudou").
        for name in ('guid_secreto', 'guid_secreto_dois'):
            for mode in ('cycle', 'farm'):
                with self.subTest(name=name, mode=mode):
                    self.assertEqual(play(name, mode).looted, EXPECTED[name])

    def test_bug3_add_during_loot_is_fought_then_both_collected(self):
        # 0.6.8: parava durante a esfola com o segundo mob atacando.
        for mode in ('cycle', 'farm'):
            r = play('add_no_saque', mode)
            self.assertEqual(r.skinned, {1, 2})
            self.assertFalse(r.world.combat)

    def test_bug4_bystander_without_focus_defends_and_reports_lost_corpse(self):
        # 0.6.8: um único Tab; ficava 8 s apanhando e desistia.
        r = play('bystander_sem_foco', 'cycle')
        self.assert_never_attacks(r, 9)
        self.assertEqual(r.looted, {2})
        self.assertIn('não puderam ser reselecionados', r.final.reason)

    def test_bug5_evade_continues_farm_and_explains(self):
        # 0.6.8: "Corpo não recuperado" e o farm contínuo parava.
        r = play('evade', 'cycle')
        self.assertTrue(r.final.stop)
        self.assertIn('sem cadáver confirmado', r.final.reason)
        r = play('evade', 'farm')
        self.assertFalse(r.final.stop)
        self.assertEqual(r.final.action, 'next')

    def test_bystander_never_attacked_in_any_scenario(self):
        for name in ('bystander_tab', 'bystander_sem_foco'):
            for mode in ('cycle', 'farm'):
                self.assert_never_attacks(play(name, mode), 9)

    def test_four_aggressors_with_focus_collects_reachable_corpses(self):
        # Atalhos alcançam: atual, último alvo e foco. O 2º corpo fica sem retorno.
        mobs = [Mob(1, pos=(10, 0), social=(2, 3, 4)), Mob(2, pos=(12, 3)), Mob(3, pos=(12, -3)), Mob(4, pos=(9, 4))]
        r = run(policy('cycle'), World(mobs), stop_on_next_after=0)
        self.assertTrue(r.final.stop)
        self.assertEqual(r.final.state, 'CONCLUÍDO')
        self.assertEqual(len(r.looted), 3)
        self.assertIn('1 corpo(s) não puderam', r.final.reason)
        self.assertFalse(r.world.combat)

    def test_corpse_macro_collects_every_corpse_beyond_last_target_and_focus(self):
        # 10/12: "quando mata mais de 2 mobs, esfola somente dois". O macro STFCorpo
        # (addon 0.7.20) seleciona pelo nome os corpos que o último alvo e o foco não alcançam.
        for npcs in ((3124, 3124, 3124, 3124), (3273, 3272, 3272, 3124)):
            with self.subTest(npcs=npcs):
                mobs = [Mob(1, npc_id=npcs[0], pos=(10, 0), social=(2, 3, 4)), Mob(2, npc_id=npcs[1], pos=(12, 3)),
                        Mob(3, npc_id=npcs[2], pos=(12, -3)), Mob(4, npc_id=npcs[3], pos=(9, 4))]
                cfg = SimConfig(corpse_key=True, known_npcs=tuple(set(npcs)))
                r = run(policy('cycle'), World(mobs, cfg), stop_on_next_after=0)
                self.assertEqual(r.final.state, 'CONCLUÍDO', r.final.reason)
                self.assertEqual(r.skinned, {1, 2, 3, 4}, r.final.reason)
                self.assertIn('4 de 4', r.final.reason)
                self.assertIn('corpse', [a for _, a, _ in r.actions])

    def test_corpse_macro_never_attacks_a_live_mob_with_the_same_name(self):
        mobs = [Mob(1, pos=(10, 0), social=(2, 3)), Mob(2, pos=(12, 3)), Mob(3, pos=(12, -3)),
                Mob(9, pos=(6, 6))]      # mesmo nome, vivo, sem aggro: o /targetexact pode pegá-lo
        r = run(policy('cycle'), World(mobs, SimConfig(corpse_key=True)), stop_on_next_after=0)
        self.assertNotIn(9, [t for _, a, t in r.actions if a in ('attack', 'interact')])
        self.assertTrue(r.world.mobs[9].alive)


class TransitionLogTests(unittest.TestCase):
    def test_every_state_change_is_logged_with_context(self):
        r = play('dois_social', 'cycle')
        states = [t['para'] for t in r.transitions]
        for expected in ('APROXIMAR', 'COMBATE', 'PROCURAR AGRESSOR', 'AGRESSOR EM COMBATE', 'COLETAR', 'CONCLUÍDO'):
            self.assertIn(expected, states)
        for t in r.transitions:
            self.assertIn('flags', t['contexto'])
            self.assertIn('seq', t['contexto'])
        changes = [t for t in r.transitions if t['de'] != t['para'] and t['de'] is not None]
        self.assertTrue(all(t['tempo_no_anterior'] is not None for t in changes))

    def test_sink_receives_entries(self):
        seen = []
        recorder = TransitionRecorder(seen.append)
        run(policy('cycle'), SCENARIOS['parado'][1](), recorder=recorder)
        self.assertEqual(len(seen), len(recorder.transitions))
        self.assertEqual(seen[-1]['para'], 'CONCLUÍDO')


if __name__ == '__main__':
    unittest.main()
