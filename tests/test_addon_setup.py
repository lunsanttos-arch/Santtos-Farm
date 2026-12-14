"""Cartão "Addon do WoW" do menu: conferir e instalar o addon (inclusive num PC novo)."""
import tempfile
import unittest
from pathlib import Path

from prototype import addon_setup as a


class AddonSetupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.wow = Path(self.tmp.name)/'_forever_'
        self.wow.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_pc_without_saved_wow_folder(self):
        self.assertEqual(a.status(None)[0], a.NO_WOW)
        self.assertEqual(a.status(str(Path(self.tmp.name)/'nao-existe'))[0], a.NO_WOW)

    def test_install_then_current_then_outdated(self):
        self.assertEqual(a.status(self.wow)[0], a.MISSING)
        target = a.install(self.wow)
        self.assertEqual(target, self.wow/'Interface'/'AddOns'/'SanTTosFarmTelemetry')
        self.assertEqual(a.status(self.wow)[0], a.CURRENT)
        lua = target/'Telemetry.lua'
        lua.write_text('-- versão antiga', encoding='utf-8')
        self.assertEqual(a.status(self.wow)[0], a.OUTDATED)
        a.install(self.wow)
        self.assertEqual(a.status(self.wow)[0], a.CURRENT)
        self.assertEqual((target/'Telemetry.lua.bak').read_text(encoding='utf-8'), '-- versão antiga')

    def test_auction_addon_goes_along_and_counts_for_status(self):
        a.install(self.wow)
        leilao = self.wow/'Interface'/'AddOns'/'SanTTosLeilao'
        self.assertTrue((leilao/'Leilao.lua').is_file() and (leilao/'SanTTosLeilao.toc').is_file())
        (leilao/'Leilao.lua').unlink()
        self.assertEqual(a.status(self.wow)[0], a.OUTDATED)
        a.install(self.wow)
        self.assertEqual(a.status(self.wow)[0], a.CURRENT)

    def test_only_wow_exe_is_accepted(self):
        self.assertEqual(a.wow_dir_from_exe(str(self.wow/'Wow.exe')), self.wow)
        with self.assertRaises(ValueError):
            a.wow_dir_from_exe(str(self.wow/'Battle.net.exe'))


if __name__ == '__main__':
    unittest.main()
