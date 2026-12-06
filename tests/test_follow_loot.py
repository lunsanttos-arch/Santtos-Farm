from dataclasses import asdict,replace
import logging
from pathlib import Path
import queue
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from prototype.automatic import AutoSettings
from prototype.autoui import run_automatic
from prototype.profiles import druid_bear
from prototype.selected_cycle import CorpsePolicy, SelectedCyclePolicy
from prototype.tracking import FollowTarget, LostTarget
from tests.test_automatic import packet,visual,encoded


class FollowTests(unittest.TestCase):
    def test_destination_refreshes_while_player_is_moving(self):
        follow=FollowTarget(0,3124,123)
        moving=packet(flags=3|64)
        self.assertIsNone(follow.step(.4,moving).action)
        self.assertEqual(follow.step(1.1,moving).action,'interact')
        self.assertIsNone(follow.step(1.4,moving).action)
        self.assertEqual(follow.step(2.2,moving).action,'interact')
        self.assertFalse(follow.step(3,moving).stop)
        self.assertTrue(follow.step(13,moving).stop)

    def test_refresh_needs_same_live_identity_and_no_cast_or_loot(self):
        for changes in ({'token':555},{'npc_id':3000},{'flags':1},{'flags':7},{'flags':11},{'flags':19},
                        {'flags':3|128},{'casting':1},{'flags':3|256},{'caps':255-1},{'caps':255-4},
                        {'caps':255-8},{'reaction':5}):
            with self.subTest(changes=changes):
                d=FollowTarget(0,3124,123).step(1.1,packet(**changes))
                self.assertIsNone(d.action)

    def test_stopped_player_gets_one_destination_refresh_before_braking(self):
        follow=FollowTarget(0,3124,123)
        self.assertIsNone(follow.step(.8,packet()).action)
        self.assertEqual(follow.step(1.1,packet()).action,'interact')
        self.assertIsNone(follow.step(1.3,packet()).action)
        self.assertEqual(follow.step(1.7,packet()).action,'back')


class LootRetryTests(unittest.TestCase):
    def setUp(self):
        self.p=packet(flags=7|512,caps=511)
        self.v=visual(target_health=None,hostile=False)
        self.policy=CorpsePolicy(self.p,0)

    def at(self,t,**changes):
        self.p=replace(self.p,**changes)
        return self.policy.step(replace(self.v,timestamp=t),self.p)

    def test_move_only_interaction_is_repeated_once_stationary(self):
        self.assertEqual(self.at(0).action,'back')
        self.assertEqual(self.at(.6).action,'interact')
        self.assertIsNone(self.at(1.9,flags=7|512|64).action)
        self.assertEqual(self.at(2.2,flags=7|512).action,'interact')
        self.assertIsNone(self.at(2.5).action)
        self.assertIsNone(self.at(3.6,casting=1).action)
        self.assertIsNone(self.at(4,casting=0,flags=7|512|256).action)
        self.assertEqual(self.at(4.2,flags=7|512).action,'interact')

    def test_stale_visual_combat_does_not_override_confirmed_out_of_combat(self):
        self.v=replace(self.v,combat=True)
        self.assertEqual(self.at(0).action,'back')
        self.assertEqual(self.at(.6).action,'interact')

    def test_actual_combat_still_blocks_collection(self):
        self.assertIsNone(self.at(0,flags=7|512|32).action)
        self.assertTrue(self.at(11).stop)

    def test_not_looted_error_returns_to_loot_before_skinning(self):
        self.at(0);self.at(.6)
        self.at(1,loot_seq=1,bag_seq=1)
        self.assertEqual(self.at(2).action,'interact')
        result=self.at(2.2,error_seq=1,error_kind=4)
        self.assertEqual(result.state,'SAQUE')
        self.assertIsNone(result.action)
        self.assertEqual(self.at(3.2).action,'interact')
        self.assertEqual(self.at(3.4,loot_seq=2,bag_seq=2).state,'VERIFICAR ESFOLA')
        self.assertEqual(self.at(4.4).action,'interact')

    def test_retry_is_bounded_and_never_counts_a_missing_loot(self):
        actions=[self.at(0).action,self.at(.6).action]
        for t in (2,4,6,8,10,12,14):actions.append(self.at(t).action)
        self.assertEqual(actions.count('interact'),5)
        self.assertTrue(self.at(16).stop)
        self.assertFalse(self.policy.skin_confirmed)

    def test_loot_closed_in_first_dead_frame_is_not_lost(self):
        policy=SelectedCyclePolicy(AutoSettings())
        for n in range(1,10):policy.step(visual(n*.2),packet())
        dead=replace(self.p,loot_seq=1,bag_seq=1)
        self.assertEqual(policy.step(visual(2,target_health=None),dead).action,'back')
        result=policy.step(visual(2.7,target_health=None),dead)
        self.assertEqual(result.state,'VERIFICAR ESFOLA')
        self.assertIsNone(result.action)
        self.assertEqual(policy.step(visual(3.7,target_health=None),dead).action,'interact')


class MovingWorld:
    """Modelo reativo: F mira a posição atual; chegar não executa loot sozinho."""
    def __init__(self):
        self.t=0.;self.player=0.;self.mob=7.;self.destination=None;self.hp=1.
        self.dead_at=None;self.fought=False;self.looted=False;self.skinned=False
        self.loot_seq=self.bag_seq=self.skin_seq=0
        self.skin_until=None;self.skin_base=0
        self.calls=[];self.live_destinations=[];self.ignored_loot=False

    def moving(self):
        return self.destination is not None and abs(self.player-self.destination)>.03

    def advance(self):
        self.t+=.2
        if self.hp>0:self.mob+=.18
        if self.destination is not None:
            delta=self.destination-self.player
            self.player+=max(-.8,min(.8,delta))
        if self.skin_until is not None and self.t>=self.skin_until:
            self.skin_until=None;self.skinned=True;self.skin_seq+=1;self.bag_seq+=1;self.loot_seq+=1

    def tap(self,key,hwnd,stop):
        self.calls.append((self.t,key,self.hp>0))
        if key=='S':self.destination=None
        elif key=='F':
            self.destination=self.mob
            if self.hp>0:self.live_destinations.append(self.mob)
            elif abs(self.player-self.mob)<.35:
                if not self.looted:
                    if not self.ignored_loot:self.ignored_loot=True;return
                    self.looted=True;self.loot_seq+=1;self.bag_seq+=1
                elif not self.skinned and self.skin_until is None:
                    self.skin_until=self.t+1.4
        elif key=='5' and self.hp>0 and abs(self.player-self.mob)<1.25:
            self.fought=True;self.hp=max(0,self.hp-.5)
            if self.hp==0:self.dead_at=self.t

    def frame(self,hwnd,screen):
        self.advance()
        flags=3 if self.hp>0 else 1|4|512
        if self.moving():flags|=64
        if self.fought and (self.hp>0 or self.t-self.dead_at<.6):flags|=32
        if self.skin_until is not None:flags|=128
        p=packet(heartbeat=int(round(self.t*5)),flags=flags,caps=511,attack_spell=0,
                 loot_seq=self.loot_seq,bag_seq=self.bag_seq,skin_seq=self.skin_seq,
                 skin_npc=3124 if self.skinned else 0,skin_token=123 if self.skinned else 0,
                 casting=int(self.skin_until is not None))
        return encoded(p),[0,0,240,20]


class SessionLogWorld(MovingWorld):
    """A seleção cai no fim da luta e a leitura de movimento some em combate."""
    def __init__(self):
        super().__init__()
        self.reselected = False

    def frame(self, hwnd, screen):
        from prototype.telemetry import read_packet
        frame, geometry = super().frame(hwnd, screen)
        packet = replace(read_packet(frame), last_vk=ord('G'))
        if self.hp and self.destination is not None and abs(self.player-self.mob) < 1.2:
            self.fought = True
        if self.fought and self.hp:
            packet = replace(packet, caps=247, flags=35)
        if self.dead_at is not None and not self.reselected:
            packet = replace(packet, npc_id=0, token=0, caps=239,
                             flags=32 if self.t-self.dead_at < .8 else 0)
        return encoded(packet), geometry

    def tap(self, key, hwnd, stop):
        if key == 'G':
            self.reselected = True
        super().tap(key, hwnd, stop)


class ReactiveWorldTests(unittest.TestCase):
    def run_world(self,operation,world_type=MovingWorld,cycles=1):
        world=world_type();events=queue.Queue()
        class FiniteEvent(threading.Event):
            def wait(self,timeout=None):
                if world.t>35*cycles or (operation=='farm' and sum(c[1]=='TAB' for c in world.calls)>=cycles):
                    self.set()
                return self.is_set()
        with tempfile.TemporaryDirectory() as tmp:
            app=SimpleNamespace(data=Path(tmp),events=events,stop_event=FiniteEvent(),log=logging.getLogger('moving-world'))
            app.log.disabled=True
            app.windows_api=SimpleNamespace(emergency=lambda:False,focused=lambda h:True,capture=world.frame,
                geometry=lambda h:[0,0,240,20],tap=world.tap,cancel_movement=lambda *a:None,release=lambda:None)
            profile=druid_bear();profile['operation']=operation;profile['keys']['attack']='5'
            profile['geometry']=[0,0,240,20];profile['automatic']=asdict(AutoSettings(cast_interval=1,maximum_session=60))
            class Screen:
                def __enter__(self):return self
                def __exit__(self,*args):pass
            with patch.dict('sys.modules',{'mss':SimpleNamespace(mss=Screen)}), \
                 patch('prototype.autoui.time.monotonic',side_effect=lambda:world.t), \
                 patch('prototype.autoui.observe',side_effect=lambda f,p,data,t,*a:visual(t,energy=None,
                       target_health=world.hp or None,hostile=world.hp>0,combat=world.fought)):
                run_automatic(app,123,profile,True)
            return world,list(events.queue)

    def check_world(self,operation):
        world,events=self.run_world(operation)
        self.assertGreaterEqual(len(world.live_destinations),2)
        self.assertGreater(world.live_destinations[-1],world.live_destinations[0])
        self.assertEqual(world.hp,0)
        self.assertTrue(world.ignored_loot)
        self.assertTrue(world.looted)
        self.assertTrue(world.skinned)
        self.assertFalse(any(e[0]=='end' for e in events),events)
        decisions=[e[3] for e in events if e[0]=='auto_tick']
        if operation=='cycle':self.assertTrue(any(d.state=='CONCLUÍDO' for d in decisions))
        else:self.assertTrue(any(d.action=='next' and 'Ciclo 1' in d.reason for d in decisions))

    def test_combat_without_movement_then_lost_selection_in_both_modes(self):
        for operation in ('cycle','farm'):
            with self.subTest(operation=operation):
                world,events=self.run_world(operation,SessionLogWorld)
                self.assertFalse(any(e[0]=='end' for e in events),events)
                self.assertEqual(sum(key=='G' for _,key,_ in world.calls),1)
                self.assertTrue(world.looted)
                self.assertTrue(world.skinned)
                self.assertTrue(any(e[0]=='auto_tick' and
                                    (e[3].state=='CONCLUÍDO' or 'Ciclo 1' in e[3].reason)
                                    for e in events))

    def test_reselection_requires_same_dead_unit_or_times_out(self):
        recovery = LostTarget(0)
        absent = packet(flags=0, npc_id=0, token=0, last_vk=0)
        self.assertIsNone(recovery.step(1,absent,3124,123).action)
        self.assertTrue(recovery.step(9,absent,3124,123).stop)
        for result in (packet(flags=5, token=444), packet(flags=3)):
            self.assertTrue(LostTarget(0).step(1,result,3124,123).stop)

    def test_second_exemplar_approached_before_macro_and_both_collected(self):
        from prototype.telemetry import read_packet

        class TwoMobs(MovingWorld):
            second = False

            def tap(self, key, hwnd, stop):
                super().tap(key, hwnd, stop)
                if key == 'TAB' and self.skinned and not self.second:
                    self.second = True
                    self.mob = self.player + 7
                    self.hp = 1
                    self.destination = self.dead_at = None
                    self.fought = self.skinned = self.looted = self.ignored_loot = False

            def frame(self, hwnd, screen):
                frame, geometry = super().frame(hwnd, screen)
                if self.second:
                    p = read_packet(frame)
                    frame = encoded(replace(p, token=456, target_level=4,
                                            known_skin=int(self.hp > 0),
                                            skin_token=456 if self.skinned else p.skin_token))
                return frame, geometry

        world, events = self.run_world('farm', TwoMobs, cycles=2)
        keys = [key for _, key, _ in world.calls]
        after_tab = keys[keys.index('TAB')+1:]
        self.assertEqual(after_tab[0], 'F')
        self.assertIn('5', after_tab)
        self.assertTrue(world.looted and world.skinned)
        self.assertTrue(any(e[0]=='auto_tick' and 'Ciclo 2 confirmado' in e[3].reason for e in events))

    def test_moving_mob_then_stationary_loot_retry_and_skin_in_one_cycle(self):
        self.check_world('cycle')

    def test_continuous_bear_uses_same_collection_and_only_then_selects_next(self):
        self.check_world('farm')


if __name__=='__main__':unittest.main()
