"""Regressões: macro, barra vazia de fúria e sequência real de decisões/eventos."""
from dataclasses import asdict, replace
import logging
import json
from pathlib import Path
import queue
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from PIL import ImageDraw

from prototype.app import App
from prototype.automatic import AutoPolicy, AutoSettings
from prototype.autoui import run_automatic
from prototype.core import DruidBearPolicy, WarlockSettings
from prototype.profiles import druid_bear, druid_starter, is_bear
from prototype.selected_cycle import SelectedCyclePolicy
from prototype.vision import observe, regions_for, validate_profile
from tests.test_automatic import encoded, packet, visual


class BearProfileTests(unittest.TestCase):
    def test_conversion_preserves_keys_and_old_calibration_without_mutation(self):
        old=druid_starter({'class':'druid','keys':{'attack':'2'},'regions':{'energy':{'old':'mana'}}})
        new=druid_bear(old)
        self.assertTrue(is_bear(new))
        self.assertEqual(old['combat_mode'],'starter')
        self.assertEqual(new['keys'],{'attack':'2'})
        self.assertEqual(new['regions'],old['regions'])
        self.assertEqual(new['automatic']['cast_interval'],1)
        self.assertNotIn('energy',regions_for(new))
        self.assertEqual(len(regions_for(new)),4)

    def test_old_resource_region_is_not_read_or_required_in_bear(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=App.__new__(App)
            app.data=Path(tmp);app.profile=druid_bear()
            app.regions=regions_for(app.profile)
            app.capture_status=SimpleNamespace(configure=lambda **kw:None)
            app.update_regions=lambda:None
            App.prepare_demo(app)
            # Mesmo uma região antiga inválida não pode virar leitura de mana/fúria.
            app.profile['regions']['energy']={'box':[-100,-100,-50,-50],'kind':'broken'}
            validate_profile(app.profile,app.data)
            ImageDraw.Draw(app.snapshot).rectangle([40,85,270,98],fill='red')
            obs=observe(app.snapshot,app.profile,app.data,0)
            self.assertTrue(obs.valid)
            self.assertIsNone(obs.energy)
            self.assertIsNone(obs.mana)
            self.assertEqual(obs.health,1)


class BearCombatTests(unittest.TestCase):
    def test_zero_or_unread_rage_never_waits_for_mana(self):
        for resource in (0,None):
            with self.subTest(resource=resource):
                policy=DruidBearPolicy(WarlockSettings(cast_interval=1))
                policy.reset(0)
                decisions=[policy.step(visual(i*.2,energy=resource),i*.2) for i in range(1,10)]
                self.assertIn('attack',[d.action for d in decisions])
                self.assertFalse(any(d.stop or d.state=='RECUPERANDO' for d in decisions))

    def test_low_health_still_recovers_and_critical_stops(self):
        policy=DruidBearPolicy();policy.reset(0)
        for i in range(1,6):d=policy.step(visual(i*.2,health=.7,energy=None),i*.2)
        self.assertEqual(d.state,'RECUPERANDO')
        self.assertIsNone(d.action)
        self.assertTrue(policy.step(visual(1.2,health=.2,energy=None),1.2).stop)

    def test_bear_approaches_before_macro_and_ignores_spell_bar_change(self):
        policy=SelectedCyclePolicy(AutoSettings(cast_interval=1),bear=True)
        actions=[]
        for n in range(1,22):
            d=policy.step(visual(n*.2,energy=None),packet(attack_spell=0 if n<9 else 123))
            if d.action:actions.append(d.action)
            self.assertFalse(d.stop,d.reason)
        self.assertEqual(actions[:4],['interact','interact','back','attack'])

    def test_bear_approach_timeout_releases_without_macro(self):
        policy=SelectedCyclePolicy(bear=True)
        for n in range(1,6):d=policy.step(visual(n*.2,energy=None),packet(attack_spell=0))
        self.assertEqual(d.action,'interact')
        d=policy.step(visual(14,energy=None),packet(attack_spell=0,flags=3|64))
        self.assertTrue(d.stop)
        self.assertIsNone(d.action)

    def test_caster_still_blocks_empty_attack_slot(self):
        d=SelectedCyclePolicy().step(visual(),packet(attack_spell=0))
        self.assertTrue(d.stop)
        self.assertIn('slot 1',d.reason)

    def test_already_dead_bear_starts_at_loot_without_approach_to_live_target(self):
        policy=SelectedCyclePolicy(bear=True)
        for n in range(1,6):
            d=policy.step(visual(n*.2,energy=None,target_health=None,hostile=False),packet(flags=7,attack_spell=0))
        self.assertEqual(d.action,'back')
        self.assertIsNotNone(policy.corpse)

    def test_continuous_bear_approaches_and_attacks_without_resource(self):
        policy=AutoPolicy(AutoSettings(cast_interval=1),bear=True)
        actions=[]
        for n in range(1,25):
            d=policy.step(visual(n*.2,energy=None),packet(attack_spell=0))
            if d.action:actions.append(d.action)
            self.assertFalse(d.stop,d.reason)
        self.assertEqual(actions[:4],['interact','interact','back','attack'])


class BearRunnerTests(unittest.TestCase):
    def run_loop(self, *, live=False, full_bags=False, green=False, complete=False, conflict=False, unknown=False, bad_health=False, missing_movement=False):
        calls=[];count=[0];events=queue.Queue()
        class FiniteEvent(threading.Event):
            def wait(self,timeout=None):
                if count[0]>=100:self.set()
                return self.is_set()
        def capture(hwnd,screen):
            count[0]+=1;n=count[0]
            changes=dict(heartbeat=n,attack_spell=0,free_bags=0 if full_bags else 10,
                         flags=3,caps=511-8 if missing_movement else 511,known_skin=0 if unknown else 1)
            if complete:
                if n>=30:changes['flags']=7|512
                if n>=40:changes.update(loot_seq=1,bag_seq=1)
                if n>=53:changes.update(loot_seq=2,bag_seq=2,skin_seq=1,skin_npc=3124,skin_token=123,
                                       flags=0,npc_id=0,token=0)
            return encoded(packet(**changes)),[0,0,240,20]
        with tempfile.TemporaryDirectory() as tmp:
            app=SimpleNamespace(data=Path(tmp),events=events,stop_event=FiniteEvent(),
                                log=logging.getLogger('bear-runner'),combat_signature=lambda p:'bear-test')
            app.log.disabled=True
            app.windows_api=SimpleNamespace(emergency=lambda:False,focused=lambda hwnd:True,capture=capture,
                geometry=lambda hwnd:[0,0,240,20],tap=lambda key,hwnd,stop:calls.append(key),
                cancel_movement=lambda key,hwnd:calls.append('cancel:'+key),release=lambda:calls.append('release'))
            class Screen:
                def __enter__(self):return self
                def __exit__(self,*args):pass
            clock=iter(i*.2 for i in range(1000))
            profile=druid_bear()
            profile.update(geometry=[0,0,240,20],automatic=asdict(AutoSettings(cast_interval=1)),_check_once=True)
            profile['keys']['attack']='F' if conflict else '1'
            if unknown:profile['operation']='farm'
            with patch.dict('sys.modules',{'mss':SimpleNamespace(mss=Screen)}), \
                 patch('prototype.autoui.time.monotonic',side_effect=lambda:next(clock)), \
                 patch('prototype.autoui.observe',side_effect=lambda f,p,data,t,*a:visual(t,energy=None,
                       health=None if bad_health else 1,valid=not bad_health,
                       target_health=None if complete and count[0]>=30 else 1,
                       hostile=not green and not(complete and count[0]>=30))):
                run_automatic(app,123,profile,live)
            diagnostic=app.data/'diagnostico.json'
            self.last_diagnostic=json.loads(diagnostic.read_text()) if diagnostic.exists() else None
            return calls,list(events.queue)

    def test_missing_movement_is_named_and_saved_without_command_or_approval(self):
        calls,events=self.run_loop(missing_movement=True)
        self.assertEqual(calls,['release'])
        self.assertFalse(any(e[-1] for e in events if e[0]=='auto_tick'))
        self.assertEqual(self.last_diagnostic['unavailable'],['movimento'])
        self.assertIn('Movimento não confirmado',self.last_diagnostic['reason'])
        self.assertEqual(self.last_diagnostic['packet']['caps'],511-8)

    def test_full_cycle_macro_loot_skin_with_no_resource_or_spell_id(self):
        calls,events=self.run_loop(live=True,complete=True)
        self.assertEqual(calls[:4],['F','F','S','1'])
        self.assertEqual(calls.count('F'),4) # Aproximação + atualização, saque e esfola.
        self.assertEqual(calls[-2:],['cancel:S','release'])
        decisions=[e[3] for e in events if e[0]=='auto_tick']
        self.assertTrue(any(d.state=='CONCLUÍDO' and d.stop for d in decisions))
        self.assertFalse(any(d.stop and d.state!='CONCLUÍDO' for d in decisions))

    def test_bear_verification_accepts_macro_without_sending_keys(self):
        calls,events=self.run_loop()
        self.assertEqual(calls,['release'])
        ticks=[e for e in events if e[0]=='auto_tick']
        self.assertEqual(len(ticks),5)
        self.assertTrue(ticks[-1][-1])

    def test_full_bags_green_unknown_or_bad_health_never_verify(self):
        for kwargs in ({'full_bags':True},{'green':True},{'unknown':True},{'bad_health':True}):
            with self.subTest(**kwargs):
                calls,events=self.run_loop(**kwargs)
                self.assertEqual(calls,['release'])
                ticks=[e for e in events if e[0]=='auto_tick']
                self.assertTrue(ticks)
                self.assertFalse(any(e[-1] for e in ticks))
                self.assertEqual(ticks[-1][3].state,'VERIFICAÇÃO BLOQUEADA')

    def test_conflicting_macro_key_never_sends_input(self):
        calls,events=self.run_loop(live=True,conflict=True)
        self.assertEqual(calls,['release'])
        self.assertTrue(any(e[0]=='end' and 'diferente' in e[1] for e in events))


if __name__=='__main__':unittest.main()
