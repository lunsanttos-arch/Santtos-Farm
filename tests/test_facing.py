"""01/01: "pq eu to morrendo?" O 2º bicho atacava por trás; o Druida apertava o ataque de costas para
ele ("Você está de costas para o alvo") por quase um minuto, sem dano, até morrer."""
import unittest
from prototype.simulator import World, Mob, SimConfig, run
from prototype.grind import GrindPolicy, GrindSettings
from prototype.survival import SurvivalSettings
from tests.test_grind import route


class FacingTests(unittest.TestCase):
    def test_turns_around_when_the_game_says_the_target_is_behind(self):
        mob = Mob(1, pos=(-3.0, 0.0))                 # atrás (o personagem olha para +x)
        world = World([mob], SimConfig(tab_cone=1.2, face_check=True, interact_faces=False), target=1)
        world.aggro(mob)
        policy = GrindPolicy(route(), GrindSettings(survival=SurvivalSettings(food_key='8')))
        r = run(policy, world, limit=120)
        self.assertFalse(world.mobs[1].alive)
        self.assertTrue(any('De costas para o bicho' in t['motivo'] for t in r.transitions))


if __name__ == '__main__':
    unittest.main()
