"""Fluxo da janela única e importação; os testes Tk exigem um display real/virtual."""
import ast
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import tkinter as tk
import unittest
from unittest.mock import patch
from prototype.app import App
from prototype.dashboard import Dashboard
from prototype.automatic import AutoSettings
from prototype.vision import regions_for


class Label:
    def __init__(self): self.options={}
    def configure(self,**values): self.options.update(values)


class WorkflowTests(unittest.TestCase):
    def ui(self, *, calibrated=True, verified=False):
        actions=[]
        ui=Dashboard.__new__(Dashboard)
        ui.calibrated=lambda:calibrated
        ui.is_verified=lambda:verified
        ui.show=lambda name:actions.append(('page',name))
        ui.app=SimpleNamespace(busy=lambda:False,window_list=[(1,'WoW')],reason=Label(),
                               auto_panel=SimpleNamespace(start=lambda live:actions.append(('start',live))))
        return ui,actions

    def test_primary_guides_missing_calibration_in_same_window(self):
        ui,actions=self.ui(calibrated=False)
        ui.primary_action()
        self.assertEqual(actions,[('page','Preparar')])
        self.assertIn('regiões exibidas',ui.app.reason.options['text'])

    def test_primary_checks_before_starting(self):
        ui,actions=self.ui(verified=False)
        ui.primary_action()
        self.assertEqual(actions,[('start',False)])

    def test_primary_starts_after_verified(self):
        ui,actions=self.ui(verified=True)
        ui.primary_action()
        self.assertEqual(actions,[('start',True)])

    def test_primary_does_not_start_duplicate_session(self):
        ui,actions=self.ui()
        ui.app.busy=lambda:True
        ui.primary_action()
        self.assertEqual(actions,[])

    def test_ui_modules_do_not_construct_secondary_windows(self):
        root=Path(__file__).resolve().parents[1]/'prototype'
        for name in ('app.py','autoui.py','dashboard.py'):
            tree=ast.parse((root/name).read_text(encoding='utf-8'))
            calls=[node for node in ast.walk(tree) if isinstance(node,ast.Call)
                   and isinstance(node.func,ast.Attribute) and node.func.attr=='Toplevel']
            self.assertEqual(calls,[],name)

    def test_editing_options_requires_new_check(self):
        ui=Dashboard.__new__(Dashboard)
        ui.app=SimpleNamespace(auto_checked='old')
        calls=[]
        ui.refresh=lambda:calls.append('refresh')
        ui.settings_changed()
        self.assertIsNone(ui.app.auto_checked)
        self.assertEqual(calls,['refresh'])

    def test_import_recovers_calibrations_and_preserves_previous_profile(self, bear=False):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            source=root/'old'; source.mkdir()
            target=root/'new'; target.mkdir()
            demo=App.__new__(App)
            demo.profile={'class':'warlock','regions':{},'keys':{'attack':'2'}}
            demo.data=source
            demo.regions=regions_for(demo.profile)
            demo.capture_status=Label()
            demo.update_regions=lambda:None
            App.prepare_demo(demo)
            demo.profile['skinning']={'markers':{}}  # Piloto antigo incompleto.
            source_profile=source/'profile.json'
            source_profile.write_text(json.dumps(demo.profile),encoding='utf-8')
            tcl=tk.Tcl()
            app=App.__new__(App)
            app.root=None; app.data=target; app.profile_path=target/'profile.json'
            app.profile_path.write_text('{"old":true}')
            (target/'combat.png').write_bytes(b'OLD TEMPLATE')
            app.profile={'class':'druid','combat_mode':'bear'} if bear else {'old':True}
            app.reason=Label(); app.busy=lambda:False
            app.notify=lambda text:self.fail(text)
            app.keys={'attack':tk.StringVar(master=tcl,value='1')}
            app.attack_neutral=tk.BooleanVar(master=tcl,value=True)
            app.cast_interval=tk.StringVar(master=tcl,value='3')
            app.ui=SimpleNamespace(values={name:(tk.StringVar(master=tcl),mul) for name,mul in
                [('reserve',100),('initial_cost',100),('margin',100),('maximum_session',1/60)]},show=lambda _:None)
            app.update_regions=lambda:None
            with patch('tkinter.filedialog.askopenfilename',return_value=str(source_profile)):
                app.import_profile()
            self.assertEqual(app.keys['attack'].get(),'2')
            self.assertEqual(app.profile['regions'],demo.profile['regions'])
            if bear:
                self.assertEqual(app.profile['combat_mode'],'bear')
                self.assertNotIn('energy',app.regions)
            self.assertNotIn('skinning',app.profile)
            self.assertIsNone(app.auto_checked)
            self.assertIsNone(app.snapshot)
            self.assertTrue((target/'combat.png').is_file())
            self.assertNotEqual((target/'combat.png').read_bytes(),b'OLD TEMPLATE')
            backups=list(target.glob('backup-before-import-*'))
            self.assertEqual(len(backups),1)
            self.assertEqual((backups[0]/'combat.png').read_bytes(),b'OLD TEMPLATE')
            self.assertEqual(json.loads((backups[0]/'profile.json').read_text()),{'old':True})

    def test_import_into_bear_keeps_previous_bars_and_converts_combat_mode(self):
        self.test_import_recovers_calibrations_and_preserves_previous_profile(bear=True)


class TkDashboardTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root=tk.Tk()
        except tk.TclError as exc:
            self.skipTest('Display indisponível para Tk: '+str(exc))
        self.app=App(self.root,demo=True)
        self.root.update()

    def tearDown(self):
        if hasattr(self,'root'):
            self.app.close()

    def test_navigation_and_calibration_use_one_toplevel(self):
        self.app.open_automatic()
        self.app.open_skinning()
        self.app.ui.show('Preparar')
        self.app.pick('health')
        self.root.update()
        all_widgets=[]
        def walk(widget):
            for child in widget.winfo_children():
                all_widgets.append(child);walk(child)
        walk(self.root)
        self.assertFalse(any(isinstance(widget,tk.Toplevel) for widget in all_widgets))
        self.assertIsNotNone(self.app.ui.picker)
        self.app.ui.cancel_picker()
        self.assertIsNone(self.app.ui.picker)

    def test_stop_remains_visible_on_every_page(self):
        for page in ('Farm','Preparar','Avançado'):
            self.app.ui.show(page); self.root.update()
            button=self.app.ui.stop_button
            self.assertTrue(button.winfo_ismapped())
            self.assertGreaterEqual(button.winfo_rooty(),self.root.winfo_rooty())
            self.assertLess(button.winfo_rooty()+button.winfo_height(),self.root.winfo_rooty()+self.root.winfo_height())

    def test_diagnostic_is_selectable_inside_same_window_and_preserves_error(self):
        from prototype.diagnostic import copy_diagnostic
        self.app.notify('Erro de preparação para diagnóstico')
        text=copy_diagnostic(self.app)
        self.root.update()
        self.assertIn('Erro de preparação',self.app.ui.diagnostic_text.get('1.0','end'))
        self.assertEqual(self.app.ui.diagnostic_text['state'],'disabled')
        self.assertEqual(self.root.clipboard_get(),text)
        self.assertEqual(self.app.reason['text'],'Erro de preparação para diagnóstico')
        self.app.ui.cancel_picker()
        self.assertIsNone(self.app.ui.picker)


if __name__=='__main__': unittest.main()
