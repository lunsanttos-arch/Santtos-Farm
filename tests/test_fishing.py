"""Pesca (0.8.0): detector da boia, política e executor lendo imagens com a faixa do addon."""
from dataclasses import replace
import logging
import queue
import random
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw

from prototype.fish_vision import BobberDetector, area_from_box
from prototype.fishing import FishingPolicy, FishSettings, FishObservation, setup_errors
from prototype.fishui import run_fishing, DEFAULT_FISH
from prototype.profiles import druid_bear
from tests.test_automatic import packet
from tests.test_strip_v2 import render
from prototype.nav_strip import NavPacket, to_values, MOUSEOVER, MOUSE_BOBBER, MOUSE_UNIT, DEATH

W, H = 800, 450


def water(seed):
    """Água com ondas que mudam a cada quadro e coisas vermelhas fixas (UI, flor)."""
    rng = random.Random(seed)
    image = Image.new('RGB', (W, H), (20, 60, 90))
    draw = ImageDraw.Draw(image)
    for _ in range(260):
        x, y = rng.randrange(W), rng.randrange(H)
        draw.line((x, y, x+rng.randint(8, 30), y), fill=(40, 92, 132), width=2)
    draw.rectangle((520, 280, 540, 296), fill=(205, 28, 28))       # flor vermelha parada na água
    draw.rectangle((300, 420, 520, 440), fill=(200, 30, 30))       # barra de vida (fora da área)
    return image


def draw_bobber(image, x, y, bite=False):
    """Na fisgada real (log de 06/12) a boia desce ~35 px e some boa parte no respingo."""
    if bite:
        y += 32
    draw = ImageDraw.Draw(image)
    draw.ellipse((x-7, y-5, x+7, y+5), fill=(225, 225, 215))
    draw.polygon([(x-3, y-5), (x+3, y-5), (x, y-17)], fill=(200, 20, 25))
    draw.ellipse((x-4, y-8, x+4, y-2), fill=(190, 25, 20))
    if bite:
        draw.ellipse((x-9, y-12, x+9, y+3), fill=(175, 195, 205))


class DetectorTests(unittest.TestCase):
    def setUp(self):
        self.detector = BobberDetector()
        self.detector.begin(water(1))

    def frame(self, seed, x=400, y=200, wobble=0, bite=False):
        image = water(seed)
        if x is not None:
            draw_bobber(image, x+random.Random(seed).randint(-wobble, wobble),
                        y+random.Random(seed+99).randint(-wobble, wobble), bite)
        return image

    def lock(self, x=400, y=200, detector=None):
        detector = detector or self.detector
        self.assertEqual(detector.find(self.frame(2, x, y)), [])      # 1º quadro: ainda não confirma
        return detector.locate(self.frame(3, x, y))

    def calm(self, frames=8):
        for seed in range(10, 10+frames):
            self.assertFalse(self.detector.update(self.frame(seed, wobble=1)))

    def test_finds_new_red_and_ignores_red_that_was_already_there(self):
        bobber = self.lock()
        self.assertIsNotNone(bobber)
        self.assertLess(abs(bobber.x-400), 4)
        self.assertLess(abs(bobber.y-195), 8)

    def test_no_bobber_means_none(self):
        self.detector.find(self.frame(2, None))
        self.assertIsNone(self.detector.locate(self.frame(3, None)))

    def test_waves_do_not_trigger_but_a_dip_does(self):
        self.lock()
        self.calm()
        self.assertTrue(self.detector.ready)
        self.assertTrue(self.detector.update(self.frame(40, bite=True)))
        self.assertIn(self.detector.last['motivo'], ('desceu', 'afundou'))

    def test_natural_bobbing_of_up_to_9_px_is_not_a_bite(self):
        # Log real: as 15 fisgadas falsas eram a boia descendo 3-9 px.
        self.lock()
        self.calm()
        for i, dip in enumerate((3, 6, 9, 4, 9, 2, 8, 9, 5)):
            self.assertFalse(self.detector.update(self.frame(50+i, 400, 200+dip)), self.detector.last)

    def test_bobber_going_under_is_a_bite(self):
        self.lock()
        self.calm()
        self.assertTrue(self.detector.update(self.frame(41, None)))
        self.assertEqual(self.detector.last['motivo'], 'afundou')

    def test_lower_sensitivity_ignores_small_dip(self):
        detector = BobberDetector(sensitivity=0.6)
        detector.begin(water(1))
        self.lock(detector=detector)
        for seed in range(10, 18):
            detector.update(self.frame(seed, wobble=1))
        self.assertFalse(detector.update(self.frame(40, 400, 214)))

    def test_two_frame_confirmation_ignores_a_single_bad_frame(self):
        self.lock()
        self.calm()
        self.detector.confirm_frames = 2
        self.assertFalse(self.detector.update(self.frame(40, bite=True)))     # 1 quadro só: espera
        self.assertFalse(self.detector.update(self.frame(41)))                 # voltou ao normal
        self.assertFalse(self.detector.update(self.frame(42, bite=True)))
        self.assertTrue(self.detector.update(self.frame(43, bite=True)))       # 2 seguidos: fisgada

    def test_debug_image_is_saved(self):
        self.lock()
        with tempfile.TemporaryDirectory() as tmp:
            path = self.detector.debug_image(self.frame(3), Path(tmp)/'boia.png', 'teste')
            self.assertTrue(path.exists())


def obs(t, **changes):
    base = FishObservation(timestamp=t, casting=False, loot_open=False, loot_open_seq=0, combat=False, free_bags=10)
    return replace(base, **changes)


class CrowdedWaterTests(unittest.TestCase):
    """Zona de farm: boias de outros jogadores já na água, bandeira balançando, gente passando."""
    OTHERS = [(250, 160), (330, 175), (470, 150), (560, 210)]

    def frame(self, seed, mine=None, others_bob=0, extra=None):
        image = water(seed)
        rng = random.Random(seed)
        for x, y in self.OTHERS:
            draw_bobber(image, x+rng.randint(-others_bob, others_bob), y+rng.randint(-others_bob, others_bob))
        if mine:
            draw_bobber(image, *mine)
        if extra:
            draw_bobber(image, *extra)
        return image

    def test_bobbers_already_in_the_water_are_ignored(self):
        detector = BobberDetector()
        detector.begin(self.frame(1))
        for seed in (2, 3, 4):
            self.assertEqual(detector.find(self.frame(seed, others_bob=2)), [])

    def test_only_the_new_bobber_is_a_candidate(self):
        detector = BobberDetector()
        detector.begin(self.frame(1))
        detector.find(self.frame(2, mine=(410, 240), others_bob=2))
        found = detector.find(self.frame(3, mine=(410, 240), others_bob=2))
        self.assertEqual(len(found), 1)
        self.assertLess(abs(found[0].x-410), 5)

    def test_rejected_candidate_is_not_offered_again(self):
        detector = BobberDetector()
        detector.begin(self.frame(1))
        detector.find(self.frame(2, mine=(410, 240), extra=(600, 260)))
        found = detector.find(self.frame(3, mine=(410, 240), extra=(600, 260)))
        self.assertEqual(len(found), 2)
        detector.reject(found[0])
        detector.find(self.frame(4, mine=(410, 240), extra=(600, 260)))
        again = detector.find(self.frame(5, mine=(410, 240), extra=(600, 260)))
        self.assertEqual([round(b.x) for b in again], [round(found[1].x)])

    def test_someone_walking_in_front_is_not_a_bite(self):
        detector = BobberDetector(sensitivity=1.6)
        detector.begin(self.frame(1))
        detector.find(self.frame(2, mine=(410, 240)))
        detector.lock(detector.find(self.frame(3, mine=(410, 240)))[0])
        for seed in range(10, 18):
            self.assertFalse(detector.update(self.frame(seed, mine=(410, 240))))
        covered = self.frame(30, mine=(410, 240))
        ImageDraw.Draw(covered).rectangle((250, 100, 600, 400), fill=(70, 50, 40))
        self.assertFalse(detector.update(covered))
        self.assertEqual(detector.last['fase'], 'coberta')

    def test_marked_area(self):
        self.assertEqual(area_from_box((1000, 500), (100, 100, 900, 400)), (0.1, 0.2, 0.9, 0.8))
        with self.assertRaises(ValueError):
            area_from_box((1000, 500), (100, 100, 120, 110))


class PolicyTests(unittest.TestCase):
    def policy(self, **settings):
        return FishingPolicy(FishSettings(**settings), rng=random.Random(1))

    def test_full_cycle(self):
        p = self.policy()
        p.reset(0)
        self.assertEqual(p.step(obs(0), 0).action, 'photo')
        self.assertEqual(p.step(obs(.3), .3).action, 'cast')
        self.assertIsNone(p.step(obs(.4, casting=True), .4).action)
        self.assertEqual(p.phase, 'procurando')
        p.step(obs(2, casting=True, bobber=True), 2)
        self.assertEqual(p.phase, 'observando')
        d = p.step(obs(8, casting=True, bobber=True, bite=True), 8)
        self.assertEqual(d.state, 'PESCA · FISGOU!')
        self.assertEqual(d.action, 'click')                 # puxa no mesmo quadro da fisgada
        d = p.step(obs(8.9, loot_open=True, loot_open_seq=1), 8.9)
        self.assertEqual(d.state, 'PESCA · PEIXE!')
        self.assertEqual(p.stats.catches, 1)
        self.assertEqual(p.step(obs(9.0, loot_open_seq=1), 9.0).state, 'PESCA · PAUSA')
        self.assertEqual(p.step(obs(11, loot_open_seq=1), 11).action, 'photo')

    def start_watching(self, p, t=0):
        p.reset(t)
        p.step(obs(t), t)
        p.step(obs(t+.3), t+.3)
        p.step(obs(t+.4, casting=True), t+.4)
        p.step(obs(t+2, casting=True, bobber=True), t+2)

    def test_dry_run_stops_at_bite_without_clicking(self):
        p = self.policy(dry_run=True)
        self.start_watching(p)
        d = p.step(obs(5, casting=True, bobber=True, bite=True), 5)
        self.assertTrue(d.stop)
        self.assertEqual(d.state, 'CONCLUÍDO')
        self.assertIsNone(d.action)

    def test_death_stops(self):
        p = self.policy()
        self.start_watching(p)
        self.assertTrue(p.step(obs(3, dead=True), 3).stop)

    def test_full_bags_stop_before_casting(self):
        p = self.policy(stop_free_slots=1)
        p.reset(0)
        d = p.step(obs(0, free_bags=1), 0)
        self.assertTrue(d.stop)
        self.assertIn('BOLSAS', d.state)

    def test_inventory_full_error_stops(self):
        p = self.policy()
        self.start_watching(p)
        d = p.step(obs(3, casting=True, bobber=True, error_seq=5, error_kind=3), 3)
        self.assertIn('BOLSAS', d.state)

    def test_refused_cast_never_stops_takes_a_longer_break(self):
        # 08/12: como o farm de couro, só o jogador para. Recusas seguidas = um tempo maior e tenta de novo.
        p = self.policy()
        p.reset(0)
        t = 0
        self.assertEqual(p.step(obs(t, error_seq=0), t).action, 'photo')
        for attempt in range(7):
            self.assertEqual(p.step(obs(t+.1, error_seq=attempt), t+.1).action, 'cast')
            d = p.step(obs(t+.5, error_seq=attempt+1), t+.5)
            self.assertFalse(d.stop)
            if attempt in (2, 5):
                self.assertEqual(d.state, 'PESCA · NÃO LANÇOU')
                self.assertGreaterEqual(p.until-(t+.5), 19)
            t = p.until + .1
            self.assertEqual(p.step(obs(t, error_seq=attempt+1), t).action, 'photo')   # fim da pausa

    def walk_not_found(self, p, times, t=0.0):
        """Lança e não acha a boia `times` vezes; devolve a última decisão e o tempo."""
        d = None
        for _ in range(times):
            while p.phase not in ('foto',):
                d = p.step(obs(t, casting=p.phase in ('procurando', 'observando')), t)
                if d.stop:
                    return d, t
                t = max(t+.1, p.until+.1) if p.phase == 'pausa' else t+.1
            p.step(obs(t), t)                              # cast
            p.step(obs(t+.1, casting=True), t+.1)          # pesca começou
            t += 6.2
            d = p.step(obs(t, casting=True), t)            # passou o tempo sem achar
            self.assertFalse(d.stop)
        return d, t

    def test_bobber_not_found_never_stops_and_widens_the_search(self):
        p = self.policy()
        p.reset(0)
        d, t = self.walk_not_found(p, 1)
        self.assertEqual(d.action, 'photo')
        self.assertEqual(p.search_level, 0)
        d, t = self.walk_not_found(p, 1, t)
        self.assertEqual(p.search_level, 1)
        d, t = self.walk_not_found(p, 2, t)
        self.assertEqual(p.search_level, 2)
        self.assertFalse(p.clear_avoid and p.locate_fails < 3)
        d, t = self.walk_not_found(p, 2, t)                 # 6 seguidas: tempo maior, esquece os evitados
        self.assertEqual(d.state, 'PESCA · BOIA NÃO ACHADA')
        self.assertTrue(p.clear_avoid)
        self.assertGreaterEqual(p.until-t, 19)
        d, t = self.walk_not_found(p, 10, t)
        self.assertFalse(d.stop)
        # achou: zera a sequência
        while p.phase != 'procurando':
            p.step(obs(t, casting=p.phase == 'lancando'), t)
            t = max(t+.1, p.until+.1)
        p.step(obs(t, casting=True, bobber=True), t)
        self.assertEqual(p.phase, 'observando')
        self.assertEqual(p.locate_fails, 0)

    def test_combat_pauses_and_comes_back(self):
        p = self.policy()
        self.start_watching(p)
        d = p.step(obs(3, casting=True, combat=True), 3)
        self.assertEqual(d.state, 'PESCA · COMBATE')
        self.assertFalse(d.stop)
        for t in range(4, 60, 5):
            d = p.step(obs(t, combat=True), t)
            self.assertFalse(d.stop)
            self.assertIsNone(d.action)                     # não lança em luta
        d = p.step(obs(61), 61)
        self.assertEqual(d.state, 'PESCA · COMBATE ACABOU')
        d = p.step(obs(64), 64)
        self.assertEqual(d.action, 'photo')                 # voltou a pescar

    def test_stale_reading_waits_then_stops_only_after_grace(self):
        p = self.policy()
        p.reset(0)
        self.assertFalse(p.step(obs(-5), 0).stop)          # leitura velha: espera
        self.assertFalse(p.step(obs(-5), 10).stop)
        self.assertTrue(p.step(obs(-5), 16).stop)

    def test_skipped_click_does_not_lower_sensitivity(self):
        p = self.policy()
        self.start_watching(p)
        before = p.sensitivity
        d = p.skipped_click(10)
        self.assertEqual(d.action, 'photo')
        self.assertEqual(p.sensitivity, before)
        self.assertEqual(p.summary(10)['cliques_evitados'], 1)

    def test_no_session_limit_by_default(self):
        p = self.policy()
        p.reset(0)
        self.assertEqual(p.step(obs(30*3600), 30*3600).action, 'photo')

    def test_channel_end_without_bite_counts_miss_and_stops_after_many(self):
        p = self.policy(max_misses_in_row=2, auto_tune=False)
        self.start_watching(p)
        d = p.step(obs(25), 25)
        self.assertFalse(d.stop)
        self.assertEqual(p.stats.misses, 1)
        self.start_watching(p, 30)
        p.misses_row = 1
        d = p.step(obs(55), 55)
        self.assertTrue(d.stop)

    def test_click_without_fish_counts_false_bite(self):
        p = self.policy(max_false_in_row=1, auto_tune=False)
        self.start_watching(p)
        self.assertEqual(p.step(obs(5, casting=True, bobber=True, bite=True), 5).action, 'click')
        d = p.step(obs(6.5), 6.5)                             # linha recolhida, sem saque
        self.assertTrue(d.stop)
        self.assertEqual(d.state, 'PESCA · FISGADAS FALSAS')

    def test_false_bites_lower_sensitivity_instead_of_stopping(self):
        p = self.policy(sensitivity=1.0)
        t = 0
        for _ in range(10):
            self.start_watching(p, t) if t == 0 else None
            if t:
                p.go('observando', t+2); p.since = t+2
            self.assertEqual(p.step(obs(t+5, casting=True, bobber=True, bite=True), t+5).action, 'click')
            d = p.step(obs(t+6.5), t+6.5)                     # sem peixe
            self.assertFalse(d.stop)
            self.assertEqual(d.state, 'PESCA · AJUSTANDO')
            t += 20
        self.assertEqual(p.sensitivity, 0.4)                  # parou no limite de baixo, sem parar a pesca
        self.assertEqual(p.confirm_frames, 2)
        self.assertEqual(p.stats.false_bites, 10)

    def test_missed_bites_raise_sensitivity(self):
        p = self.policy(sensitivity=1.0)
        self.start_watching(p)
        d = p.step(obs(25), 25)                               # a pesca acabou sem fisgada percebida
        self.assertFalse(d.stop)
        self.assertAlmostEqual(p.sensitivity, 1.12)
        self.assertIn('1.00 → 1.12', d.reason)

    def test_session_limit(self):
        p = self.policy(max_hours=0.5)
        p.reset(0)
        d = p.step(obs(1801), 1801)
        self.assertEqual(d.state, 'CONCLUÍDO')

    def test_setup_errors(self):
        self.assertEqual(setup_errors(packet(flags=0), '0'), [])
        self.assertTrue(setup_errors(packet(flags=0, auto_loot=0), '0'))
        self.assertTrue(setup_errors(packet(flags=0), 'F8'))
        self.assertTrue(setup_errors(packet(flags=32), '0'))


# ------------------------------------------------------------------ ponta a ponta
class FishWorld:
    """Água simulada: a boia cai, fisga depois de alguns segundos e o clique na boia pesca."""

    def __init__(self, bite_after=4.0, splash=1.2, rng=None, others=(), rival=False, click_to_move=0,
                 cursor_works=True, fake_at=None, npcs=(), new_addon=True):
        self.npcs = list(npcs)             # jogadores/NPCs com roupa vermelha que chegam depois do lançamento
        self.new_addon = new_addon         # addon 0.7.16: diz o que está debaixo do mouse
        self.cursor = (0, 0)
        self.click_to_move, self.cursor_works = click_to_move, cursor_works
        self.fake_at = fake_at             # segundos depois do lançamento: onda que esconde metade da pena
        self.walked = 0                    # cliques fora da boia com Clique para mover: o personagem anda
        self.npc_clicks = 0
        self.walking_until = -1
        self.stopped_walks = 0
        self.others = list(others)        # boias de outros jogadores, já na água
        self.rival = rival                # outro jogador lança junto com você
        self.rival_bobber = None
        self.now = 0.0
        self.rng = rng or random.Random(7)
        self.bite_after, self.splash = bite_after, splash
        self.casting = False
        self.cast_at = None
        self.bobber = None
        self.loot_seq = 0
        self.loot_until = -1
        self.caught = 0
        self.clicks = []
        self.casts = 0
        self.free_bags = 10
        self.heartbeat = 0

    def tick(self, dt):
        self.now += dt
        self.heartbeat = (self.heartbeat+1) % 65536
        if self.casting and self.now-self.cast_at > 20:
            self.casting, self.bobber = False, None

    def biting(self):
        return self.casting and self.bite_after <= self.now-self.cast_at <= self.bite_after+self.splash

    def where(self):
        """Centro da pena agora: na fisgada a boia está 32 px mais embaixo."""
        bx, by = self.bobber
        return bx, by-6+(32 if self.biting() else 0)

    def cast(self):
        self.casts += 1
        self.casting, self.cast_at = True, self.now
        self.bobber = (self.rng.randint(300, 500), self.rng.randint(150, 300))
        if self.rival:
            self.rival_bobber = (self.bobber[0]+self.rng.choice((-1, 1))*self.rng.randint(60, 120),
                                 self.rng.randint(150, 300))

    def click(self, x, y):
        self.clicks.append((round(x), round(y), self.now))
        if not self.casting:
            return
        bx, by = self.where()
        near = abs(x-bx) < 15 and abs(y-by) < 15
        if not near and self.click_to_move:
            self.walked += 1
            self.walking_until = self.now+3.0
        if any(abs(x-nx) < 12 and abs(y-ny) < 24 for nx, ny in self.npcs):
            self.npc_clicks += 1
        if near:
            if self.biting():
                self.caught += 1
                self.free_bags -= 0
                self.loot_seq += 1
                self.loot_until = self.now+.2
            self.casting, self.bobber = False, None

    def frame(self):
        image = water(int(self.now*100))
        for i, (x, y) in enumerate(self.others):
            draw_bobber(image, x, y+(1 if int(self.now*5+i) % 2 else 0))
        if self.casting and self.now-self.cast_at > .8 and self.bobber:
            x, y = self.bobber
            draw_bobber(image, x, y, bite=self.biting())
            if self.fake_at is not None and self.fake_at <= self.now-self.cast_at <= self.fake_at+.6:
                ImageDraw.Draw(image).rectangle((x-6, y-18, x+6, y-6), fill=(40, 92, 132))
            if self.rival_bobber:
                draw_bobber(image, *self.rival_bobber)
        for x, y in self.npcs:
            if self.casting and self.now-self.cast_at > .5:
                d = ImageDraw.Draw(image)
                d.rectangle((x-8, y-20, x+8, y+20), fill=(190, 30, 30))       # capa vermelha
                d.ellipse((x-6, y-32, x+6, y-20), fill=(200, 170, 140))       # cabeça
        flags = (128 if self.casting else 0) | (256 if self.now < self.loot_until else 0) | \
            (64 if self.now < self.walking_until else 0)
        p = packet(heartbeat=self.heartbeat, flags=flags, caps=32 | 128 | 8, free_bags=self.free_bags,
                   loot_open_seq=self.loot_seq, auto_loot=1, click_to_move=self.click_to_move)
        strip = render(p).crop((0, 0, 216, 24))
        mouse = self.under_cursor()
        nav = NavPacket(heartbeat=self.heartbeat, caps=DEATH | (MOUSEOVER if self.new_addon else 0),
                        flags={'boia': MOUSE_BOBBER, 'unidade': MOUSE_UNIT}.get(mouse, 0) if self.new_addon else 0)
        halves = []
        for value in to_values(nav):
            halves.extend([value >> 12, value & 4095])
        draw = ImageDraw.Draw(strip)
        for i, value in enumerate(halves):
            draw.rectangle((i*6, 18, i*6+5, 23), fill=(((value >> 8) & 15)*17, ((value >> 4) & 15)*17, (value & 15)*17))
        image.paste(strip, (0, 0))
        return image

    def under_cursor(self):
        cx, cy = self.cursor
        for x, y in self.npcs:
            if self.casting and self.now-self.cast_at > .5 and abs(cx-x) < 12 and abs(cy-y) < 24:
                return 'unidade'
        if self.casting and self.bobber:
            bx, by = self.where()
            if abs(cx-bx) < 15 and abs(cy-by) < 15:
                return 'boia'
            if self.rival_bobber and abs(cx-self.rival_bobber[0]) < 15 and abs(cy-self.rival_bobber[1]+6) < 15:
                return 'boia'
        return None


class FakeWindows:
    def __init__(self, world):
        self.world, self.cursor, self.taps = world, (0, 0), []

    def emergency(self): return False
    def focused(self, hwnd): return True
    def geometry(self, hwnd): return [0, 0, W, H]
    def capture(self, hwnd, screen): return self.world.frame(), [0, 0, W, H]
    def release(self): pass
    def move_cursor(self, hwnd, x, y):
        self.cursor = self.world.cursor = (x, y)
        return (x, y)

    def cursor_handle(self):
        # O cursor do WoW muda em cima de boias (engrenagem) e de jogadores/NPCs (conversa/ataque).
        if not self.world.cursor_works:
            return 1
        return {'boia': 2, 'unidade': 3}.get(self.world.under_cursor(), 1)

    def tap(self, key, hwnd, stop):
        self.taps.append(key)
        if key == 'S' and self.world.now < self.world.walking_until:
            self.world.walking_until = -1
            self.world.stopped_walks += 1
        if key == '0':
            self.world.cast()

    def click_at(self, hwnd, x, y, stop, settle=.07):
        self.cursor = self.world.cursor = (x, y)
        self.world.click(x, y)


class StolenFocusWindows(FakeWindows):
    """07/12: outra janela rouba a frente em alguns momentos; activate() traz o WoW de volta."""
    def __init__(self, world, steals=()):
        super().__init__(world)
        self.steals, self.back_until, self.activations = list(steals), None, 0

    def focused(self, hwnd):
        if self.steals and self.world.now >= self.steals[0]:
            self.steals.pop(0)
            self.back_until = self.world.now + 1.5     # o Windows demora um pouco para liberar
        return self.back_until is None

    def is_window(self, hwnd): return True
    def foreground_title(self): return 'Discord'
    def foreground_is_own(self): return False

    def activate(self, hwnd):
        self.activations += 1
        if self.back_until is not None and self.world.now >= self.back_until:
            self.back_until = None
        return self.back_until is None


class FishEndToEndTests(unittest.TestCase):
    def run_world(self, world, limit, dry_run=False, api=None):
        api = api or FakeWindows(world)

        class FiniteEvent(threading.Event):
            def wait(self, timeout=None):
                world.tick(max(.1, timeout or .1))
                if world.now > limit:
                    self.set()
                return self.is_set()

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            log = logging.getLogger('fish-e2e')
            log.disabled = True
            app = SimpleNamespace(data=data, events=queue.Queue(), stop_event=FiniteEvent(), log=log,
                                  windows_api=api, profile={})
            profile = druid_bear()
            profile.update(telemetry_box=[0, 0, 216, 18], fishing={**DEFAULT_FISH, 'fish_key': '0'})
            panel = SimpleNamespace(live={})

            class Screen:
                def __enter__(self): return self
                def __exit__(self, *a): pass
            with patch.dict('sys.modules', {'mss': SimpleNamespace(mss=Screen)}), \
                    patch('prototype.fishui.time.monotonic', side_effect=lambda: world.now), \
                    patch('prototype.fishing.time.monotonic', side_effect=lambda: world.now), \
                    patch('prototype.focus.time.monotonic', side_effect=lambda: world.now):
                run_fishing(app, 1, profile, panel, dry_run)
            images = sorted(p.name for p in data.glob('*.png'))
        return api, list(app.events.queue), panel, images

    def test_catches_fish_from_screen_frames(self):
        world = FishWorld()
        api, events, panel, images = self.run_world(world, 60)
        self.assertEqual([e for e in events if e[0] == 'end'], [])
        self.assertGreaterEqual(world.caught, 3)
        self.assertEqual(panel.live['summary']['peixes'], world.caught)
        self.assertEqual(panel.live['summary']['cliques_sem_peixe'], 0)
        self.assertIn('pesca-fisgada.png', images)

    def test_crowded_water_with_rival_casting_at_the_same_time(self):
        world = FishWorld(others=[(180, 140), (620, 160), (250, 280), (560, 290)], rival=True)
        api, events, panel, images = self.run_world(world, 60)
        self.assertEqual([e for e in events if e[0] == 'end'], [])
        self.assertGreaterEqual(world.caught, 3)
        self.assertEqual(panel.live['summary']['cliques_sem_peixe'], 0)

    def test_other_window_in_front_does_not_stop_fishing(self):
        world = FishWorld()
        api = StolenFocusWindows(world, steals=[8.0, 25.0, 40.0])
        api, events, panel, images = self.run_world(world, 70, api=api)
        self.assertEqual([e for e in events if e[0] == 'end'], [])
        self.assertGreaterEqual(api.activations, 3)
        self.assertGreaterEqual(world.caught, 3)

    def test_click_goes_where_the_bobber_is_during_the_bite(self):
        # Log de 06/12: na fisgada a boia desce 30-50 px; clicar onde ela boiava erra.
        world = FishWorld()
        api, events, panel, images = self.run_world(world, 60)
        bites = [c for c in world.clicks]
        self.assertTrue(bites)
        self.assertEqual(world.caught, len(bites))

    def test_with_click_to_move_never_clicks_off_the_bobber(self):
        # 06/12 03:23: 4 boias novas, nenhuma confirmada pelo cursor; o clique errado fez o personagem andar.
        world = FishWorld(others=[(180, 140), (620, 160)], rival=True, click_to_move=1)
        api, events, panel, _ = self.run_world(world, 60)
        self.assertEqual(world.walked, 0)
        self.assertGreaterEqual(world.caught, 3)

    def test_cursor_that_never_confirms_with_click_to_move_does_not_click(self):
        world = FishWorld(rival=True, click_to_move=1, cursor_works=False)
        api, events, panel, _ = self.run_world(world, 40)
        self.assertEqual(world.clicks, [])
        self.assertEqual(world.walked, 0)

    def test_keeps_fishing_and_tunes_itself_through_false_bites(self):
        # Pedido de 06/12: em vez de parar depois de 5 cliques sem peixe, resolver sozinho.
        world = FishWorld(bite_after=6.0, fake_at=3.0)
        api, events, panel, _ = self.run_world(world, 150)
        self.assertEqual([e for e in events if e[0] == 'end'], [])
        summary = panel.live['summary']
        self.assertGreater(summary['cliques_sem_peixe'], 0)
        self.assertLess(summary['sensibilidade'], 1.0)
        self.assertGreaterEqual(world.caught, 3)
        self.assertEqual(panel.live.get('learned'), summary['sensibilidade'])

    def test_never_takes_players_or_npcs_for_the_bobber(self):
        # 06/12 03:49: "ta pegando o target de outras coisas: players, npcs".
        world = FishWorld(npcs=[(330, 200), (520, 240), (420, 140)], click_to_move=1)
        api, events, panel, _ = self.run_world(world, 80)
        self.assertEqual(world.npc_clicks, 0)
        self.assertEqual(world.walked, 0)
        self.assertGreaterEqual(world.caught, 3)

    def test_walking_right_after_a_click_is_stopped(self):
        # 04:59: o jogo confirmou "boia", mas o clique caiu fora (a boia sumiu no instante) e o personagem andou.
        # Rede de segurança: um toque em "andar para trás" (S) cancela o movimento.
        import prototype.fishui as fu
        world = FishWorld(click_to_move=1)
        with patch.object(fu, 'under_mouse', lambda *a, **k: 'boia'), \
                patch('prototype.fish_vision.BobberDetector.click_points', lambda self: [(100, 380)]):
            api, events, panel, _ = self.run_world(world, 25)
        self.assertGreaterEqual(world.walked, 1)
        self.assertEqual(world.stopped_walks, world.walked)

    def test_old_addon_is_asked_to_update_before_fishing(self):
        world = FishWorld(new_addon=False)
        api, events, panel, _ = self.run_world(world, 5)
        self.assertEqual(world.casts, 0)
        self.assertIn('Atualize o addon', [e for e in events if e[0] == 'end'][0][1])

    def test_dry_run_never_clicks(self):
        world = FishWorld()
        api, events, panel, _ = self.run_world(world, 30, dry_run=True)
        self.assertEqual(world.clicks, [])
        self.assertEqual(world.casts, 1)
        ends = [e for e in events if e[0] == 'end']
        self.assertTrue(ends and ends[0][1].startswith('CONCLUÍDO'), ends)

    def test_missing_auto_loot_blocks_start(self):
        world = FishWorld()
        original = world.frame

        def frame():
            image = original()
            image.paste(render(packet(heartbeat=world.heartbeat, flags=0, caps=32 | 128, auto_loot=0)), (0, 0))
            return image
        world.frame = frame
        api, events, _, _ = self.run_world(world, 5)
        self.assertEqual(world.casts, 0)
        self.assertIn('Saque automático', [e for e in events if e[0] == 'end'][0][1])


if __name__ == '__main__':
    unittest.main()


class FishKeyTests(unittest.TestCase):
    def test_accepts_bar_keys_and_explains_rejection(self):
        from prototype.windows import parse_key
        self.assertEqual(parse_key('0'), 0x30)
        self.assertEqual(parse_key(' - '), 0xBD)
        self.assertEqual(parse_key('='), 0xBB)
        self.assertEqual(parse_key('num 1'), 0x61)
        with self.assertRaises(ValueError) as ctx:
            parse_key('Shift+1')
        self.assertIn('Shift+1', str(ctx.exception))


class EdgeAndCrowdTests(unittest.TestCase):
    """08/12 (Thunder Bluff, água lotada): boia na borda de cima da área, boia antiga na foto,
    lugar 'evitado' por causa de jogador e jogador atrás da boia na hora do clique."""
    AREA = (0.15, 0.40, 0.85, 0.80)          # borda de cima em y=180

    def find_twice(self, det, frame1, frame2):
        det.find(frame1)
        return det.find(frame2)

    def test_bobber_just_above_the_marked_area_is_found(self):
        det = BobberDetector(area=self.AREA)
        det.begin(water(1))
        f1, f2 = water(2), water(3)
        for f in (f1, f2):
            draw_bobber(f, 400, 172)              # 8 px acima da linha amarela
        found = self.find_twice(det, f1, f2)
        self.assertTrue(found)
        self.assertLess(abs(found[0].y-165), 15)

    def test_wider_search_level_reaches_farther_casts(self):
        det = BobberDetector(area=self.AREA)
        det.begin(water(1))
        f1, f2 = water(2), water(3)
        for f in (f1, f2):
            draw_bobber(f, 400, 120)              # bem acima: nível 0 não alcança
        self.assertFalse(self.find_twice(det, f1, f2))
        det.level = 2
        det.begin(water(1))
        self.assertTrue(self.find_twice(det, f1, f2))

    def test_old_bobber_in_the_photo_does_not_hide_the_new_one(self):
        det = BobberDetector(area=self.AREA)
        before = water(1)
        draw_bobber(before, 400, 300)             # boia antiga ainda na água na hora da foto
        old = SimpleNamespace(x=400, y=292, half=20)
        det.begin(before, forget=old)
        f1, f2 = water(2), water(3)
        for f in (f1, f2):
            draw_bobber(f, 404, 302)              # a nova cai quase no mesmo lugar
        self.assertTrue(self.find_twice(det, f1, f2))
        det2 = BobberDetector(area=self.AREA)
        det2.begin(before)                        # sem esquecer a antiga: não acha (era o erro)
        self.assertFalse(self.find_twice(det2, f1, f2))

    def test_player_avoid_spot_is_small_and_short(self):
        det = BobberDetector(area=self.AREA)
        det.reject(SimpleNamespace(x=380, y=290), unit=True, now=0)
        det.begin(water(1), now=1)
        f1, f2 = water(2), water(3)
        for f in (f1, f2):
            draw_bobber(f, 420, 300)              # 40 px do jogador: antes ficava "evitado" por 90 s
        self.assertTrue(self.find_twice(det, f1, f2))
        det.begin(water(1), now=30)
        self.assertEqual(det.avoid, [])           # esquecido depois de 25 s


class ClickBehindPlayerTests(unittest.TestCase):
    def test_tries_the_cork_when_a_player_is_behind_the_feather(self):
        from prototype import fishui
        det = BobberDetector()
        det.begin(water(1))
        det.lock(SimpleNamespace(x=400, y=200, half=24, box=(376, 176, 424, 224)))
        clicks, moves = [], []
        api = SimpleNamespace(move_cursor=lambda h, x, y: moves.append((x, y)),
                              click_at=lambda h, x, y, stop, settle=0: clicks.append((x, y)))
        app = SimpleNamespace(windows_api=api, stop_event=threading.Event())
        # Jogador atrás da pena (meio da boia); a rolha, 8 px abaixo, é a boia.
        answers = lambda *a, **k: 'boia' if moves[-1][1] > 200 else 'unidade'
        with patch.object(fishui, 'under_mouse', side_effect=answers):
            result = fishui.execute(app, 1, 'click', '0', det, None, hover={}, reader=SimpleNamespace(box=(0, 0, 1, 1)))
        self.assertTrue(result.get('confirmado_pelo_jogo'), result)
        self.assertEqual(len(clicks), 1)
        self.assertGreater(clicks[0][1], 200)
        self.assertEqual(result['embaixo_do_mouse'][0], 'unidade')
