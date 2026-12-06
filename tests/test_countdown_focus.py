"""0.6.12: a contagem traz o WoW para a frente e espera o foco em vez de falhar."""
import unittest
from types import SimpleNamespace
from prototype.app import App


class Label(dict):
    def configure(self, **kwargs): self.update(kwargs)


def make_app(focus_after):
    app = App.__new__(App)
    app.demo = False
    app.generation = 0
    app.pending = False
    app.state, app.reason = Label(text='PARADO'), Label(text='')
    app.log = SimpleNamespace(exception=lambda *a: None)
    app.ui = SimpleNamespace(refresh=lambda: None)
    app.notified = []
    app.notify = lambda text: app.notified.append(text)
    app.stop = lambda: None
    clock = {'t': 0.0}
    queue = []
    app.root = SimpleNamespace(after=lambda ms, fn: queue.append((clock['t']+ms/1000, fn)))
    state = {'activations': 0}
    def activate(hwnd):
        state['activations'] += 1
        return focused(hwnd)
    def focused(hwnd):
        return focus_after is not None and clock['t'] >= focus_after
    app.windows_api = SimpleNamespace(activate=activate, focused=focused, emergency=lambda: False)
    def drain():
        while queue:
            queue.sort(key=lambda item: item[0])
            when, fn = queue.pop(0)
            clock['t'] = when
            fn()
    return app, state, drain, clock


class CountdownFocusTests(unittest.TestCase):
    def run_case(self, focus_after):
        app, state, drain, clock = make_app(focus_after)
        called = []
        app.countdown(lambda: called.append(clock['t']), 5, hwnd=123)
        drain()
        return app, state, called

    def test_brings_wow_forward_at_click_and_starts_on_time(self):
        app, state, called = self.run_case(0.0)
        self.assertEqual(called, [5.0])
        self.assertGreaterEqual(state['activations'], 1)
        self.assertIn('trazido para a frente', app.reason['text'])

    def test_waits_for_focus_after_countdown_instead_of_failing(self):
        app, state, called = self.run_case(9.0)
        self.assertEqual(len(called), 1)
        self.assertGreaterEqual(called[0], 9.0)
        self.assertEqual(app.notified, [])

    def test_gives_up_with_clear_message_after_15_seconds(self):
        app, state, called = self.run_case(None)
        self.assertEqual(called, [])
        self.assertIn('não ficou em primeiro plano', app.notified[-1])
        self.assertFalse(app.pending)


if __name__ == '__main__':
    unittest.main()


class StaleWindowTests(unittest.TestCase):
    def test_reopened_wow_is_found_again(self):
        app = App.__new__(App)
        app.demo = False
        app.window_list = [(111, 'World of Warcraft')]
        class Choice:
            def __init__(self): self.index = 0; self.values = None
            def current(self, i=None):
                if i is not None: self.index = i
                return self.index
            def __setitem__(self, k, v): self.values = v
            def set(self, v): pass
        app.window_choice = Choice()
        app.windows_api = SimpleNamespace(is_window=lambda h: h == 222, windows=lambda: [(222, 'World of Warcraft')])
        self.assertEqual(app.selected_window(), 222)
        self.assertEqual(app.window_list, [(222, 'World of Warcraft')])

    def test_valid_window_is_kept(self):
        app = App.__new__(App)
        app.demo = False
        app.window_list = [(111, 'World of Warcraft')]
        app.window_choice = SimpleNamespace(current=lambda: 0)
        app.windows_api = SimpleNamespace(is_window=lambda h: True)
        self.assertEqual(app.selected_window(), 111)
