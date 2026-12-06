"""0.7.0: executor real da rota, lendo imagens da faixa (3 linhas + navegação)."""
from dataclasses import asdict, replace
import json, logging, queue, tempfile, threading, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PIL import ImageDraw

from prototype.simulator import World, Mob, SimConfig
from prototype.navigation import Route
from prototype.nav_strip import to_values
from prototype.profiles import druid_bear
from prototype.routeui import run_grind, DEFAULT_ROUTE
from tests.test_strip_v2 import render


def frame_for(world):
    p = world.packet()
    p = replace(p, back_vk=p.back_vk+256*p.focus_set_vk+65536*p.focus_get_vk)
    image = render(p).crop((0, 0, 216, 24))
    draw = ImageDraw.Draw(image)
    halves = []
    for value in to_values(world.nav_packet()):
        halves.extend([value >> 12, value & 4095])
    for i, value in enumerate(halves):
        draw.rectangle((i*6, 18, i*6+5, 23), fill=(((value >> 8) & 15)*17, ((value >> 4) & 15)*17, (value & 15)*17))
    return image


class FakeWindows:
    KEYMAP = {'TAB': 'next', 'F': 'interact', 'S': 'back', 'G': 'last', '5': 'attack', '7': 'potion', '8': 'food', 'SPACE': 'jump'}

    def __init__(self, world):
        self.world, self.held, self.pressed = world, set(), []

    def emergency(self): return False
    def focused(self, hwnd): return True
    def geometry(self, hwnd): return [0, 0, 216, 24]
    def capture(self, hwnd, screen): return frame_for(self.world), [0, 0, 216, 24]
    def release(self):
        if 'W' in self.held: self.world.apply('fwd_up')
        self.held.clear()
    def key_down(self, key, hwnd, stop):
        self.pressed.append(('down', key)); self.held.add(key)
        self.world.apply('fwd_down')
    def key_up(self, key):
        self.pressed.append(('up', key)); self.held.discard(key)
        self.world.apply('fwd_up')
    def hold(self, key, seconds, hwnd, stop):
        self.pressed.append(('hold', key))
        self.world.apply(('turn_left:' if key == 'A' else 'turn_right:')+f'{seconds:.2f}')
    def tap(self, key, hwnd, stop):
        self.pressed.append(('tap', key))
        self.world.apply(self.KEYMAP[key])


class RouteEndToEndTests(unittest.TestCase):
    def test_runner_patrols_kills_loots_and_skins_from_screen_frames(self):
        world = World([Mob(1, pos=(32, 6)), Mob(2, pos=(62, 22))], SimConfig(tab_cone=1.2), target=0)
        api = FakeWindows(world)

        class FiniteEvent(threading.Event):
            def wait(self, timeout=None):
                world.tick(.15)
                if world.now > 90:
                    self.set()
                return self.is_set()

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            route = Route(name='teste', map_id=1411, waypoints=[(0, 0), (30, 0), (60, 0), (60, 30), (30, 30), (0, 30)],
                          safe=(-10, 0), axis=None)
            path = route.save(data)
            log = logging.getLogger('route-e2e'); log.disabled = True
            app = SimpleNamespace(data=data, events=queue.Queue(), stop_event=FiniteEvent(), log=log, windows_api=api)
            profile = druid_bear()
            profile.update(geometry=[0, 0, 216, 24], telemetry_box=[0, 0, 216, 18], route={**DEFAULT_ROUTE, 'food_key': '8'})
            profile['keys']['attack'] = '5'
            profile['automatic'] = {'cast_interval': 1.0}
            class Screen:
                def __enter__(self): return self
                def __exit__(self, *a): pass
            with patch.dict('sys.modules', {'mss': SimpleNamespace(mss=Screen)}), \
                    patch('prototype.routeui.time.monotonic', side_effect=lambda: world.now), \
                    patch('prototype.routeui.observe', side_effect=lambda f, p, d, t, *a: replace(world.observation(), timestamp=t)):
                run_grind(app, 1, profile, path)
            saved = Route.load(path)
            events = list(app.events.queue)
        ends = [e for e in events if e[0] == 'end']
        self.assertEqual(ends, [], ends)
        self.assertEqual({t for t, m in world.mobs.items() if m.skinned}, {1, 2})
        self.assertEqual(saved.axis, 0)                       # calibração gravada na rota
        self.assertIn(('down', 'W'), api.pressed)
        self.assertTrue(any(k == ('hold', 'A') for k in api.pressed))
        self.assertNotIn('W', api.held)                       # nada fica segurado no fim


if __name__ == '__main__':
    unittest.main()
