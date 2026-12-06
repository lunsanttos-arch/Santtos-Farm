"""0.7.0: leitura do SavedVariables, ranking de rendimento e executor da rota."""
import json, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from prototype import yields

SAVED = '''
SanTTosFarmDB = {
["known"] = {
[3124] = {
["skinnable"] = true,
["rank"] = 12,
["level"] = 5,
},
},
["yield"] = {
[3124] = {
["kills"] = 4,
["skins"] = 4,
["name"] = "Javali \\"Malhado\\"",
["skin"] = {
[2318] = 6,
[783] = 1,
},
["body"] = {
[769] = 3,
},
["names"] = {
[2318] = "Light Leather",
[783] = "Light Hide",
},
},
[2956] = {
["kills"] = 2,
["skins"] = 2,
["skin"] = {
[2318] = 2,
},
["body"] = {},
["names"] = {
[2318] = "Light Leather",
},
},
},
["actionSlot"] = 1,
}
'''


class YieldTests(unittest.TestCase):
    def test_parser_reads_saved_variables(self):
        db = yields.parse_lua_table(SAVED)['SanTTosFarmDB']
        self.assertEqual(db['known'][3124]['rank'], 12)
        self.assertEqual(db['yield'][3124]['name'], 'Javali "Malhado"')
        self.assertEqual(db['yield'][3124]['skin'][2318], 6)

    def test_rank_by_leather_then_by_price(self):
        db = yields.parse_lua_table(SAVED)['SanTTosFarmDB']
        rows = yields.rank(db, {})
        self.assertEqual(rows[0]['npc'], 3124)
        self.assertAlmostEqual(rows[0]['per_skin'][2318], 1.5)
        rows = yields.rank(db, {2318: 10, 783: 500})
        self.assertGreater(rows[0]['value'], 0)

    def test_report_finds_file_and_creates_price_template(self):
        with tempfile.TemporaryDirectory() as tmp:
            wow = Path(tmp)/'wow'
            sv = wow/'WTF'/'Account'/'CONTA'/'Reino'/'Druida'/'SavedVariables'
            sv.mkdir(parents=True)
            (sv/'SanTTosFarmTelemetry.lua').write_text(SAVED, encoding='utf-8')
            data = Path(tmp)/'data'; data.mkdir()
            app = SimpleNamespace(profile={'wow_dir': str(wow)}, data=data)
            text = yields.report(app)
            self.assertIn('Javali', text)
            self.assertIn('1.50 × Light Leather', text)
            self.assertTrue((data/'precos.json').exists())

    def test_report_explains_missing_wow_dir(self):
        self.assertIn('Instalar / atualizar addon', yields.report(SimpleNamespace(profile={}, data='.')))


class ExecuteTests(unittest.TestCase):
    def test_actions_map_to_bound_keys(self):
        from prototype.routeui import execute
        from prototype.nav_strip import NavPacket
        from prototype.windows import KEYS
        from tests.test_automatic import packet
        calls = []
        api = SimpleNamespace(key_down=lambda k, h, s: calls.append(('down', k)), key_up=lambda k: calls.append(('up', k)),
                              hold=lambda k, sec, h, s: calls.append(('hold', k, sec)), tap=lambda k, h, s: calls.append(('tap', k)))
        app = SimpleNamespace(windows_api=api, stop_event=None, log=SimpleNamespace(info=lambda *a: None))
        nav = NavPacket(forward_vk=87, turn_left_vk=65, turn_right_vk=68, jump_vk=32)
        names = {vk: name for name, vk in KEYS.items()}
        keys = {'attack': '5', 'potion': '7', 'heal': '', 'food': '8'}
        for action in ('fwd_down', 'turn_left:0.30', 'turn_right:0.10', 'fwd_up', 'jump', 'potion', 'heal', 'food', 'next', 'interact', 'attack'):
            execute(app, 1, action, packet(), nav, names, keys)
        self.assertEqual(calls, [('down', 'W'), ('hold', 'A', .3), ('hold', 'D', .1), ('up', 'W'), ('tap', 'SPACE'),
                                 ('tap', '7'), ('tap', '8'), ('tap', 'TAB'), ('tap', 'F'), ('tap', '5')])

    def test_settings_from_profile_values(self):
        from prototype.routeui import settings_from, DEFAULT_ROUTE
        s = settings_from({**DEFAULT_ROUTE, 'potion_key': '7', 'food_key': '8'}, 1.0)
        self.assertEqual(s.survival.potion_key, '7')
        self.assertAlmostEqual(s.survival.flee_below, .35)
        with self.assertRaises(ValueError):
            settings_from({**DEFAULT_ROUTE, 'potion_key': '7', 'food_key': '7'}, 1.0)


if __name__ == '__main__':
    unittest.main()
