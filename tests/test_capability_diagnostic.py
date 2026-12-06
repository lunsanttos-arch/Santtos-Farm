from dataclasses import replace
import json
from pathlib import Path
import queue
import tempfile
from types import SimpleNamespace
import unittest

from prototype.app import App
from prototype.diagnostic import copy_diagnostic, save_diagnostic
from prototype.profiles import druid_bear, druid_starter, restore_druid
from prototype.selected_cycle import SelectedCyclePolicy
from prototype.telemetry import capability_errors, setup_errors, unavailable_capabilities
from tests.test_automatic import packet, visual


class CapabilityTests(unittest.TestCase):
    def test_each_missing_capability_has_a_specific_reason(self):
        for bit,name in ((8,'movimento'),(32,'bolsas'),(128,'combate'),(64,'Skinning')):
            with self.subTest(name=name):
                p=packet(caps=255-bit)
                self.assertEqual(unavailable_capabilities(p),[name])
                self.assertEqual(len(capability_errors(p)),1)
                self.assertIn(name.lower(),setup_errors(p)[0].lower())

    def test_cycle_does_not_report_skinning_when_not_required(self):
        p=packet(caps=255-64,skill=0)
        self.assertEqual(setup_errors(p,require_skin=False),[])

    def test_initial_transient_capability_loss_waits_without_action_then_recovers(self):
        policy=SelectedCyclePolicy(bear=True)
        d=policy.step(visual(0,energy=None),packet(attack_spell=0,caps=255-8))
        self.assertEqual(d.state,'AGUARDANDO ADDON')
        self.assertFalse(d.stop)
        self.assertIsNone(d.action)
        for n in range(1,6):
            d=policy.step(visual(n*.2,energy=None),packet(attack_spell=0))
        self.assertEqual(d.action,'interact')

    def test_persistent_capability_loss_is_blocked_without_any_key(self):
        policy=SelectedCyclePolicy(bear=True)
        for t in (0,1,5,15.1):
            d=policy.step(visual(t,energy=None),packet(attack_spell=0,caps=255-128))
            self.assertIsNone(d.action)
        self.assertTrue(d.stop)
        self.assertEqual(d.state,'VERIFICAÇÃO BLOQUEADA')
        self.assertIn('combate indisponível',d.reason)


class MigrationTests(unittest.TestCase):
    def test_legacy_starter_becomes_bear_and_keeps_key_five_and_calibrations(self):
        old=druid_starter({'class':'druid','keys':{'attack':'5'},'regions':{'health':{'saved':True},'energy':{'saved':True}}})
        new=restore_druid(old)
        self.assertEqual(new['combat_mode'],'bear')
        self.assertEqual(new['keys'],{'attack':'5'})
        self.assertEqual(new['regions'],old['regions'])
        self.assertNotIn('combat_profile_version',old)

    def test_explicit_starter_choice_is_preserved_on_next_launch(self):
        chosen=druid_starter(druid_bear())
        self.assertEqual(restore_druid(chosen)['combat_mode'],'starter')


class DiagnosticTests(unittest.TestCase):
    def test_copy_contains_exact_capability_and_profile_but_no_full_profile(self):
        with tempfile.TemporaryDirectory() as tmp:
            profile=druid_bear()
            profile['unrelated']='not diagnostic data'
            path=save_diagnostic(tmp,profile,packet(caps=255-8),visual(),state='VERIFICAÇÃO BLOQUEADA',reason='Movimento não confirmado',live=True)
            record=json.loads(path.read_text())
            self.assertEqual(record['unavailable'],['movimento'])
            self.assertEqual(record['profile']['combat_mode'],'bear')
            self.assertNotIn('unrelated',record['profile'])
            clipboard=[]
            app=SimpleNamespace(data=Path(tmp),root=SimpleNamespace(clipboard_clear=lambda:clipboard.clear(),clipboard_append=clipboard.append),
                reason=SimpleNamespace(configure=lambda **kw:None),notify=lambda m:self.fail(m))
            copy_diagnostic(app)
            self.assertEqual(json.loads(clipboard[0]),record)

    def test_missing_diagnostic_is_generated_and_copied(self):
        with tempfile.TemporaryDirectory() as tmp:
            clipboard=[]
            app=SimpleNamespace(data=Path(tmp),profile=druid_bear(),
                root=SimpleNamespace(clipboard_clear=clipboard.clear,clipboard_append=clipboard.append))
            copy_diagnostic(app)
            record=json.loads(clipboard[0])
            self.assertEqual(record['state'],'PREPARAÇÃO')
            self.assertIn('Falta calibrar',record['reason'])
            self.assertTrue((app.data/'diagnostico.json').exists())

    def test_live_failure_invalidates_old_approval_and_preserves_reason(self):
        from prototype.core import Decision
        class Label(dict):
            def configure(self,**kwargs):self.update(kwargs)
        app=App.__new__(App)
        app.windows_api=None;app.root=SimpleNamespace(after=lambda *a:None)
        app.profile=druid_bear();app.auto_checked='old';app.checked_profile='old'
        app.events=queue.Queue();app.state=Label(text='COMBATE');app.metrics=Label();app.reason=Label()
        app.ui=SimpleNamespace(on_packet=lambda p:None,refresh=lambda:None,is_verified=lambda:False)
        app.events.put(('auto_tick',visual(),packet(),Decision('VERIFICAÇÃO BLOQUEADA','Movimento não confirmado',stop=True),True,None))
        app.events.put(('finished',))
        app.pump()
        self.assertIsNone(app.auto_checked)
        self.assertEqual(app.state['text'],'VERIFICAÇÃO BLOQUEADA')
        self.assertEqual(app.reason['text'],'Movimento não confirmado')


if __name__=='__main__':unittest.main()
