from dataclasses import asdict,replace
from pathlib import Path
import logging
import queue
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from prototype.selected_cycle import SelectedCyclePolicy,CorpsePolicy
from prototype.automatic import AutoSettings
from prototype.autoui import run_automatic
from tests.test_automatic import packet,visual,encoded


class CorpseTests(unittest.TestCase):
    def setUp(self):
        self.p=packet(flags=7|512,caps=511,known_skin=0)
        self.v=visual(target_health=None,hostile=False)
        self.now=0
        self.policy=CorpsePolicy(self.p,0)

    def step(self,dt=.2,**changes):
        self.now+=dt;self.p=replace(self.p,**changes)
        return self.policy.step(replace(self.v,timestamp=self.now),self.p)

    def looted(self):
        self.assertEqual(self.step().action,'back')
        self.assertEqual(self.step(.6).action,'interact')
        self.assertEqual(self.step(loot_seq=1,bag_seq=1).state,'VERIFICAR ESFOLA')

    def test_loot_then_skin_then_receive_and_stop(self):
        self.looted()
        self.assertEqual(self.step(1).action,'interact')
        self.step(skin_seq=1,skin_npc=3124,skin_token=123,loot_seq=2,bag_seq=2,flags=0,npc_id=0,token=0)
        result=self.step()
        self.assertTrue(result.stop)
        self.assertTrue(self.policy.skin_confirmed)
        self.assertTrue(self.policy.completed)
        self.assertIn('esfola concluídos',result.reason)

    def test_no_profession_still_loots_without_second_interaction(self):
        self.p=replace(self.p,skill=0,caps=511-64)
        self.looted()
        result=self.step()
        self.assertTrue(result.stop)
        self.assertIsNone(result.action)
        self.assertIn('Skinning não está reconhecido',result.reason)
        self.assertFalse(self.policy.skin_confirmed)

    def test_non_skinnable_still_loots_and_explains(self):
        self.looted()
        result=self.step(1,flags=7)
        self.assertTrue(result.stop)
        self.assertIn('não está identificado como esfolável',result.reason)
        self.assertIsNone(result.action)

    def test_old_addon_fallback_to_confirmed_catalog(self):
        self.p=replace(self.p,caps=255,flags=7,known_skin=1,known_rank=1)
        self.looted()
        self.assertEqual(self.step(1).action,'interact')

    def test_unknown_tooltip_and_catalog_does_not_skin_blindly(self):
        self.p=replace(self.p,caps=255,flags=7,known_skin=0)
        self.looted()
        self.assertIsNone(self.step(1).action)
        result=self.step(3)
        self.assertTrue(result.stop)
        self.assertIn('Esfola não identificada',result.reason)
        self.assertFalse(self.policy.skin_confirmed)

    def test_wrong_corpse_skin_success_does_not_count(self):
        self.looted();self.step(1)
        result=self.step(skin_seq=1,skin_npc=3099,skin_token=555,bag_seq=2)
        self.assertFalse(result.stop)
        self.assertFalse(self.policy.skin_confirmed)

    def test_first_interaction_on_empty_corpse_can_skin(self):
        self.step();self.step(.6)
        self.step(skin_seq=1,skin_npc=3124,skin_token=123,loot_seq=1,bag_seq=1)
        self.assertTrue(self.step().stop)
        self.assertTrue(self.policy.skin_confirmed)

    def test_loot_open_blocks_skin_and_no_duplicate_while_casting(self):
        self.looted()
        self.assertIsNone(self.step(1,flags=7|512|256).action)
        self.assertEqual(self.step(flags=7|512).action,'interact')
        self.assertIsNone(self.step(5,casting=1).action)

    def test_no_progress_timeout_on_loot(self):
        self.step();self.step(.6)
        self.assertTrue(self.step(16).stop)

    def test_live_target_or_target_switch_blocks_interaction(self):
        for changes in ({'flags':3},{'token':124},{'caps':0}):
            with self.subTest(changes=changes):
                self.assertTrue(CorpsePolicy(self.p,0).step(self.v,replace(self.p,**changes)).stop)

    def test_new_combat_blocks_loot(self):
        self.step();self.step(.6)
        self.assertTrue(self.step(flags=7|32|512).stop)

    def test_inventory_or_health_stops(self):
        self.assertTrue(self.step(free_bags=0).stop)
        p=CorpsePolicy(self.p,0)
        self.assertTrue(p.step(replace(self.v,health=.2),self.p).stop)


class CombatCycleTests(unittest.TestCase):
    def setUp(self):
        self.policy=SelectedCyclePolicy(AutoSettings())
        self.p=packet(skill=0,caps=255-64,known_skin=0)
        self.now=0
        self.v=visual()

    def step(self,dt=.2,**changes):
        self.now+=dt;self.p=replace(self.p,**changes)
        return self.policy.step(replace(self.v,timestamp=self.now),self.p)

    def fight(self):
        result=None
        for _ in range(9):result=self.step()
        self.assertEqual(result.action,'attack')

    def test_new_druid_fights_then_enters_loot_without_skinning(self):
        self.fight()
        self.v=replace(self.v,target_health=None,hostile=False)
        self.assertEqual(self.step(flags=7).action,'back')
        self.assertEqual(self.step(.6).action,'interact')
        self.step(loot_seq=1,bag_seq=1)
        result=self.step()
        self.assertTrue(result.stop)
        self.assertIn('Skinning não está reconhecido',result.reason)

    def test_already_dead_target_starts_directly_with_corpse(self):
        self.p=replace(self.p,flags=7,caps=3|8|32|128)
        self.v=replace(self.v,target_health=None,hostile=False)
        result=None
        for _ in range(5):result=self.step()
        self.assertEqual(result.action,'back')
        self.assertEqual(self.step(.6).action,'interact')

    def test_missing_guid_in_combat_does_not_claim_a_corpse(self):
        self.fight()
        self.step(1,flags=35,caps=250,token=0,npc_id=0)
        self.assertIsNone(self.policy.corpse)
        self.v=replace(self.v,target_health=None)
        result=self.step(6)
        self.assertIsNone(result.action)
        self.assertIsNone(self.policy.corpse)
        self.assertTrue(self.step(6).stop)

    def test_confirmed_target_switch_interrupts(self):
        self.fight()
        self.assertTrue(self.step(token=555).stop)

    def test_deadline_does_not_cut_off_confirmed_corpse_cleanup(self):
        self.fight()
        self.v=replace(self.v,target_health=None,hostile=False)
        self.assertEqual(self.step(301,flags=7).action,'back')
        self.assertEqual(self.step(.6).action,'interact')

    def test_deadline_still_stops_a_live_fight(self):
        self.fight()
        result=self.step(301)
        self.assertTrue(result.stop)
        self.assertIsNone(result.action)

    def test_empty_bags_and_higher_level_block_initial_attack(self):
        self.assertTrue(self.step(free_bags=0).stop)
        policy=SelectedCyclePolicy(AutoSettings())
        result=policy.step(self.v,packet(target_level=6))
        self.assertIsNone(result.action)
        self.assertIsNone(policy.target)


class IntegratedCycleTests(unittest.TestCase):
    def test_loop_sends_attack_then_loot_then_skin_without_manual_restart(self):
        calls=[];events=queue.Queue();count=[0]
        class FiniteEvent(threading.Event):
            def wait(self,timeout=None):
                if count[0]>=35:self.set()
                return self.is_set()
        def capture(hwnd,screen):
            count[0]+=1;n=count[0]
            changes={'heartbeat':n,'known_skin':0,'caps':511,'flags':3}
            if n>=10: changes['flags']=7|512
            if n>=15: changes.update(loot_seq=1,bag_seq=1)
            if n>=22: changes.update(loot_seq=2,bag_seq=2,skin_seq=1,skin_npc=3124,skin_token=123,flags=0,npc_id=0,token=0)
            return encoded(packet(**changes)),[0,0,240,20]
        with tempfile.TemporaryDirectory() as tmp:
            app=SimpleNamespace(data=Path(tmp),events=events,stop_event=FiniteEvent(),log=logging.getLogger('cycle-test'))
            app.log.disabled=True
            app.windows_api=SimpleNamespace(emergency=lambda:False,focused=lambda hwnd:True,capture=capture,
                geometry=lambda hwnd:[0,0,240,20],tap=lambda key,hwnd,stop:calls.append(key),
                cancel_movement=lambda key,hwnd:None,release=lambda:None)
            class Screen:
                def __enter__(self):return self
                def __exit__(self,*args):pass
            ticks=iter(i*.2 for i in range(1000))
            profile={'class':'druid','operation':'cycle','geometry':[0,0,240,20],'keys':{'attack':'1'},
                'targeting':{'attack_neutral':True},'automatic':asdict(AutoSettings()),'policy':{}}
            with patch.dict('sys.modules',{'mss':SimpleNamespace(mss=Screen)}), \
                 patch('prototype.autoui.time.monotonic',side_effect=lambda:next(ticks)), \
                 patch('prototype.autoui.observe',side_effect=lambda frame,p,data,t,*args:visual(t,target_health=None if count[0]>=10 else 1,hostile=count[0]<10)):
                run_automatic(app,123,profile,True)
            self.assertIn('1',calls)
            self.assertEqual(calls.count('F'),2)
            self.assertLess(calls.index('1'),calls.index('F'))
            decisions=[event[3] for event in events.queue if event[0]=='auto_tick']
            self.assertTrue(any(d.state=='CONCLUÍDO' and d.stop for d in decisions))
            self.assertTrue(app.stop_event.is_set())


if __name__=='__main__':unittest.main()
