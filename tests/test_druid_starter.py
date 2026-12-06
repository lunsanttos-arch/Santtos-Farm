from pathlib import Path
import tempfile
import unittest
from prototype.profiles import druid_starter,uses_mana
from prototype.core import DruidStarterPolicy,WarlockSettings
from prototype.vision import regions_for,observe
from prototype.app import App
from prototype.dashboard import Dashboard
from types import SimpleNamespace


class DruidTests(unittest.TestCase):
    def test_new_profile_does_not_require_cat_or_skinning_for_training(self):
        p=druid_starter()
        self.assertEqual(p['class'],'druid')
        self.assertEqual(p['combat_mode'],'starter')
        self.assertEqual(p['operation'],'cycle')
        self.assertTrue(uses_mana(p))
        self.assertNotIn('cat',regions_for(p))
        self.assertEqual(p['automatic']['maximum_session'],60)

    def test_previous_training_profile_migrates_to_complete_cycle(self):
        p=druid_starter({'class':'druid','operation':'starter','combat_mode':'starter'})
        self.assertEqual(p['operation'],'cycle')

    def test_complete_cycle_routes_through_loot_engine(self):
        actions=[]
        ui=Dashboard.__new__(Dashboard)
        ui.app=SimpleNamespace(profile={'operation':'cycle'},
            start=lambda live:self.fail('Teste somente de ataque chamado no ciclo completo'),
            auto_panel=SimpleNamespace(start=lambda live:actions.append(live)))
        ui.start_selected(False);ui.start_selected(True)
        self.assertEqual(actions,[False,True])

    def test_old_warlock_profile_migrates_without_mutating_input(self):
        old={'class':'warlock','keys':{'attack':'2'},'regions':{'energy':{'kind':'color'}},'operation':'farm'}
        p=druid_starter(old)
        self.assertEqual(old['class'],'warlock')
        self.assertEqual(p['operation'],'cycle')
        self.assertEqual(p['keys'],{'attack':'2'})
        self.assertIn('energy',p['regions'])

    def test_cat_energy_calibration_is_not_reused_as_mana(self):
        p=druid_starter({'class':'feral','regions':{'energy':{},'cat':{},'health':{}},'policy':{'minimum_energy':.45}})
        self.assertNotIn('energy',p['regions'])
        self.assertNotIn('cat',p['regions'])
        self.assertIn('health',p['regions'])
        WarlockSettings(**p['policy']).validate()

    def test_starter_policy_never_requests_shape_heal_or_pet(self):
        from prototype.core import Observation
        policy=DruidStarterPolicy()
        policy.reset(0)
        decisions=[]
        for tick in range(1,12):
            now=tick*.2
            decisions.append(policy.step(Observation(now,1,1,1,True,False,False),now))
        actions={d.action for d in decisions if d.action}
        self.assertEqual(actions,{'attack'})

    def test_starter_observes_mana_while_cat_indicator_is_absent(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=App.__new__(App)
            app.data=Path(tmp);app.profile=druid_starter()
            app.regions=regions_for(app.profile)
            app.capture_status=SimpleNamespace(configure=lambda **kw:None)
            app.update_regions=lambda:None
            App.prepare_demo(app)
            o=observe(app.snapshot,app.profile,app.data,0)
            self.assertTrue(o.valid)
            self.assertGreater(o.mana,.9)
            self.assertFalse(o.cat)

    def test_primary_training_does_not_need_telemetry_skinning(self):
        actions=[]
        ui=Dashboard.__new__(Dashboard)
        ui.app=SimpleNamespace(profile={'operation':'starter'},start=lambda live:actions.append(live),
                              auto_panel=SimpleNamespace(start=lambda live:self.fail('Farm chamado no treino')))
        ui.start_selected(False);ui.start_selected(True)
        self.assertEqual(actions,[False,True])

    def test_mana_failure_stops_training(self):
        from prototype.core import Observation
        p=DruidStarterPolicy();p.reset(0)
        d=p.step(Observation(.2,1,None,1,True,False,False,valid=False),.2)
        self.assertTrue(d.stop)
        self.assertIsNone(d.action)


if __name__=='__main__':unittest.main()
