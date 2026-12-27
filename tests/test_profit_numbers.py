"""26/12: "o rendimento nunca funcionou": lia só o último personagem gravado (o secundário, que não farma)."""
import unittest
from prototype import profit


def day(kills=0, skin=None, crafted=0, coin=0, sold=0, postage=0):
    return {'kills': kills, 'skin': skin or {}, 'crafted': crafted, 'coin': coin, 'sold': sold,
            'repair': 0, 'postage': postage}


FARM = {'ledger': {'2026-12-25': day(100, {2318: 30, 2934: 12, 4813: 1}, crafted=4, coin=5000, sold=2000, postage=60),
                   '2026-12-26': day(50, {2318: 10, 783: 2}, coin=1000)},
        'yield': {1: {'names': {2318: 'Light Leather', 2934: 'Ruined Leather Scraps', 4813: 'Small Leather Collar',
                                783: 'Light Hide'}}}}
ALT = {'ledger': {'2026-12-25': day(coin=30000), '2026-12-26': day(coin=10000), '2026-12-01': day(coin=99999)}}
SESSIONS = [{'inicio': '2026-12-25T10:00:00', 'esfolas': 20, 'tarefa': 'rota'},
            {'inicio': '2026-12-25T15:00:00', 'esfolas': 20, 'tarefa': 'rota'},
            {'inicio': '2026-12-26T10:00:00', 'esfolas': 10, 'tarefa': 'rota'},
            {'inicio': '2026-12-26T11:00:00', 'esfolas': 0, 'tarefa': 'vendor'}]


class NumbersTests(unittest.TestCase):
    def test_farm_is_the_character_that_kills_and_sellers_add_their_coins(self):
        n = profit.summary([('Santozza-Gorn', ALT), ('Lun-Santtos', FARM)], SESSIONS)
        self.assertEqual((n['farm'], n['sellers'], n['days'], n['sessions']), ('Lun-Santtos', ['Santozza-Gorn'], 2, 3))
        rows = {name: (d, s) for name, d, s in n['rows']}
        self.assertEqual(rows['Light Leather'], (20, 40/3))
        self.assertEqual(rows['Ruined Leather Scraps'], (6, 4))
        self.assertEqual(rows['Light Leather fabricado'], (2, 4/3))
        self.assertNotIn('Small Leather Collar', rows)          # não é couro
        gain = (5000+2000-60)+1000+30000+10000                   # o dia 01 (sem farm) fica fora
        self.assertAlmostEqual(n['gain_day'], gain/2)
        self.assertAlmostEqual(n['gain_session'], gain/3)

    def test_no_farmed_days(self):
        self.assertIsNone(profit.summary([('Santozza-Gorn', ALT)], []))


if __name__ == '__main__':
    unittest.main()
