"""07/12: o farm só para no F8; se o WoW sair da frente, ele volta sozinho."""
import unittest
from prototype.focus import FocusKeeper


class Log:
    def __init__(self): self.lines = []
    def info(self, text): self.lines.append(text)
    def exception(self, text): self.lines.append(text)


class Api:
    def __init__(self):
        self.front = 'wow'          # 'wow', 'outro' ou 'app'
        self.activations = 0
        self.alive = True
        self.refuse = False
    def focused(self, hwnd): return self.front == 'wow'
    def is_window(self, hwnd): return self.alive
    def foreground_title(self): return {'wow': 'World of Warcraft', 'outro': 'Discord', 'app': 'SanTTos Farm'}[self.front]
    def foreground_is_own(self): return self.front == 'app'
    def activate(self, hwnd):
        self.activations += 1
        if not self.refuse:
            self.front = 'wow'
        return self.front == 'wow'


class App:
    def __init__(self):
        self.windows_api, self.log = Api(), Log()


class Clock:
    def __init__(self): self.t = 0.0
    def __call__(self): return self.t


class FocusKeeperTests(unittest.TestCase):
    def setUp(self):
        self.app, self.clock = App(), Clock()
        self.keeper = FocusKeeper(self.app, 1, clock=self.clock)
        self.lost = 0

    def on_lost(self):
        self.lost += 1

    def test_wow_in_front_just_goes_on(self):
        self.assertTrue(self.keeper.ensure(self.on_lost))
        self.assertEqual(self.app.windows_api.activations, 0)

    def test_other_window_in_front_brings_wow_back_without_stopping(self):
        self.app.windows_api.front = 'outro'
        self.assertTrue(self.keeper.ensure(self.on_lost))
        self.assertEqual(self.lost, 1)                     # soltou as teclas antes
        self.assertEqual(self.app.windows_api.activations, 1)
        self.assertTrue(any('Discord' in line for line in self.app.log.lines))
        self.assertTrue(any('focus_back' in line for line in self.app.log.lines))

    def test_keeps_trying_every_second_when_windows_refuses(self):
        api = self.app.windows_api
        api.front, api.refuse = 'outro', True
        self.assertFalse(self.keeper.ensure(self.on_lost))
        self.clock.t = .5
        self.assertFalse(self.keeper.ensure(self.on_lost))
        self.assertEqual(api.activations, 1)               # não martela o Windows
        self.clock.t = 1.1
        self.keeper.ensure(self.on_lost)
        self.assertEqual(api.activations, 2)
        self.assertEqual(self.lost, 1)                     # uma perda só
        api.refuse = False
        self.clock.t = 2.2
        self.assertTrue(self.keeper.ensure(self.on_lost))

    def test_own_app_gets_time_to_click_stop(self):
        api = self.app.windows_api
        api.front = 'app'
        self.assertFalse(self.keeper.ensure(self.on_lost))
        self.clock.t = 9
        self.assertFalse(self.keeper.ensure(self.on_lost))
        self.assertEqual(api.activations, 0)
        self.clock.t = 10.5                                # largou o app aberto: o WoW volta
        self.assertTrue(self.keeper.ensure(self.on_lost))

    def test_closed_wow_still_stops(self):
        api = self.app.windows_api
        api.front, api.alive = 'outro', False
        with self.assertRaises(RuntimeError):
            self.keeper.ensure(self.on_lost)


if __name__ == '__main__':
    unittest.main()
