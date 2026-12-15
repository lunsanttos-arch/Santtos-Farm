"""Leilão automático: condução compra -> correio -> desencanto com um jogo de mentira."""
from dataclasses import replace
import json
import math
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from prototype import leilao as lz
from prototype.leilao import (LeilaoPacket, LeilaoPolicy, LeilaoRoute, LeilaoRecorder, LeilaoSettings, from_values,
                              to_values, known_axis)
from prototype.nav_strip import NavPacket, POSITION


class FakeGame:
    """Anda em linha reta quando o W está segurado e responde aos atalhos como o addon."""

    def __init__(self, mode='essencia', bought=2):
        self.x, self.y, self.facing, self.moving = 0.0, 0.0, 0.0, False
        self.now = 0.0
        self.lp = LeilaoPacket(state=lz.MACROS, passo_vk=117, ess_vk=120, po_vk=121, livres=10, modo=1)
        self.to_buy = bought
        self.packet = SimpleNamespace(interact_vk=70)
        self.presses = []
        self.selected = False
        self.mail = []
        self.casting_until = None

    def nav(self):
        return NavPacket(caps=POSITION, x=self.x, y=self.y, facing=self.facing % (2*math.pi), map_id=1,
                         forward_vk=87, turn_left_vk=65, turn_right_vk=68)

    def set(self, add=0, remove=0, **fields):
        self.lp = replace(self.lp, state=(self.lp.state | add) & ~remove, **fields)

    def act(self, action):
        lp = self.lp
        if action is None:
            return
        self.presses.append(action)
        if action == 'fwd_down':
            self.moving = True
        elif action == 'fwd_up':
            self.moving = False
        elif action.startswith('turn_'):
            sign = 1 if action.startswith('turn_left') else -1
            self.facing += sign*float(action.split(':')[1])*math.pi
        elif action in ('ess', 'po'):
            self.selected = abs(self.x) < 4
            self.set(modo=1 if action == 'ess' else 2)
        elif action == 'interact':
            if self.selected:
                self.set(add=lz.AH)
                self.selected = False
            elif abs(self.x-10) < 4 and self.soft:
                self.set(add=lz.MAIL)
        elif action == 'passo':
            if lp.has(lz.AH):
                if lp.has(lz.RODADA_FIM):
                    self.set(remove=lz.AH)
                elif self.to_buy:
                    self.to_buy -= 1
                    self.set(comprados=lp.comprados+1, no_correio=lp.no_correio+1)
                    if not self.to_buy:
                        self.set(add=lz.RODADA_FIM)
                else:
                    self.set(add=lz.RODADA_FIM)
            elif lp.has(lz.MAIL):
                if lp.no_correio:
                    self.set(no_correio=lp.no_correio-1, pendentes=lp.pendentes+1)
                else:
                    self.set(add=lz.CORREIO_FIM, remove=lz.MAIL, macro_de=1 if lp.pendentes else 0)
            elif lp.macro_de and lp.pendentes:
                self.casting_until = self.now+3
                self.set(add=lz.CONJURANDO)
            else:
                self.soft = True

    def tick(self, dt=.2):
        self.now += dt
        if self.moving:
            self.x += math.cos(self.facing)*dt*7
            self.y += math.sin(self.facing)*dt*7
        if self.casting_until is not None and self.now >= self.casting_until:
            self.casting_until = None
            left = self.lp.pendentes-1
            self.set(remove=lz.CONJURANDO, pendentes=left, macro_de=1 if left else 0)

    soft = False


def route():
    return LeilaoRoute(map_id=1, leiloeiro=(0.0, 0.0), caminho=[(5.0, 0.0)], correio=(10.0, 0.0),
                       correio_facing=0.0, axis=0)


def run(policy, game, until, limit=4000):
    seen = []
    for _ in range(limit):
        decision = policy.step(game.now, game.packet, game.nav(), game.lp)
        if not seen or seen[-1] != policy.phase:
            seen.append(policy.phase)
        if decision.stop:
            return seen, decision
        game.act(decision.action)
        game.tick()
        if until(policy, game):
            return seen, decision
    raise AssertionError(f'Não chegou: fases {seen}, agora {policy.phase}')


class PolicyTests(unittest.TestCase):
    def test_full_round_buys_takes_mail_disenchants_and_waits(self):
        game = FakeGame()
        policy = LeilaoPolicy(route(), LeilaoSettings(mode='essencia', wait_minutes=1))
        seen, _ = run(policy, game, lambda p, g: p.phase == 'ESPERAR')
        self.assertEqual(seen, ['ABRIR LEILÃO', 'COMPRAR', 'IR AO CORREIO', 'ABRIR CORREIO',
                                'PEGAR DO CORREIO', 'DESENCANTAR', 'IR AO LEILOEIRO', 'ESPERAR'])
        self.assertIn('ess', game.presses)
        self.assertNotIn('po', game.presses)
        self.assertEqual(game.lp.pendentes, 0)
        self.assertEqual(policy.summary(), {'rodadas': 1, 'comprados': 2, 'desencantados': 2})
        self.assertLess(abs(game.x), lz.NEAR)
        # Depois da espera, nova rodada sem parar (só o F8 para).
        game.to_buy = 0
        game.set(remove=lz.RODADA_FIM | lz.CORREIO_FIM)
        seen, decision = run(policy, game, lambda p, g: p.phase == 'COMPRAR', limit=1000)
        self.assertFalse(decision.stop)

    def test_dust_mode_presses_the_dust_macro(self):
        game = FakeGame(bought=0)
        policy = LeilaoPolicy(route(), LeilaoSettings(mode='po'))
        run(policy, game, lambda p, g: p.phase == 'COMPRAR')
        self.assertIn('po', game.presses)
        self.assertNotIn('ess', game.presses)

    def test_nothing_bought_skips_the_mailbox(self):
        game = FakeGame(bought=0)
        policy = LeilaoPolicy(route(), LeilaoSettings(wait_minutes=2))
        seen, decision = run(policy, game, lambda p, g: p.phase == 'ESPERAR')
        self.assertNotIn('IR AO CORREIO', seen)
        self.assertIn('Próxima rodada em 2 min', decision.reason)

    def test_items_already_in_bags_are_disenchanted_first(self):
        game = FakeGame(bought=0)
        game.set(pendentes=1, macro_de=1)
        policy = LeilaoPolicy(route(), LeilaoSettings())
        seen, _ = run(policy, game, lambda p, g: p.phase == 'COMPRAR')
        self.assertEqual(seen[:3], ['DESENCANTAR', 'IR AO LEILOEIRO', 'ABRIR LEILÃO'])
        self.assertEqual(game.lp.pendentes, 0)

    def test_missing_setup_stops_with_instructions(self):
        game = FakeGame()
        game.set(add=lz.SEM_LEILOEIRO, remove=lz.MACROS)
        decision = LeilaoPolicy(route()).step(0, game.packet, game.nav(), game.lp)
        self.assertTrue(decision.stop)
        self.assertIn('/leilao leiloeiro', decision.reason)
        policy = LeilaoPolicy(route())
        policy.step(0, game.packet, game.nav(), None)
        decision = policy.step(4, game.packet, game.nav(), None)
        self.assertTrue(decision.stop)
        self.assertIn('SanTTos Leilão', decision.reason)

    def test_combat_holds_everything(self):
        game = FakeGame()
        policy = LeilaoPolicy(route())
        policy.step(0, game.packet, game.nav(), game.lp)
        game.set(add=lz.COMBATE)
        decision = policy.step(1, game.packet, game.nav(), game.lp)
        self.assertIsNone(decision.action)
        self.assertIn('combate', decision.reason)

    def test_auctionator_without_prices_waits_and_retries(self):
        game = FakeGame()
        policy = LeilaoPolicy(route())
        run(policy, game, lambda p, g: p.phase == 'COMPRAR')
        game.set(add=lz.SEM_PRECO)
        decision = policy.step(game.now, game.packet, game.nav(), game.lp)
        self.assertEqual(policy.phase, 'ESPERAR')
        self.assertIn('scan completo', decision.reason)
        self.assertFalse(decision.stop)


class DataTests(unittest.TestCase):
    def test_packet_round_trip_and_crc(self):
        lp = LeilaoPacket(heartbeat=9, state=lz.AH | lz.ARMADO, passo_vk=117, ess_vk=120, po_vk=121, pendentes=3,
                          ofertas=2, comprados=5, seq=7, livres=12, modo=2, gasto_prata=150, macro_de=0, no_correio=1)
        self.assertEqual(from_values(to_values(lp)), lp)
        bad = to_values(lp)
        bad[3] ^= 1
        with self.assertRaises(ValueError):
            from_values(bad)

    def test_recording_saves_and_loads_the_path(self):
        rec = LeilaoRecorder()
        for x in (0, 1, 2, 5, 8, 11, 14):
            rec.add((float(x), 0.0), 1)
        route = rec.finish((15.0, 0.0), 1.5)
        self.assertEqual(route.leiloeiro, (0.0, 0.0))
        self.assertEqual(route.correio, (15.0, 0.0))
        self.assertEqual(route.correio_facing, 1.5)
        with tempfile.TemporaryDirectory() as d:
            route.save(d)
            loaded = LeilaoRoute.load(d)
            self.assertEqual(loaded.points(), route.points())
            self.assertIsNone(known_axis(d))
            (Path(d)/'rotas').mkdir()
            (Path(d)/'rotas'/'r.json').write_text(json.dumps({'axis': 4}), encoding='utf-8')
            self.assertEqual(known_axis(d), 4)
        with self.assertRaises(ValueError):
            LeilaoRecorder().finish((1.0, 1.0), 0)


if __name__ == '__main__':
    unittest.main()
