"""26/12: "não consigo gravar outra rota com mercado e correio".

Tentar gravar o vendedor longe da rota escolhida deixava o gravador do vendedor ativo; o
"Salvar rota" seguinte salvava uma cópia da rota escolhida com o nome novo (rota-2 = rota-1).
"""
import json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from prototype import routeui
from prototype.navigation import Route, RouteRecorder, VendorRecorder


class Var:
    def __init__(self, v): self.v = v
    def get(self): return self.v
    def set(self, v): self.v = v


def panel(data):
    notes = []
    app = SimpleNamespace(data=data, notify=notes.append, reason=SimpleNamespace(configure=lambda **k: None))
    p = routeui.RoutePanel.__new__(routeui.RoutePanel)
    p.app, p.recording, p.last_nav, p.status_text = app, False, None, ''
    p.name, p.vars = Var('rota-2'), {'route': Var('rota-1')}
    p.recorder = RouteRecorder('rota-2')
    p.refresh_routes = lambda: None
    return p, notes


def old_route(data):
    r = Route(name='rota-1', map_id=1413, waypoints=[(i*10.0, 0.0) for i in range(12)], safe=(0.0, 0.0),
              vendor=(50.0, 50.0), vendor_path=[(10.0, 10.0), (30.0, 30.0)])
    r.save(data)
    return r


class ServiceRecordingTests(unittest.TestCase):
    def test_save_after_failed_vendor_start_does_not_copy_the_chosen_route(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            old_route(data)
            p, notes = panel(data)
            p.recorder = VendorRecorder(Route.load(data/'rotas'/'rota-1.json'), kind='vendor')
            with self.assertRaises(ValueError) as e:
                p.recorder.add((4000.0, 4000.0))
            self.assertIn('longe da rota "rota-1"', str(e.exception))
            p.recorder = RouteRecorder('rota-2')       # o que o record_loop faz agora
            p.save_route()
            self.assertFalse((data/'rotas'/'rota-2.json').exists())
            self.assertIn('Nenhuma rota nova gravada', notes[-1])

    def test_new_route_saves_and_tells_to_record_vendor_and_mail(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            p, notes = panel(data)
            for i in range(12):
                p.recorder.add((1000.0+i*10, 500.0), 1440)
            p.recorder.mark_safe((1000.0, 500.0))
            p.save_route()
            saved = json.loads((data/'rotas'/'rota-2.json').read_text())
            self.assertEqual(saved['map_id'], 1440)
            self.assertEqual(p.vars['route'].get(), 'rota-2')
            self.assertIn('grave o caminho até o vendedor e o correio', p.status_text)

    def test_mark_safe_while_recording_a_service_does_not_crash(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d)
            old_route(data)
            p, notes = panel(data)
            p.recorder = VendorRecorder(Route.load(data/'rotas'/'rota-1.json'), kind='mail')
            p.last_nav = SimpleNamespace(x=1.0, y=1.0)
            p.mark_safe()
            self.assertIn('Gravar', notes[-1])
