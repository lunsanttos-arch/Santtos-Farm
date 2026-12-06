import unittest
from dataclasses import replace
from prototype.automatic import AutoPolicy, AutoSettings
from prototype.selected_cycle import SelectedCyclePolicy
from prototype.two_mobs import BearCollection
from prototype.telemetry import _make_packet, FIELDS
from tests.test_automatic import packet, visual


class PairTests(unittest.TestCase):
    def test_wire_decodes_focus_keys(self):
        from dataclasses import asdict
        data = {'magic':0x535446,'version':2,'checksum':0,**asdict(packet(caps=1023,flags=1059))}
        data['back_vk'] = 83 + 256*72 + 65536*74
        p = _make_packet([data[k] for k in FIELDS], (0,0,216,18))
        self.assertEqual((p.back_vk,p.focus_set_vk,p.focus_get_vk),(83,72,74))
        self.assertTrue(p.flag(1024))

    def encounter(self, mode, focus, second_skinnable=True, clear_selection=False):
        settings = AutoSettings(cast_interval=1,maximum_session=60)
        policy = (AutoPolicy if mode=='farm' else SelectedCyclePolicy)(settings, bear=True)
        first, second, bystander = 101,102,103
        selected = first
        hp = {first:2,second:3,bystander:3}
        awaiting_second = False
        fighting = False
        started_pair = False
        saved = None
        looted, skinned = set(),set()
        skin_token = loot_seq = skin_seq = 0
        actions=[]
        for tick in range(300):
            now=tick*.2
            alive = hp.get(selected,0)>0
            flags = 3 if alive else (5 if selected else 0)
            if selected and not alive and (selected!=second or second_skinnable): flags |= 512
            if fighting: flags |= 32
            if fighting and selected==second: flags |= 1024
            if saved==selected: flags |= 2048
            p=packet(caps=1023 if not fighting else 1023-8, flags=flags, token=selected, npc_id=3124 if selected else 0,
                     last_vk=71,focus_set_vk=72 if focus else 0,focus_get_vk=74 if focus else 0,
                     skin_seq=skin_seq,skin_npc=3124 if skin_seq else 0,skin_token=skin_token,
                     loot_seq=loot_seq,bag_seq=loot_seq,known_skin=int(selected!=bystander))
            v=visual(now,target_health=hp.get(selected,0)/3 if alive else None,hostile=alive,combat=fighting)
            d=policy.step(v,p)
            if d.action: actions.append((d.action,selected))
            if d.stop:
                self.assertEqual(mode,'cycle',d)
                self.assertEqual(d.state,'CONCLUÍDO',d)
                break
            if d.action=='attack':
                self.assertTrue(alive)
                self.assertNotEqual(selected,bystander)
                fighting=True
                hp[selected]-=1
                if hp[second]==0:
                    fighting=False
                    if clear_selection:
                        selected=0
                        awaiting_second=True
            elif d.action=='set_focus': saved=selected
            elif d.action=='get_focus': selected=saved
            elif d.action=='last':
                selected = second if awaiting_second else first
                awaiting_second = False
            elif d.action=='next':
                if not fighting:
                    self.assertEqual(skinned,{first,second} if second_skinnable else {first})
                    break
                selected=bystander if focus and not started_pair else second
                started_pair=True
            elif d.action=='interact' and alive:
                self.assertNotEqual(selected,bystander)
            elif d.action=='interact':
                self.assertFalse(fighting)
                self.assertEqual((hp[first],hp[second]),(0,0))
                loot_seq+=1
                if selected in looted:
                    skinned.add(selected)
                    skin_token=selected
                    skin_seq+=1
                looted.add(selected)
        self.assertEqual(looted,{first,second})
        self.assertEqual(skinned,{first,second} if second_skinnable else {first})
        self.assertLess(actions.index(('interact',second)),actions.index(('attack',second)))

    def test_both_modes_collect_both_only_after_combat(self):
        for mode in ('farm','cycle'):
            for focus in (True,False):
                with self.subTest(mode=mode,focus=focus):
                    self.encounter(mode,focus)

    def test_second_corpse_disappears_from_selection_and_is_recovered(self):
        self.encounter('farm', True, clear_selection=True)

    def test_second_without_leather_still_looted_and_first_skinned(self):
        self.encounter('cycle', True, second_skinnable=False)

    def test_unconfirmed_bystander_never_attacked_or_looted(self):
        corpse=packet(flags=37,caps=1023,last_vk=71)
        policy=BearCollection(corpse,0,corpse,1)
        self.assertEqual(policy.step(visual(2),corpse).action,'next')
        other=replace(corpse,token=444,flags=35)
        for t in range(3,12):
            d=policy.step(visual(t),other)
            # v0.6.9: novos Tabs são permitidos para defender; o NPC que não
            # ataca o Druida nunca recebe ataque, interação ou saque.
            self.assertIn(d.action,(None,'next'))
        self.assertTrue(d.stop)
