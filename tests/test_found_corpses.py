"""27/12: esfolar corpos que outros jogadores mataram (já saqueados, ainda esfoláveis)."""
import unittest
from prototype.simulator import World, Mob, SimConfig, run
from prototype.grind import GrindPolicy, GrindSettings
from prototype.survival import SurvivalSettings
from tests.test_grind import route


def policy(**kw):
    return GrindPolicy(route(), GrindSettings(survival=SurvivalSettings(food_key='8'), **kw))


def other_players_corpse(token, pos):
    return Mob(token, pos=pos, hp=0.0, looted=True)     # morto e saqueado por outro jogador


class FoundCorpseTests(unittest.TestCase):
    cfg = dict(tab_cone=1.2, corpse_key=True, corpse_scan=True)

    def test_skins_a_corpse_left_by_another_player_near_the_route(self):
        w = World([other_players_corpse(50, (12.0, 4.0))], SimConfig(**self.cfg))
        r = run(policy(), w, limit=80)
        self.assertTrue(w.mobs[50].skinned, [t['motivo'] for t in r.transitions][-10:])
        self.assertTrue(any('Corpo esfolável' in t['motivo'] for t in r.transitions))
        self.assertTrue(any('Corpo achado esfolado' in t['motivo'] for t in r.transitions))

    def test_never_attacks_a_live_mob_found_by_name(self):
        w = World([Mob(9, pos=(30.0, 30.0))], SimConfig(**self.cfg))
        r = run(policy(), w, limit=200)
        scans = [a for _, a, _ in r.actions if a == 'corpse']
        self.assertTrue(scans)
        self.assertFalse(any('Corpo esfolável' in t['motivo'] for t in r.transitions))

    def test_skins_a_corpse_on_the_path_found_by_the_interact_highlight(self):
        """31/12: o nome sempre acha um bicho vivo antes; o destaque da Tecla de interação acha o corpo."""
        corpse = other_players_corpse(50, (45.0, 1.0))           # bem no caminho da rota
        w = World([corpse], SimConfig(**self.cfg, soft_corpse=True, name_scan=False))
        r = run(policy(), w, limit=120)
        self.assertTrue(w.mobs[50].skinned, [t['motivo'] for t in r.transitions][-12:])

    def test_without_the_highlight_the_name_search_alone_misses_it(self):
        corpse = other_players_corpse(50, (45.0, 1.0))
        w = World([corpse], SimConfig(**self.cfg, name_scan=False))
        run(policy(), w, limit=120)
        self.assertFalse(w.mobs[50].skinned)

    def test_scans_every_15_yards_walked(self):
        from prototype.grind import SCAN_YARDS
        w = World([Mob(9, pos=(300.0, 300.0))], SimConfig(**self.cfg))
        r = run(policy(), w, limit=200)
        scans = [t for t in r.transitions if t['motivo'].startswith('Procurando corpos')]
        self.assertGreater(len(scans), 2)
        self.assertEqual(SCAN_YARDS, 15.0)

    def test_option_off_does_not_scan(self):
        w = World([other_players_corpse(50, (12.0, 4.0))], SimConfig(**self.cfg))
        r = run(policy(skin_found=False), w, limit=200)
        self.assertNotIn('corpse', [a for _, a, _ in r.actions])
        self.assertFalse(w.mobs[50].skinned)

    def test_gives_up_fast_on_a_corpse_still_holding_the_killers_loot(self):
        corpse = Mob(50, pos=(12.0, 4.0), hp=0.0, looted=False, tapped=True)
        w = World([corpse], SimConfig(**self.cfg))
        r = run(policy(), w, limit=120)
        self.assertFalse(w.mobs[50].skinned)
        gave_up = [t for t in r.transitions if 'ainda tem o saque de quem matou' in t['motivo']]
        self.assertTrue(gave_up, [t['motivo'] for t in r.transitions][:15])
        went = next(t for t in r.transitions if 'Corpo esfolável' in t['motivo'])
        self.assertLess(gave_up[0]['t']-went['t'], 5)

    def test_far_corpse_is_ignored(self):
        w = World([other_players_corpse(50, (12.0, 4.0))], SimConfig(**self.cfg))
        w.mobs[50].pos = (60.0, 60.0)
        r = run(policy(), w, limit=200)
        self.assertFalse(w.mobs[50].skinned)


if __name__ == '__main__':
    unittest.main()
