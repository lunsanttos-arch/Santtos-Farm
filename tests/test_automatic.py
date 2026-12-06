from dataclasses import replace, asdict
import unittest
from PIL import Image, ImageDraw
from prototype.core import Observation
from prototype.automatic import AutoPolicy, AutoSettings, eligibility
from prototype.telemetry import Packet, PacketWatch, FIELDS, MAX, read_packet, setup_errors


def packet(**changes):
    return replace(Packet(heartbeat=1, flags=3, caps=255, npc_id=3124, token=123, target_level=3,
                          player_level=5, free_bags=10, reaction=4, known_skin=1, known_rank=1,
                          interact_vk=70, next_vk=9, back_vk=83, skill=1, click_to_move=1,
                          auto_loot=1, attack_spell=686, session=1), **changes)


def visual(t=0, **changes):
    return replace(Observation(t, 1, 1, 1, True, False, False, target_reaction='yellow'), **changes)


def encoded(p, size=(240, 20), box=(0, 0, 216, 6)):
    data = {'magic': 0x535446, 'version': 1, **asdict(p)}
    values = [data[name] for name in FIELDS[:-1]]
    values.append(sum(v*(i+1) for i,v in enumerate(values)) % MAX)
    frame = Image.new('RGB', size)
    draw = ImageDraw.Draw(frame)
    for i, v in enumerate(values):
        x1 = box[0]+i*(box[2]-box[0])//36
        x2 = box[0]+(i+1)*(box[2]-box[0])//36
        draw.rectangle([x1, box[1], x2-1, box[3]-1], fill=(v>>16, (v>>8)&255, v&255))
    return frame


class ProtocolTests(unittest.TestCase):
    def test_roundtrip_all_fields(self):
        p = packet(heartbeat=65535, token=0xEBCD12, skin_seq=12)
        self.assertEqual(read_packet(encoded(p)), p)

    def test_resized_manual_strip(self):
        p = packet()
        box = (10, 10, 442, 22)
        self.assertEqual(read_packet(encoded(p, (500, 100), box), box), p)

    def test_bad_checksum(self):
        frame = encoded(packet())
        frame.putpixel((15, 3), (1, 2, 3))
        with self.assertRaises(ValueError): read_packet(frame)

    def test_no_addon(self):
        with self.assertRaises(ValueError): read_packet(Image.new('RGB', (240,20)))

    def test_invalid_box(self):
        for box in ([0,0,500,20], [0,0,100,6], [0,0,216,1]):
            with self.subTest(box=box), self.assertRaises(ValueError): read_packet(encoded(packet()), box)

    def test_heartbeat_freeze_and_reload(self):
        watch = PacketWatch()
        watch.check(packet(heartbeat=65535), 0)
        watch.check(packet(heartbeat=0), .2)
        # 0.7.3: limite de 3 s (engasgos do WoW no teste do usuário em 20/11).
        with self.assertRaisesRegex(ValueError, 'congelou'): watch.check(packet(heartbeat=0), 3.5)
        with self.assertRaisesRegex(ValueError, 'recarregado'): watch.check(packet(session=2), 3)

    def test_setup_fail_closed(self):
        self.assertEqual(setup_errors(packet()), [])
        for changes in ({'interact_vk': 0}, {'back_vk':119}, {'next_vk':70}, {'click_to_move':0},
                        {'auto_loot':0}, {'caps':0}, {'skill':0}, {'attack_spell':0}):
            with self.subTest(changes=changes): self.assertTrue(setup_errors(packet(**changes)))


class EligibilityTests(unittest.TestCase):
    def test_known_yellow_allowed(self):
        self.assertTrue(eligibility(packet(), visual())[0])

    def test_yellow_toggle(self):
        self.assertFalse(eligibility(packet(), visual(), False)[0])

    def test_no_species_guess(self):
        self.assertFalse(eligibility(packet(known_skin=0), visual())[0])

    def test_skill_level_players_pets_dead_and_unknown_blocked(self):
        for changes in ({'known_rank':2}, {'target_level':6}, {'target_level':0}, {'player_level':0},
                        {'flags':11}, {'flags':19}, {'flags':7}, {'caps':0}, {'npc_id':0},
                        {'token':0}, {'reaction':5}, {'reaction':0}, {'flags':1}):
            with self.subTest(changes=changes): self.assertFalse(eligibility(packet(**changes), visual())[0])

    def test_visual_blocks_green_even_with_old_knowledge(self):
        self.assertFalse(eligibility(packet(), visual(hostile=False, target_reaction='green'))[0])


class CycleTests(unittest.TestCase):
    def setUp(self):
        self.p = packet()
        self.v = visual()
        self.policy = AutoPolicy()
        self.t = 0

    def step(self, dt=.2, **changes):
        self.t += dt
        self.p = replace(self.p, heartbeat=self.p.heartbeat+1, **changes)
        return self.policy.step(replace(self.v, timestamp=self.t), self.p)

    def ready(self):
        for _ in range(8):
            decision = self.step()
        self.assertEqual(decision.action, 'interact')
        self.assertEqual(self.policy.phase, 'APROXIMAR')

    def fight(self):
        self.ready()
        self.assertEqual(self.step(range_state=2).action, 'back')
        self.step(.6)
        self.assertEqual(self.policy.phase, 'COMBATE')
        return self.step(flags=35)

    def loot(self):
        self.fight()
        self.v = replace(self.v, energy=.8)
        self.assertEqual(self.step(flags=7).action, 'back')
        self.assertEqual(self.step(.7).action, 'interact')
        self.assertEqual(self.policy.phase, 'SAQUE')

    def test_full_cycle_and_vanishing_corpse_same_frame_events(self):
        self.loot()
        self.assertEqual(self.step(loot_seq=1, bag_seq=1).action, 'interact')
        self.assertEqual(self.policy.phase, 'ESFOLAR')
        self.step(skin_seq=1, skin_npc=3124, skin_token=123, loot_seq=2, bag_seq=2,
                  flags=0, token=0, npc_id=0)
        result = self.step()
        self.assertEqual(result.action, 'next')
        self.assertEqual(self.policy.completed, 1)
        self.assertAlmostEqual(self.policy.stats['3124']['max_cost'], .2)

    def test_unknown_never_interacts_or_attacks(self):
        self.p = replace(self.p, known_skin=0)
        actions = [self.step().action for _ in range(12)]
        self.assertNotIn('attack', actions)
        self.assertNotIn('interact', actions)
        self.assertIn('next', actions)

    def test_mana_gate_precedes_movement(self):
        self.v = replace(self.v, energy=.64)
        actions = [self.step().action for _ in range(10)]
        self.assertEqual(self.policy.phase, 'RECUPERAR')
        self.assertNotIn('interact', actions)
        self.v = replace(self.v, energy=.65)
        self.assertEqual(self.step().action, 'interact')

    def test_learned_cost_increases_resource_requirement(self):
        self.policy.stats['3124'] = {'max_cost': .5}
        self.v = replace(self.v, energy=.8)
        for _ in range(10): self.step()
        self.assertEqual(self.policy.phase, 'RECUPERAR')

    def test_no_progress_stops(self):
        self.fight()
        self.assertTrue(self.step(21).stop)

    def test_reserve_during_fight_stops(self):
        self.fight()
        self.v = replace(self.v, energy=.25)
        self.assertTrue(self.step().stop)

    def test_casting_suppresses_duplicate_key(self):
        self.fight()
        self.assertIsNone(self.step(4, casting=1).action)

    def test_wrong_corpse_skin_event_does_not_count(self):
        self.loot()
        self.step(loot_seq=1)
        self.step(skin_seq=1, skin_npc=3099, skin_token=555, bag_seq=2)
        self.assertEqual(self.policy.completed, 0)
        self.assertEqual(self.policy.phase, 'ESFOLAR')

    def test_no_loot_corpse_first_interaction_can_skin(self):
        self.loot()
        self.step(skin_seq=1, skin_npc=3124, skin_token=123, loot_seq=1, bag_seq=1)
        self.assertEqual(self.policy.phase, 'COURO')
        self.assertEqual(self.step().action, 'next')

    def test_skin_does_not_claim_received_without_bag_or_loot(self):
        self.loot()
        self.step(loot_seq=1)
        self.step(skin_seq=1, skin_npc=3124, skin_token=123)
        self.assertEqual(self.policy.completed, 0)
        self.assertTrue(self.step(9).stop)

    def test_loot_timeout(self):
        self.loot()
        self.assertTrue(self.step(16).stop)

    def test_approach_timeout(self):
        self.ready()
        self.assertTrue(self.step(13, flags=67).stop)

    def test_manual_target_change_interrupts(self):
        self.ready()
        self.assertTrue(self.step(token=124).stop)

    def test_unexpected_combat_interrupts_before_pull(self):
        self.assertTrue(self.step(flags=35).stop)

    def test_focus_geometry_health_and_bags_stop(self):
        for changes in ({'focused':False}, {'geometry_ok':False}, {'valid':False}, {'health':.2}):
            with self.subTest(changes=changes):
                self.assertTrue(AutoPolicy().step(visual(**changes), packet()).stop)
        self.assertTrue(AutoPolicy().step(visual(), packet(free_bags=0)).stop)

    def test_session_limit(self):
        self.step()
        self.assertTrue(self.step(301).stop)

    def test_binding_changes_stop(self):
        self.step()
        self.assertTrue(self.step(interact_vk=71).stop)

    def test_settings_nan_and_excess(self):
        for values in ({'reserve':float('nan')}, {'reserve':.9}, {'maximum_session':1801}, {'cast_interval':0}):
            with self.subTest(values=values), self.assertRaises(ValueError): AutoSettings(**values).validate()


if __name__ == '__main__': unittest.main()
