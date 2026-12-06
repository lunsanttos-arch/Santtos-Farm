import json
import logging
from pathlib import Path
import queue
import tempfile
import threading
from types import SimpleNamespace
from tkinter import TclError
import unittest
from unittest.mock import patch

from prototype.app import App
from prototype.autoui import AutoPanel, run_automatic
from prototype.diagnostic import capture_diagnostic, copy_diagnostic
from prototype.profiles import druid_bear
from prototype.vision import regions_for


class Label(dict):
    def configure(self,**kwargs):self.update(kwargs)


class Value:
    def __init__(self,value):self.value=str(value)
    def get(self):return self.value
    def set(self,value):self.value=str(value)


class PreparationDiagnosticTests(unittest.TestCase):
    def make_app(self,directory):
        app=App.__new__(App)
        app.data=Path(directory);app.profile_path=app.data/'profile.json'
        app.profile=druid_bear();app.regions=regions_for(app.profile)
        app.state=Label(text='PARADO');app.reason=Label(text='Erro original');app.capture_status=Label()
        app.update_regions=lambda:None
        App.prepare_demo(app)
        app.keys={'attack':Value(5)};app.cast_interval=Value(1);app.minimum_mana=Value(15)
        app.attack_neutral=Value(True);app.attack_neutral.get=lambda:True
        app.auto_checked=None;app.checked_profile=None;app.busy=lambda:False
        app.selected_window=lambda:123
        app.ui=SimpleNamespace(values={name:(Value(value),multiplier) for name,value,multiplier in
            [('reserve',25,100),('initial_cost',30,100),('margin',10,100),('maximum_session',1,1/60)]},
            show=lambda name:None,refresh=lambda:None,show_diagnostic=lambda text:app.shown.append(text),
            diagnostic_status=Label())
        app.clipboard=[];app.shown=[];app.countdowns=[]
        app.root=SimpleNamespace(clipboard_clear=app.clipboard.clear,clipboard_append=app.clipboard.append)
        app.countdown=lambda cb,**kw:app.countdowns.append(cb)
        app.windows_api=SimpleNamespace(focused=lambda hwnd:False,emergency=lambda:False,release=lambda:None)
        app.generation=0;app.pending=False;app.worker=None
        app.events=queue.Queue();app.stop_event=threading.Event()
        app.log=logging.getLogger('test-preparation');app.log.disabled=True
        return app

    def test_missing_template_stops_before_countdown_but_copies_actual_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=self.make_app(tmp)
            (app.data/'combat.png').unlink()
            AutoPanel(app).start(False)
            self.assertEqual(app.countdowns,[])
            original=app.reason['text']
            self.assertIn('combat.png',original)
            self.assertEqual(app.diagnostic_record['stage'],'preparação')
            self.assertIsNone(app.diagnostic_record['packet'])
            copied=copy_diagnostic(app)
            self.assertEqual(json.loads(copied)['reason'],original)
            self.assertEqual(app.reason['text'],original)
            self.assertEqual(app.shown,[copied])
            self.assertEqual(app.clipboard,[copied])

    def test_bad_session_value_is_recorded_before_any_game_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=self.make_app(tmp)
            app.ui.values['maximum_session'][0].set('abc')
            AutoPanel(app).start(False)
            self.assertEqual(app.countdowns,[])
            self.assertIn('abc',app.diagnostic_record['reason'])
            self.assertIsNone(app.diagnostic_record['packet'])
            self.assertTrue((app.data/'diagnostico.json').exists())

    def test_focus_error_at_end_of_countdown_still_generates_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=self.make_app(tmp)
            AutoPanel(app).start(False)
            self.assertEqual(len(app.countdowns),1)
            App.countdown(app,app.countdowns[0],seconds=0)
            self.assertEqual(app.state['text'],'PARADO')
            self.assertIn('Volte ao jogo',app.diagnostic_record['reason'])
            self.assertIsNone(app.worker)
            self.assertIn('Volte ao jogo',copy_diagnostic(app))

    def test_policy_constructor_failure_is_reported_and_releases_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=self.make_app(tmp);calls=[]
            app.profile['automatic']['cast_interval']=12
            app.windows_api.release=lambda:calls.append('release')
            run_automatic(app,123,app.profile,True)
            self.assertEqual(calls,['release'])
            self.assertTrue(app.stop_event.is_set())
            self.assertEqual(app.diagnostic_record['stage'],'inicialização')
            events=list(app.events.queue)
            self.assertEqual([e[0] for e in events],['end','finished'])

    def test_disk_write_failure_keeps_copyable_record_in_memory(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=self.make_app(tmp)
            with patch('prototype.diagnostic.write_diagnostic',side_effect=OSError('sem acesso')):
                capture_diagnostic(app,state='ATENÇÃO',reason='Erro que precisa ser preservado')
            self.assertFalse((app.data/'diagnostico.json').exists())
            self.assertIn('Erro que precisa ser preservado',copy_diagnostic(app))
            self.assertTrue(app.clipboard)

    def test_clipboard_failure_leaves_visible_text_and_original_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            app=self.make_app(tmp)
            app.notify('Falha anterior ao iniciar o jogo')
            def locked():raise TclError('clipboard ocupado')
            app.root.clipboard_clear=locked
            text=copy_diagnostic(app)
            self.assertEqual(app.shown,[text])
            self.assertEqual(app.reason['text'],'Falha anterior ao iniciar o jogo')
            self.assertIn('Salvar texto',app.ui.diagnostic_status['text'])
            self.assertIn('clipboard ocupado',app.ui.diagnostic_status['text'])


if __name__=='__main__':unittest.main()
