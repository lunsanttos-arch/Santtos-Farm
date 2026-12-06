"""Loop completo com adaptadores de tela/teclado substituídos; nunca envia teclas."""
from dataclasses import asdict, replace
import logging
from pathlib import Path
import queue
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch
from prototype.autoui import run_automatic, load_stats
from prototype.automatic import AutoSettings
from tests.test_automatic import packet, visual, encoded


class FakeEvent(threading.Event):
    def __init__(self, limit=25):
        super().__init__()
        self.ticks = 0
        self.limit = limit

    def wait(self, timeout=None):
        self.ticks += 1
        if self.ticks >= self.limit:
            self.set()
        return self.is_set()


class AutomaticRunnerTests(unittest.TestCase):
    def run_it(self, live, *, bad=False, unknown=False, drop_focus=False, conflicting=False, one_shot=False):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        app = types.SimpleNamespace(data=Path(temp.name), stop_event=FakeEvent(), events=queue.Queue(),
                                    log=logging.getLogger('automatic_runner_test'),
                                    combat_signature=lambda profile: 'test')
        app.log.disabled = True  # As falhas esperadas são verificadas pela fila, sem traceback no console.
        calls = []
        count = [0]
        def focused(hwnd):
            return not (drop_focus and count[0]>10)
        def capture(hwnd, screen):
            count[0] += 1
            p = packet(heartbeat=count[0], known_skin=0 if unknown else 1, range_state=2)
            if bad:
                return encoded(p).resize((20,20)), [0,0,240,20]
            return encoded(p), [0,0,240,20]
        app.windows_api = types.SimpleNamespace(
            emergency=lambda:False, focused=focused, capture=capture,
            geometry=lambda hwnd:[0,0,240,20],
            tap=lambda key,hwnd,stop:calls.append(('key',key)),
            cancel_movement=lambda key,hwnd:calls.append(('cancel',key)),
            release=lambda:calls.append(('release',None)))
        profile = {'geometry':[0,0,240,20], 'keys':{'attack':'F' if conflicting else '1'},
                   'targeting':{'attack_neutral':True}, 'automatic':asdict(AutoSettings()), '_check_once':one_shot}
        class Screen:
            def __enter__(self): return self
            def __exit__(self,*args): pass
        clock = iter(i*.2 for i in range(1000))
        with patch.dict(sys.modules, {'mss':types.SimpleNamespace(mss=Screen)}), \
             patch('prototype.autoui.time.monotonic', side_effect=lambda:next(clock)), \
             patch('prototype.autoui.observe', side_effect=lambda frame,p,d,t,*args:visual(t)):
            run_automatic(app, 123, profile, live)
        return app, calls

    def test_diagnostic_never_sends_or_cancels_keys(self):
        app, calls = self.run_it(False)
        self.assertEqual(calls, [('release',None)])
        self.assertTrue(any(e[0]=='auto_tick' and e[-1] for e in app.events.queue))

    def test_one_shot_check_finishes_without_sending_keys(self):
        app,calls=self.run_it(False,one_shot=True)
        self.assertEqual(calls,[('release',None)])
        ticks=[event for event in app.events.queue if event[0]=='auto_tick']
        self.assertEqual(len(ticks),5)
        self.assertIsNotNone(ticks[-1][-1])
        self.assertTrue(app.stop_event.is_set())

    def test_live_uses_native_interact_back_and_attack(self):
        app, calls = self.run_it(True)
        self.assertIn(('key','F'), calls)
        self.assertIn(('key','S'), calls)
        self.assertIn(('key','1'), calls)
        self.assertIn(('cancel','S'), calls)
        self.assertEqual(calls[-1], ('release',None))

    def test_unknown_can_select_but_never_move_or_attack(self):
        app, calls = self.run_it(True,unknown=True)
        self.assertTrue(any(c==('key','TAB') for c in calls))
        self.assertTrue(all(c[1] in (None,'TAB') for c in calls))

    def test_loss_of_focus_cancels_previous_click_to_move(self):
        app, calls = self.run_it(True,drop_focus=True)
        self.assertIn(('cancel','S'),calls)
        self.assertTrue(app.stop_event.is_set())

    def test_bad_packet_never_sends_input(self):
        app,calls=self.run_it(True,bad=True)
        self.assertEqual(calls,[('release',None)])

    def test_conflicting_attack_binding_blocks_commands(self):
        app,calls=self.run_it(True,conflicting=True)
        self.assertEqual(calls,[('release',None)])

    def test_corrupt_stats_do_not_crash_or_reduce_initial_cost(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'stats.json'
            path.write_text('{')
            self.assertEqual(load_stats(path),{})
            path.write_text('{"3124":{"max_cost":0.5,"fights":2},"3099":{"max_cost":-1}}')
            self.assertEqual(load_stats(path),{'3124':{'max_cost':.5,'fights':2}})


if __name__=='__main__': unittest.main()
