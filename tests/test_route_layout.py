"""06/12: aba do farm de couro no mesmo formato limpo da Pesca (4 passos + seções recolhidas)."""
import tkinter as tk
import unittest

from prototype.app import App
from prototype.farms import by_key


class RouteLayoutTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest('Display indisponível para Tk: '+str(exc))
        self.app = App(self.root, demo=True)
        self.app.ui.choose(by_key('couro'))
        self.panel = self.app.ui.route_panel
        self.root.update()

    def tearDown(self):
        if hasattr(self, 'root'):
            self.app.close()

    def test_rare_options_start_folded_and_open_with_a_click(self):
        for title in ('Vendedor, banco e correio', 'Rendimento por mob'):
            box, body, show = self.panel.folds[title]
            self.assertFalse(body.winfo_ismapped())
            show(True)
            self.root.update()
            self.assertTrue(body.winfo_ismapped())

    def test_page_is_much_shorter(self):
        canvas = self.app.ui.page_canvases['Farm']
        self.root.update()
        self.assertLess(canvas.bbox('all')[3], 1300)      # antes: ~1730 px de rolagem

    def test_all_settings_still_editable(self):
        for key in ('max_hours', 'level_above', 'flee_below', 'rest_below', 'rest_until', 'potion_key',
                    'potion_below', 'heal_key', 'food_key', 'sell_below'):
            self.assertIn(key, self.panel.vars)
        self.assertEqual(set(self.panel.service_buttons), {'vendor', 'mail', 'bank'})


if __name__ == '__main__':
    unittest.main()
