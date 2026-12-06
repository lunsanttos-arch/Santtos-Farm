"""03/12: rentabilidade por dia (o couro vai para o secundário, que vende)."""
import json, tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from prototype import profit


LEDGER = {'ledger': {
    '2026-12-02': {'kills': 100, 'skins': 98, 'skin': {2318: 120, 783: 30}, 'loot': {}, 'names': {2318: 'Light Leather',
                   783: 'Light Hide'}, 'coin': 15000, 'sold': 8000, 'repair': 500, 'mailed': {2318: 100},
                   'mails': 2, 'postage': 60, 'crafted': 5},
    '2026-12-03': {'kills': 50, 'skins': 50, 'skin': {2318: 60}, 'names': {}, 'coin': 7000, 'sold': 0, 'repair': 0,
                   'mailed': {}, 'mails': 0, 'postage': 0, 'crafted': 0},
}}


class PriceTests(unittest.TestCase):
    def test_parse_price_formats(self):
        self.assertEqual(profit.parse_price('1g 20s 5c'), 12005)
        self.assertEqual(profit.parse_price('35s'), 3500)
        self.assertEqual(profit.parse_price('80c'), 80)
        self.assertEqual(profit.parse_price('12'), 1200)
        self.assertEqual(profit.parse_price('1,5'), 150)
        self.assertIsNone(profit.parse_price(''))
        with self.assertRaises(ValueError):
            profit.parse_price('barato')


class ReportTests(unittest.TestCase):
    def test_day_numbers_add_leather_coin_sales_minus_costs(self):
        n = profit.day_numbers(LEDGER['ledger']['2026-12-02'], {2318: 50, 783: 20})
        self.assertEqual(n['leather'], 120*50+30*20)
        self.assertEqual(n['total'], 6600+15000+8000-560)
        self.assertEqual(n['sent'], 5000)
        self.assertEqual(n['missing'], [])

    def test_report_lists_days_average_hours_and_missing_prices(self):
        text = profit.report_text(LEDGER, {2318: 50}, {'2026-12-02': 4.0}, 'Urso')
        self.assertIn('2026-12-03', text)
        self.assertIn('/hora em 4.0 h', text)
        self.assertIn('Média', text)
        self.assertIn('projeção de 30 dias', text)
        self.assertIn('Sem preço', text)
        self.assertIn('Light Hide', text)
        self.assertIn('Enviado ao secundário: 100 itens', text)
        self.assertLess(text.index('2026-12-03'), text.index('2026-12-02'), 'dia mais recente primeiro')

    def test_report_without_ledger_explains(self):
        self.assertIn('0.7.15', profit.report_text({}, {}, {}))


class SessionTests(unittest.TestCase):
    def test_sessions_are_recorded_and_summed_per_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            start = datetime(2026, 12, 2, 20, 0)
            pol = SimpleNamespace(kills=10, skins=9, sales=1, mails=1)
            profit.record_session(tmp, start, start+timedelta(hours=2), pol)
            profit.record_session(tmp, start+timedelta(hours=3), start+timedelta(hours=3, minutes=30), pol)
            profit.record_session(tmp, start, start+timedelta(minutes=5), pol, errand='vendor')
            hours = profit.hours_by_day(tmp)
            self.assertAlmostEqual(hours['2026-12-02'], 2.5)
            saved = json.loads((Path(tmp)/'sessoes.json').read_text(encoding='utf-8'))
            self.assertEqual(saved[0]['abates'], 10)

    def test_prices_saved_in_copper(self):
        with tempfile.TemporaryDirectory() as tmp:
            profit.save_prices(tmp, {2318: 5000, 783: 0})
            from prototype.yields import load_prices
            self.assertEqual(load_prices(tmp), {2318: 5000.0})


if __name__ == '__main__':
    unittest.main()
