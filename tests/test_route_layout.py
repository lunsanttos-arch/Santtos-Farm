"""Aba do farm de couro: 06/12 formato limpo; 26/12 Iniciar rota em cima, Nova rota recolhida."""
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

    def test_new_route_recording_is_hidden_until_clicked(self):
        """26/12: Iniciar rota em cima; Preparar e Nova rota embaixo; a gravação só abre em Nova rota."""
        self.assertIn('Iniciar rota', self.panel.start_button.cget('text'))
        self.assertFalse(self.panel.new_box.winfo_ismapped())
        self.panel.toggle_new_route()
        self.root.update()
        self.assertTrue(self.panel.new_box.winfo_ismapped())
        self.assertTrue(self.panel.rec_button.winfo_ismapped())

    def test_page_is_much_shorter(self):
        canvas = self.app.ui.page_canvases['Farm']
        self.root.update()
        self.assertLess(canvas.bbox('all')[3], 1300)      # antes: ~1730 px de rolagem

    def test_all_settings_still_editable(self):
        for key in ('max_hours', 'level_above', 'flee_below', 'rest_below', 'rest_until', 'potion_key',
                    'potion_below', 'heal_key', 'food_key', 'sell_below', 'mana_potion_key', 'mana_potion_below'):
            self.assertIn(key, self.panel.vars)
        self.assertEqual(set(self.panel.service_buttons), {'vendor', 'mail', 'bank'})


if __name__ == '__main__':
    unittest.main()
