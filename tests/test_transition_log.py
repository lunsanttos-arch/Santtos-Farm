"""O executor real grava cada transição no log e no diagnóstico."""
from dataclasses import asdict
import json
import logging
import queue
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from prototype.automatic import AutoSettings
from prototype.autoui import run_automatic
from prototype.profiles import druid_bear
from tests.test_automatic import visual
from tests.test_follow_loot import MovingWorld


class Capture(logging.Handler):
    def __init__(self):
        super().__init__()
        self.lines = []

    def emit(self, record):
        self.lines.append(record.getMessage())


class LiveTransitionLogTests(unittest.TestCase):
    def test_transitions_reach_log_and_diagnostic(self):
        world = MovingWorld()
        handler = Capture()
        log = logging.getLogger('transition-test')
        log.addHandler(handler)
        log.setLevel(logging.INFO)
        log.propagate = False

        class FiniteEvent(threading.Event):
            def wait(self, timeout=None):
                if world.t > 35:
                    self.set()
                return self.is_set()

        with tempfile.TemporaryDirectory() as tmp:
            app = SimpleNamespace(data=Path(tmp), events=queue.Queue(), stop_event=FiniteEvent(), log=log)
            app.windows_api = SimpleNamespace(emergency=lambda: False, focused=lambda h: True, capture=world.frame,
                                              geometry=lambda h: [0, 0, 240, 20], tap=world.tap,
                                              cancel_movement=lambda *a: None, release=lambda: None)
            profile = druid_bear()
            profile['operation'] = 'cycle'
            profile['keys']['attack'] = '5'
            profile['geometry'] = [0, 0, 240, 20]
            profile['automatic'] = asdict(AutoSettings(cast_interval=1, maximum_session=60))

            class Screen:
                def __enter__(self): return self
                def __exit__(self, *args): pass

            with patch.dict('sys.modules', {'mss': SimpleNamespace(mss=Screen)}), \
                    patch('prototype.autoui.time.monotonic', side_effect=lambda: world.t), \
                    patch('prototype.autoui.observe', side_effect=lambda f, p, data, t, *a: visual(
                        t, energy=None, target_health=world.hp or None, hostile=world.hp > 0, combat=world.fought)):
                run_automatic(app, 123, profile, True)
            saved = json.loads((Path(tmp)/'diagnostico.json').read_text(encoding='utf-8'))

        entries = [json.loads(line) for line in handler.lines if line.startswith('{"event": "transition"')]
        states = [e['para'] for e in entries]
        for state in ('APROXIMAR', 'COMBATE', 'SAQUE', 'ESFOLAR', 'CONCLUÍDO'):
            self.assertIn(state, states)
        self.assertTrue(all('contexto' in e and 'motivo' in e for e in entries))
        self.assertEqual(saved['state'], 'CONCLUÍDO')
        self.assertEqual(saved['transicoes'][-1]['para'], 'CONCLUÍDO')
        self.assertLessEqual(len(saved['transicoes']), 40)


if __name__ == '__main__':
    unittest.main()
