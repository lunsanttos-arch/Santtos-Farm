"""0.7.0: um primeiro quadro sem a faixa não pode encerrar a sessão (teste no PC do usuário)."""
import unittest
from PIL import Image
from prototype.telemetry import TelemetryReader
from tests.test_strip_v2 import render


class RetryTests(unittest.TestCase):
    def test_reader_searches_again_quickly_after_a_blank_frame(self):
        reader = TelemetryReader(None)
        blank = Image.new('RGB', (400, 200))
        good = Image.new('RGB', (400, 200))
        # Como no PC do usuário: faixa desenhada maior (escala da interface), fora da posição padrão.
        good.paste(render().resize((302, 25), Image.NEAREST), (0, 0))
        with self.assertRaises(ValueError):
            reader.read(blank, 0.0)
        # 0,3 s depois a faixa já aparece: precisa ser lida antes do limite de erro do executor.
        packet = reader.read(good, 0.3)
        self.assertEqual(packet.npc_id, 3124)


if __name__ == '__main__':
    unittest.main()


class FreezeTests(unittest.TestCase):
    def test_short_hitch_is_tolerated_long_freeze_stops(self):
        from prototype.telemetry import PacketWatch
        from tests.test_automatic import packet
        watch = PacketWatch()
        p = packet()
        watch.check(p, 0.0)
        watch.check(p, 2.5)                  # engasgo de 2,5 s: segue
        self.assertGreater(watch.stale(2.5), 2)
        with self.assertRaises(ValueError):
            watch.check(p, 3.5)

    def test_route_runner_releases_keys_during_hitch(self):
        import inspect
        from prototype import routeui
        source = inspect.getsource(routeui._run_grind)
        self.assertIn('watch.stale(now) > .6', source)
        self.assertIn('PacketWatch(limit=5.0)', source)
