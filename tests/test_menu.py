"""Menu de entrada (0.9.0): o app abre na escolha do farm."""
import json
import tkinter as tk
import unittest
from unittest.mock import patch

from prototype.app import App
from prototype.farms import FARMS, COMING, by_key, farm_for_tab


class FarmListTests(unittest.TestCase):
    def test_every_tab_belongs_to_one_farm(self):
        tabs = [tab for farm in FARMS for tab in farm.tabs+farm.pages]
        self.assertEqual(len(tabs), len(set(tabs)))
        for farm in FARMS:
            self.assertIn(farm.start, farm.tabs)
            self.assertIs(farm_for_tab(farm.start), farm)
        self.assertEqual(by_key('pesca').title, 'Pesca')
        self.assertTrue(COMING)


class MenuTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest('Display indisponível para Tk: '+str(exc))
        self.app = App(self.root, demo=True)
        self.ui = self.app.ui
        self.root.update()

    def tearDown(self):
        if hasattr(self, 'root'):
            self.app.close()

    def visible(self):
        self.root.update()
        return [name for name, tab in self.ui.nav_tabs.items() if tab.winfo_ismapped()]

    def test_opens_on_menu_with_a_card_per_farm(self):
        self.assertEqual(self.ui.page, 'Início')
        self.assertIsNone(self.ui.farm)
        self.assertEqual(set(self.ui.home_cards), {farm.key for farm in FARMS})
        self.assertFalse(self.ui.footer_tiles.winfo_ismapped())
        # PC novo (sem pasta do WoW salva): aviso no menu e aba Addon no canto direito.
        self.assertTrue(self.ui.addon_banner.winfo_ismapped())
        self.assertEqual(self.visible(), ['Início', 'Addon'])

    def test_choosing_a_farm_shows_only_its_tabs_and_remembers_it(self):
        self.ui.choose(by_key('pesca'))
        self.assertEqual(self.ui.page, 'Pesca')
        self.assertEqual(self.visible(), ['Início', 'Pesca', 'Addon'])
        self.assertEqual(json.loads(self.app.profile_path.read_text(encoding='utf-8'))['last_farm'], 'pesca')
        self.ui.show('Início')
        self.assertEqual(self.visible(), ['Início', 'Addon'])
        self.ui.choose(by_key('leilao'))
        self.assertEqual(self.visible(), ['Início', 'Leilão', 'Addon'])
        self.assertFalse(self.ui.footer_tiles.winfo_ismapped())
        self.ui.show('Início')
        self.ui.choose(by_key('couro'))
        self.assertEqual(self.visible(), ['Início', 'Farm', 'Addon'])
        self.assertTrue(self.ui.footer_tiles.winfo_ismapped())

    def test_app_asking_for_a_tab_opens_its_farm(self):
        self.ui.show('Preparar')                       # ex.: botão "Capturar" do farm de couro
        self.assertEqual(self.ui.farm.key, 'couro')
        self.assertEqual(self.ui.page, 'Preparar')
        # Preparar não é mais aba: abre de dentro do Farm, que fica aceso na barra.
        self.assertEqual(self.visible(), ['Início', 'Farm', 'Addon'])
        from prototype.theme import PURPLE
        self.assertEqual(self.ui.nav_bars['Farm'].cget('bg'), PURPLE)

    def test_addon_tab_keeps_the_open_farm_and_installs(self):
        import tempfile
        from pathlib import Path
        self.ui.choose(by_key('pesca'))
        self.ui.show('Addon')
        self.assertEqual(self.ui.page, 'Addon')
        self.assertEqual(self.visible(), ['Início', 'Pesca', 'Addon'])
        self.assertEqual(self.ui.addon_title.cget('text'), 'Não instalado neste PC')
        with tempfile.TemporaryDirectory() as wow:
            self.app.profile['wow_dir'] = wow
            self.app.auto_panel.install(ask=False)            # pasta salva: instala sem perguntar
            self.assertEqual(self.ui.addon_title.cget('text'), 'Instalado e atualizado')
            self.assertEqual(self.ui.addon_button.cget('text'), 'Reinstalar')
            self.assertTrue((Path(wow)/'Interface'/'AddOns'/'SanTTosFarmTelemetry'/'Telemetry.lua').exists())
            self.ui.show('Início')
            self.assertFalse(self.ui.addon_banner.winfo_ismapped())

    def test_cannot_switch_farm_while_one_is_running(self):
        self.ui.choose(by_key('couro'))
        with patch.object(self.app, 'busy', return_value=True), patch.object(self.app, 'notify') as notify:
            self.ui.show('Início')
            self.assertEqual(self.visible(), ['Início', 'Farm', 'Addon'])
            self.ui.choose(by_key('pesca'))
            notify.assert_called_once()
        self.assertEqual(self.ui.farm.key, 'couro')


if __name__ == '__main__':
    unittest.main()
