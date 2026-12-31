"""0.7.8: vender o lixo quando a bolsa enche (pedido do usuário em 21/11).

Fluxo: bolsas cheias -> ponto seguro -> caminho gravado -> vendedor -> macro seleciona
-> Interagir abre a janela -> o addon vende cinzas/brancos e conserta -> volta à rota.
"""
import tempfile, unittest
from pathlib import Path
from types import SimpleNamespace

from prototype.simulator import World, Mob, SimConfig, run
from prototype.navigation import Route, VendorRecorder
from prototype.grind import GrindPolicy, GrindSettings
from prototype.survival import SurvivalSettings
from prototype import nav_strip as ns
from tests.test_grind import route

VENDOR_AT = (-40.0, -30.0)


def vendor_route():
    r = route()
    r.vendor_path = [(-20.0, -8.0), (-30.0, -18.0)]
    r.vendor = VENDOR_AT
    r.validate()
    return r


def mobs(n=4):
    spots = [(32, 6), (62, 22), (30, 34), (8, 28), (60, 2)]
    return [Mob(i+1, pos=spots[i]) for i in range(n)]


def play(world_mobs, cfg=None, r=None, limit=400, **kw):
    cfg = cfg or SimConfig(tab_cone=1.2, vendor_api=True, free_bags=3, junk_per_loot=1)
    w = World(world_mobs+[Mob(900, npc_id=3934, pos=VENDOR_AT, friendly=True, level=30, reaction=5)], cfg, target=0)
    policy = GrindPolicy(r or vendor_route(), GrindSettings(survival=SurvivalSettings(food_key='8'), **{'sell_below': 1, **kw}))
    from prototype.transitions import TransitionRecorder
    return run(policy, w, limit=limit, recorder=TransitionRecorder(keep=5000)), policy, w


def reasons(result):
    return [t['motivo'] for t in result.transitions]


class VendorTripTests(unittest.TestCase):
    def test_full_bags_go_sell_and_come_back_to_farm(self):
        r, policy, w = play(mobs(4))
        self.assertGreaterEqual(w.sales, 1, reasons(r)[-15:])
        self.assertEqual(policy.sales, w.sales)
        self.assertTrue(any('Indo ao vendedor' in m for m in reasons(r)))
        self.assertTrue(any('voltando para a rota' in m for m in reasons(r)))
        skinned = [t for t, m in w.mobs.items() if not m.friendly and m.skinned]
        self.assertEqual(len(skinned), 4, 'continuou farmando e não perdeu esfola por falta de espaço')
        self.assertNotIn(900, [t for _, a, t in r.actions if a == 'attack'], 'nunca ataca o vendedor')

    def test_old_addon_falls_back_to_safe_point(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=False, free_bags=1, junk_per_loot=1)
        r, policy, w = play(mobs(2), cfg)
        self.assertEqual(r.final.state, 'PONTO SEGURO')
        self.assertIn('Atualize o addon', r.final.reason)

    def test_missing_macro_tells_what_to_type(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, vendor_key=False, free_bags=1, junk_per_loot=1)
        r, policy, w = play(mobs(2), cfg)
        self.assertIn('/stf vendedor', r.final.reason)

    def test_route_without_vendor_keeps_old_behaviour(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=1, junk_per_loot=1)
        r, policy, w = play(mobs(2), cfg, r=route())
        self.assertEqual(r.final.state, 'PONTO SEGURO')
        self.assertTrue(r.final.reason.startswith('Bolsas cheias. Voltando') or 'Bolsas cheias.' in r.final.reason)

    def test_option_off_keeps_old_behaviour(self):
        r, policy, w = play(mobs(3), use_vendor=False)
        self.assertEqual(w.sales, 0)
        self.assertEqual(r.final.state, 'PONTO SEGURO')

    def test_blocked_sale_stops_with_clear_message(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=1, junk_per_loot=1, sell_blocked=True)
        r, policy, w = play(mobs(2), cfg)
        self.assertTrue(r.final.stop)
        self.assertIn('bloqueou o addon', r.final.reason)

    def test_bags_still_full_after_selling_stops_at_vendor(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=2, junk_per_loot=0, leather_per_skin=1)
        r, policy, w = play(mobs(3), cfg)
        self.assertEqual(r.final.state, 'VENDEDOR')
        self.assertIn('continuam cheias', r.final.reason)

    def test_attacked_on_the_way_defends_then_sells(self):
        ms = mobs(2)+[Mob(7, pos=(-24, -10), aggro_at=-1.0)]
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=2, junk_per_loot=1)
        r, policy, w = play(ms, cfg)
        self.assertGreaterEqual(w.sales, 1, reasons(r)[-12:])


class RouteVendorDataTests(unittest.TestCase):
    def test_save_and_load_keep_vendor(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = vendor_route().save(tmp)
            loaded = Route.load(path)
        self.assertEqual(loaded.vendor, VENDOR_AT)
        self.assertEqual(len(loaded.vendor_path), 2)

    def test_old_route_file_loads_without_vendor(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = route().save(tmp)
            text = path.read_text(encoding='utf-8').replace('"vendor": null,', '').replace('"vendor_path": [],', '')
            path.write_text(text, encoding='utf-8')
            self.assertIsNone(Route.load(path).vendor)

    def test_vendor_jump_is_rejected(self):
        r = route()
        r.vendor = (-200.0, 0.0)
        with self.assertRaisesRegex(ValueError, 'vendedor'):
            r.validate()

    def test_recorder_must_start_at_safe_point(self):
        rec = VendorRecorder(route())
        with self.assertRaisesRegex(ValueError, 'ponto seguro'):
            rec.add((100.0, 100.0), 1411)

    def test_recorder_builds_path(self):
        rec = VendorRecorder(route())
        for x in range(-10, -45, -2):
            rec.add((float(x), float(x+10)), 1411)
        r = rec.finish((-44.0, -34.0))
        self.assertGreater(len(r.vendor_path), 2)
        self.assertEqual(r.vendor, (-44.0, -34.0))

    def test_nav_packet_roundtrip(self):
        nav = ns.NavPacket(caps=ns.POSITION | ns.VENDOR, vendor_state=ns.MERCHANT_OPEN | ns.AUTO_SELL,
                           vendor_vk=118, vendor_seq=7)
        back = ns.from_values(ns.to_values(nav))
        self.assertTrue(back.vendor(ns.MERCHANT_OPEN))
        self.assertEqual((back.vendor_vk, back.vendor_seq), (118, 7))
        self.assertFalse(ns.from_values(ns.to_values(ns.NavPacket(vendor_state=1))).vendor(ns.MERCHANT_OPEN))


class ExecuteVendorKeyTests(unittest.TestCase):
    def test_vendor_action_presses_macro_key(self):
        from prototype.routeui import execute
        from prototype.windows import KEYS
        pressed = []
        api = SimpleNamespace(tap=lambda key, hwnd, stop: pressed.append(key))
        app = SimpleNamespace(windows_api=api, stop_event=None, log=SimpleNamespace(info=lambda *a: None))
        names = {vk: n for n, vk in KEYS.items()}
        packet = SimpleNamespace(interact_vk=70, next_vk=9, back_vk=83, last_vk=71, focus_set_vk=0, focus_get_vk=0)
        execute(app, 1, 'vendor', packet, ns.NavPacket(vendor_vk=118), names, {})
        self.assertEqual(pressed, ['F7'])


class PanelVendorTests(unittest.TestCase):
    def test_mark_vendor_saves_into_selected_route(self):
        from unittest.mock import patch
        from prototype import routeui
        W = routeui.tk.Frame

        class Combo(dict):
            def __init__(self, *a, **k):
                super().__init__()
            def pack(self, *a, **k):
                pass
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            route().save(data)
            notes = []
            app = SimpleNamespace(data=data, profile={}, root=W(), label=lambda *a, **k: routeui.tk.Label(),
                                  button=lambda *a, **k: routeui.tk.Button(), notify=notes.append, reason=routeui.tk.Label(),
                                  busy=lambda: False)
            ui = SimpleNamespace(card=lambda *a, **k: W(), hint=lambda *a, **k: None, field=lambda *a, **k: None)
            with patch.object(routeui.ttk, 'Combobox', Combo):
                panel = routeui.RoutePanel(app, ui, W())
            panel.vars['route'].set('t')
            panel.recorder = VendorRecorder(panel.selected_route())
            for x in range(-10, -45, -2):
                panel.recorder.add((float(x), float(x+10)), 1411)
            panel.last_nav = ns.NavPacket(x=-44.0, y=-34.0)
            panel.mark_vendor()
            self.assertEqual(notes, [])
            self.assertEqual(Route.load(data/'rotas'/'t.json').vendor, (-44.0, -34.0))
            panel.remove_vendor()
            self.assertIsNone(Route.load(data/'rotas'/'t.json').vendor)


if __name__ == '__main__':
    unittest.main()


class VendorEndToEndTests(unittest.TestCase):
    def test_runner_reads_vendor_state_from_screen_and_presses_macro_key(self):
        """Faixa de pixels real (addon -> imagem -> leitura) até a venda e a volta."""
        import logging, queue, threading
        from dataclasses import replace
        from unittest.mock import patch
        from prototype.routeui import run_grind, DEFAULT_ROUTE
        from prototype.profiles import druid_bear
        from tests.test_route_end_to_end import FakeWindows

        world = World(mobs(3)+[Mob(900, npc_id=3934, pos=VENDOR_AT, friendly=True, level=30, reaction=5),
                               Mob(901, npc_id=3320, pos=BANK_AT, friendly=True, service='bank', level=30, reaction=5)],
                      SimConfig(tab_cone=1.2, vendor_api=True, free_bags=3, junk_per_loot=1, leather_per_skin=1),
                      target=0)

        class Api(FakeWindows):
            KEYMAP = {**FakeWindows.KEYMAP, 'F7': 'vendor', 'F9': 'bank'}
        api = Api(world)

        class FiniteEvent(threading.Event):
            def wait(self, timeout=None):
                world.tick(.15)
                if world.now > 260:
                    self.set()
                return self.is_set()

        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            r = bank_route()
            r.name = 'v'
            path = r.save(data)
            log = logging.getLogger('vendor-e2e'); log.disabled = True
            app = SimpleNamespace(data=data, events=queue.Queue(), stop_event=FiniteEvent(), log=log, windows_api=api)
            profile = druid_bear()
            profile.update(geometry=[0, 0, 216, 24], telemetry_box=[0, 0, 216, 18],
                           route={**DEFAULT_ROUTE, 'food_key': '8', 'sell_below': 1})
            profile['keys']['attack'] = '5'
            profile['automatic'] = {'cast_interval': 1.0}

            class Screen:
                def __enter__(self): return self
                def __exit__(self, *a): pass
            with patch.dict('sys.modules', {'mss': SimpleNamespace(mss=Screen)}), \
                    patch('prototype.routeui.time.monotonic', side_effect=lambda: world.now), \
                    patch('prototype.routeui.observe',
                          side_effect=lambda f, p, d, t, *a: replace(world.observation(), timestamp=t)):
                run_grind(app, 1, profile, path)
        self.assertIn(('tap', 'F7'), api.pressed)
        self.assertIn(('tap', 'F9'), api.pressed)
        self.assertGreaterEqual(world.sales, 1)
        self.assertGreaterEqual(world.deposits, 1)
        self.assertEqual(sum(1 for t, m in world.mobs.items() if m.skinned), 3)


# ---------------------------------------------------------------- 0.7.9: banco
BANK_AT = (-60.0, -10.0)


def bank_route(vendor=True):
    r = vendor_route() if vendor else route()
    r.bank_path = [(-25.0, 0.0), (-40.0, -5.0)]
    r.bank = BANK_AT
    r.validate()
    return r


def play_bank(world_mobs, cfg=None, r=None, limit=500, world_cls=World, **kw):
    cfg = cfg or SimConfig(tab_cone=1.2, vendor_api=True, free_bags=3, junk_per_loot=1, leather_per_skin=1)
    npcs = [Mob(900, npc_id=3934, pos=VENDOR_AT, friendly=True, level=30, reaction=5),
            Mob(901, npc_id=3320, pos=BANK_AT, friendly=True, service='bank', level=30, reaction=5)]
    w = world_cls(world_mobs+npcs, cfg, target=0)
    policy = GrindPolicy(r or bank_route(), GrindSettings(survival=SurvivalSettings(food_key='8'), **{'sell_below': 1, **kw}))
    return run(policy, w, limit=limit), policy, w


class BankTripTests(unittest.TestCase):
    def test_sell_then_bank_leather_then_back_to_farm(self):
        r, policy, w = play_bank(mobs(4))
        self.assertGreaterEqual(w.sales, 1, reasons(r)[-12:])
        self.assertGreaterEqual(w.deposits, 1, reasons(r)[-12:])
        self.assertEqual(policy.deposits, w.deposits)
        self.assertEqual(sum(1 for m in w.mobs.values() if m.skinned), 4)
        order = [m for m in reasons(r) if m.startswith(('Bolsas', 'Só 1', 'Vendido', 'Guardado'))]
        self.assertTrue(any('Indo ao banco' in m for m in reasons(r)))
        # Banco sempre depois de vender (a lista de motivos guarda só os últimos; confere em cada ida).
        self.assertTrue(all('Vendido' in m for m in order if 'Indo ao banco' in m), order)

    def test_bank_only_route(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=3, junk_per_loot=0, leather_per_skin=1)
        r, policy, w = play_bank(mobs(3), cfg, r=bank_route(vendor=False))
        self.assertEqual(w.sales, 0)
        self.assertGreaterEqual(w.deposits, 1)
        self.assertEqual(sum(1 for m in w.mobs.values() if m.skinned), 3)

    def test_without_bank_leather_only_bags_stop_after_selling(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=2, junk_per_loot=0, leather_per_skin=1)
        r, policy, w = play_bank(mobs(3), cfg, use_bank=False)
        self.assertIn('continuam cheias', r.final.reason)

    def test_bank_full_stops_with_message(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=2, junk_per_loot=0, leather_per_skin=1,
                        bank_full=True)
        r, policy, w = play_bank(mobs(3), cfg, r=bank_route(vendor=False))
        self.assertTrue(r.final.stop)
        self.assertIn('banco está cheio', r.final.reason)

    def test_bank_in_another_zone_does_not_stop_the_trip(self):
        from dataclasses import replace as dc_replace

        class CityWorld(World):
            def nav_packet(self):
                nav = super().nav_packet()
                return dc_replace(nav, map_id=1454) if self.pos[0] < -35 else nav
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=3, junk_per_loot=0, leather_per_skin=1)
        r, policy, w = play_bank(mobs(3), cfg, r=bank_route(vendor=False), world_cls=CityWorld)
        self.assertGreaterEqual(w.deposits, 1, reasons(r)[-8:])
        self.assertFalse(any('outro mapa' in m for m in reasons(r)))

    def test_route_save_load_and_recorder_for_bank(self):
        with tempfile.TemporaryDirectory() as tmp:
            loaded = Route.load(bank_route().save(tmp))
        self.assertEqual(loaded.bank, BANK_AT)
        rec = VendorRecorder(route(), kind='bank')
        for x in range(-10, -62, -3):
            rec.add((float(x), 0.0), 1454)        # outra zona: permitido
        r = rec.finish((-62.0, 0.0))
        self.assertEqual(r.bank, (-62.0, 0.0))
        self.assertIsNone(r.vendor)

    def test_nav_bank_fields_roundtrip_and_old_addon_keeps_strafe(self):
        nav = ns.NavPacket(caps=ns.POSITION | ns.BANK, jump_vk=32, bank_vk=120,
                           bank_state=ns.BANK_OPEN | ns.DEPOSITED, bank_seq=5)
        back = ns.from_values(ns.to_values(nav))
        self.assertEqual((back.bank_vk, back.bank_seq, back.jump_vk), (120, 5, 32))
        self.assertTrue(back.bank(ns.DEPOSITED))
        old = ns.from_values(ns.to_values(ns.NavPacket(caps=ns.POSITION, jump_vk=32, strafe_left_vk=81)))
        self.assertEqual((old.strafe_left_vk, old.bank_vk), (81, 0))

    def test_bank_action_presses_bank_macro_key(self):
        from prototype.routeui import execute
        from prototype.windows import KEYS
        pressed = []
        api = SimpleNamespace(tap=lambda key, hwnd, stop: pressed.append(key))
        app = SimpleNamespace(windows_api=api, stop_event=None, log=SimpleNamespace(info=lambda *a: None))
        packet = SimpleNamespace(interact_vk=70, next_vk=9, back_vk=83, last_vk=71, focus_set_vk=0, focus_get_vk=0)
        execute(app, 1, 'bank', packet, ns.NavPacket(bank_vk=120), {vk: n for n, vk in KEYS.items()}, {})
        self.assertEqual(pressed, ['F9'])

    def test_panel_marks_bank(self):
        from unittest.mock import patch
        from prototype import routeui
        W = routeui.tk.Frame

        class Combo(dict):
            def __init__(self, *a, **k):
                super().__init__()
            def pack(self, *a, **k):
                pass
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            route().save(data)
            notes = []
            app = SimpleNamespace(data=data, profile={}, root=W(), label=lambda *a, **k: routeui.tk.Label(),
                                  button=lambda *a, **k: routeui.tk.Button(), notify=notes.append, reason=routeui.tk.Label(), busy=lambda: False)
            ui = SimpleNamespace(card=lambda *a, **k: W(), hint=lambda *a, **k: None, field=lambda *a, **k: None)
            with patch.object(routeui.ttk, 'Combobox', Combo):
                panel = routeui.RoutePanel(app, ui, W())
            panel.vars['route'].set('t')
            panel.recorder = VendorRecorder(panel.selected_route(), kind='bank')
            for x in range(-10, -62, -3):
                panel.recorder.add((float(x), 0.0), 1454)
            panel.last_nav = ns.NavPacket(x=-62.0, y=0.0)
            panel.mark_service('vendor')
            self.assertTrue(notes, 'botão errado avisa')
            panel.mark_service('bank')
            self.assertEqual(Route.load(data/'rotas'/'t.json').bank, (-62.0, 0.0))
            panel.remove_service('bank')
            self.assertIsNone(Route.load(data/'rotas'/'t.json').bank)


class SellTimingTests(unittest.TestCase):
    """22/11: sessão de 2 h acabou sem passar no vendedor (bolsas grandes nunca encheram)."""

    def test_goes_to_sell_when_few_slots_remain(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=6, junk_per_loot=1)
        r, policy, w = play(mobs(3), cfg, sell_below=4)
        self.assertGreaterEqual(w.sales, 1)
        self.assertTrue(any('espaço(s) livre(s)' in m for m in reasons(r)))

    def test_session_end_sells_before_stopping(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=20, junk_per_loot=1)
        r, policy, w = play(mobs(2), cfg, max_hours=0.05)
        self.assertEqual(w.sales, 1, reasons(r)[-6:])
        self.assertTrue(r.final.stop)
        self.assertIn('Sessão encerrada aqui', r.final.reason)

    def test_session_end_without_vendor_option_stops_at_safe_point(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=20, junk_per_loot=1)
        r, policy, w = play(mobs(2), cfg, max_hours=0.05, sell_at_end=False)
        self.assertEqual(w.sales, 0)
        self.assertEqual(r.final.state, 'PONTO SEGURO')


class NothingSoldTests(unittest.TestCase):
    """22/11 17h: 86 'vendas' seguidas sem vender nada (o addon não achava preço dos itens)."""

    def test_stops_instead_of_looping_when_nothing_is_sold(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, free_bags=6, junk_per_loot=1, sells_nothing=True)
        r, policy, w = play(mobs(3), cfg, sell_below=4)
        self.assertTrue(r.final.stop)
        self.assertIn('Nada foi vendido', r.final.reason)
        self.assertEqual(policy.sales, 1)


class CraftLightLeatherTests(unittest.TestCase):
    """30/11: no vendedor, fabricar Light Leather com Ruined Leather Scraps (3 -> 1)."""

    def test_crafts_after_selling_and_frees_bag_space(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, craft_api=True, free_bags=3, junk_per_loot=1, scraps=6)
        r, policy, w = play(mobs(3), cfg)
        self.assertEqual(policy.crafts, 1, reasons(r)[-10:])
        crafted = [e for e in w.events if e['event'] == 'crafted']
        self.assertEqual(crafted[0]['freed'], 4)
        presses = [a for _, a, _ in r.actions if a == 'craft']
        self.assertEqual(len(presses), 2, 'abre a Couraria e depois fabrica')
        sold_at = next(i for i, m in enumerate(reasons(r)) if 'Fabricando Light Leather com' in m)
        self.assertTrue(any('Vendido' in m or 'voltando para a rota' in m for m in reasons(r)[sold_at:]))
        self.assertEqual(sum(1 for m in w.mobs.values() if m.skinned), 3)

    def test_leaves_animal_form_to_craft_and_shifts_back_before_farming(self):
        """14/12: em forma animal o jogo recusa fabricar. 16/12: depois volta para Felino."""
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, craft_api=True, form_api=True, soft_api=True,
                        free_bags=3, junk_per_loot=1, scraps=6)
        r, policy, w = play(mobs(3), cfg)
        self.assertEqual(policy.crafts, 1, reasons(r)[-10:])
        presses = [a for _, a, _ in r.actions if a == 'craft']
        self.assertEqual(len(presses), 3, 'abre, fabrica (saindo da forma) e volta à forma')
        self.assertTrue(w.in_form)
        self.assertTrue(any('De volta à forma animal' in m for m in reasons(r)))
        self.assertEqual(sum(1 for m in w.mobs.values() if m.skinned), 3)

    def test_no_scraps_skips_crafting(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, craft_api=True, free_bags=3, junk_per_loot=1, scraps=0)
        r, policy, w = play(mobs(3), cfg)
        self.assertEqual(policy.crafts, 0)
        self.assertNotIn('craft', [a for _, a, _ in r.actions])

    def test_option_off_or_old_addon_never_crafts(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, craft_api=True, free_bags=3, junk_per_loot=1, scraps=6)
        r, policy, w = play(mobs(3), cfg, use_craft=False)
        self.assertEqual(policy.crafts, 0)
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, craft_api=False, free_bags=3, junk_per_loot=1, scraps=6)
        r, policy, w = play(mobs(3), cfg)
        self.assertNotIn('craft', [a for _, a, _ in r.actions])

    def test_nav_craft_fields_roundtrip_keep_creature(self):
        nav = ns.NavPacket(caps=ns.POSITION | ns.CRAFT, creature=1, craft_state=ns.CRAFT_OPEN, craft_vk=121, craft_seq=9)
        back = ns.from_values(ns.to_values(nav))
        self.assertEqual((back.creature, back.craft_vk, back.craft_seq), (1, 121, 9))
        self.assertTrue(back.craft(ns.CRAFT_OPEN))


# ---------------------------------------------------------------- 0.7.13: correio
MAIL_AT = (-34.0, -24.0)


def mail_route(vendor=True):
    r = vendor_route() if vendor else route()
    r.mail_path = [(-20.0, -8.0), (-28.0, -17.0)]
    r.mail = MAIL_AT
    r.validate()
    return r


def play_mail(world_mobs, cfg=None, r=None, limit=500, box_at=(-36.5, -26.5), **kw):
    cfg = cfg or SimConfig(tab_cone=1.2, vendor_api=True, mail_api=True, free_bags=3, junk_per_loot=1,
                           leather_per_skin=1)
    npcs = [Mob(900, npc_id=3934, pos=VENDOR_AT, friendly=True, level=30, reaction=5),
            Mob(902, npc_id=0, pos=box_at, friendly=True, service='mail', level=1, reaction=5)]
    w = World(world_mobs+npcs, cfg, target=0)
    policy = GrindPolicy(r or mail_route(), GrindSettings(survival=SurvivalSettings(food_key='8'),
                                                          **{'sell_below': 1, **kw}))
    return run(policy, w, limit=limit), policy, w


class MailTripTests(unittest.TestCase):
    """30/11: mandar o couro pelo correio para outro personagem em vez de ir ao banco."""

    def test_sell_then_mail_leather_then_back_to_farm(self):
        r, policy, w = play_mail(mobs(4))
        self.assertGreaterEqual(w.sales, 1, reasons(r)[-12:])
        self.assertGreater(w.mailed, 0, reasons(r)[-12:])
        self.assertEqual(policy.mails, len([e for e in w.events if e['event'] == 'mailed']))
        self.assertEqual(sum(1 for m in w.mobs.values() if m.skinned), 4)
        acts = [a for _, a, _ in r.actions]
        first_mail = acts.index('mail')
        self.assertIn('interact', acts[first_mail:], 'limpa o alvo e usa a Tecla de interação')

    def test_wrong_name_stops_with_message(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, mail_api=True, free_bags=2, junk_per_loot=0,
                        leather_per_skin=1, mail_error=True)
        r, policy, w = play_mail(mobs(3), cfg, r=mail_route(vendor=False))
        self.assertTrue(r.final.stop)
        self.assertIn('/stf correio', r.final.reason)

    def test_old_addon_says_to_update(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, mail_api=False, free_bags=2, junk_per_loot=0,
                        leather_per_skin=1)
        r, policy, w = play_mail(mobs(2), cfg, r=mail_route(vendor=False))
        self.assertIn('Atualize o addon (0.7.13)', r.final.reason)

    def test_mail_off_keeps_vendor_only(self):
        r, policy, w = play_mail(mobs(3), use_mail=False)
        self.assertEqual(w.mailed, 0)

    def test_nav_mail_fields_keep_classification(self):
        nav = ns.NavPacket(caps=ns.POSITION | ns.MAIL, classification=2, mail_state=ns.MAIL_OPEN, mail_vk=122, mail_seq=3)
        back = ns.from_values(ns.to_values(nav))
        self.assertEqual((back.classification, back.mail_vk, back.mail_seq), (2, 122, 3))
        self.assertTrue(back.mail(ns.MAIL_OPEN))

    def test_route_keeps_mail_point(self):
        with tempfile.TemporaryDirectory() as tmp:
            loaded = Route.load(mail_route().save(tmp))
        self.assertEqual(loaded.mail, MAIL_AT)


class KeepServicesTests(unittest.TestCase):
    """03/12: a rota-1 foi regravada com o mesmo nome e perdeu vendedor e correio."""

    def test_resaving_route_keeps_vendor_and_mail(self):
        from prototype.navigation import keep_services
        old = mail_route()
        new = route()
        kept, lost = keep_services(new, old)
        self.assertEqual(set(kept), {'vendor', 'mail'})
        self.assertEqual(new.vendor, VENDOR_AT)
        self.assertEqual(new.mail, MAIL_AT)
        new.validate()

    def test_moved_safe_point_drops_paths_and_says_so(self):
        from prototype.navigation import keep_services
        old = mail_route()
        new = route()
        new.safe = (new.safe[0]+50, new.safe[1])
        kept, lost = keep_services(new, old)
        self.assertEqual(kept, [])
        self.assertEqual(set(lost), {'vendor', 'mail'})
        self.assertIsNone(new.vendor)

    def test_panel_save_keeps_services(self):
        from unittest.mock import patch
        from prototype import routeui
        from prototype.navigation import RouteRecorder
        W = routeui.tk.Frame

        class Combo(dict):
            def __init__(self, *a, **k):
                super().__init__()
            def pack(self, *a, **k):
                pass
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            saved = mail_route()
            saved.name = 't'
            saved.save(data)
            app = SimpleNamespace(data=data, profile={}, root=W(), label=lambda *a, **k: routeui.tk.Label(),
                                  button=lambda *a, **k: routeui.tk.Button(), notify=lambda m: None, reason=routeui.tk.Label(), busy=lambda: False)
            ui = SimpleNamespace(card=lambda *a, **k: W(), hint=lambda *a, **k: None, field=lambda *a, **k: None)
            with patch.object(routeui.ttk, 'Combobox', Combo):
                panel = routeui.RoutePanel(app, ui, W())
            fresh = route()
            panel.recorder = RouteRecorder('t')
            panel.recorder.route = fresh
            panel.name.set('t')
            panel.save_route()
            loaded = Route.load(data/'rotas'/'t.json')
            self.assertEqual(loaded.vendor, VENDOR_AT)
            self.assertEqual(loaded.mail, MAIL_AT)
            self.assertIn('Mantidos', panel.status_text)


class ErrandButtonTests(unittest.TestCase):
    """03/12: botões 'Ir ao ponto seguro / vendedor / correio'."""

    def run_errand(self, errand, cfg=None, r=None, mobs_list=None):
        cfg = cfg or SimConfig(tab_cone=1.2, vendor_api=True, mail_api=True, free_bags=10, leather_per_skin=1)
        npcs = [Mob(900, npc_id=3934, pos=VENDOR_AT, friendly=True, level=30, reaction=5),
                Mob(902, npc_id=0, pos=(-36.5, -26.5), friendly=True, service='mail', level=1, reaction=5)]
        w = World((mobs_list or [])+npcs, cfg, target=0)
        w.junk, w.bags = 3, 7
        w.leather, w.bags = 2, 5
        policy = GrindPolicy(r or mail_route(), GrindSettings(survival=SurvivalSettings(food_key='8')), errand=errand)
        return run(policy, w, limit=200), policy, w

    def test_go_to_safe_point_and_stop(self):
        r, policy, w = self.run_errand('safe')
        self.assertEqual(r.final.state, 'PONTO SEGURO')
        self.assertTrue(r.final.stop)
        self.assertNotIn('attack', [a for _, a, _ in r.actions])

    def test_go_to_vendor_sells_and_stops_there(self):
        r, policy, w = self.run_errand('vendor')
        self.assertEqual(w.sales, 1)
        self.assertTrue(r.final.stop)
        self.assertIn('Sessão encerrada aqui', r.final.reason)
        self.assertNotIn('PATRULHA', [t['para'] for t in r.transitions])

    def test_go_to_mail_sends_and_stops_there(self):
        r, policy, w = self.run_errand('mail')
        self.assertGreater(w.mailed, 0)
        self.assertTrue(r.final.stop)
        self.assertEqual(w.sales, 0, 'só o correio')

    def test_errand_without_point_says_so(self):
        r, policy, w = self.run_errand('mail', r=vendor_route())
        self.assertTrue(r.final.stop)
        self.assertIn('não tem correio gravado', r.final.reason)

    def test_attacked_on_the_way_defends_then_keeps_the_errand(self):
        r, policy, w = self.run_errand('vendor', mobs_list=[Mob(7, pos=(-12, -4), aggro_at=-1.0)])
        self.assertEqual(w.sales, 1, reasons(r)[-8:])
        self.assertTrue(r.final.stop)


class MailSeekTests(unittest.TestCase):
    """11/12: o urso chegava ao correio de lado e a caixa não abria. O addon 0.7.24 diz se o jogo
    destaca a caixa; sem destaque o urso gira até achar."""

    def test_turns_until_the_game_highlights_the_mailbox(self):
        cfg = SimConfig(tab_cone=0.4, vendor_api=True, mail_api=True, soft_api=True, free_bags=2,
                        junk_per_loot=0, leather_per_skin=1)
        npcs_box = (-31.0, -27.0)                 # ao lado de quem chega pelo caminho
        w_mobs = mobs(3)
        r, policy, w = play_mail(w_mobs, cfg, r=mail_route(vendor=False), box_at=npcs_box)
        self.assertGreater(w.mailed, 0, reasons(r)[-10:])
        acts = [a for _, a, _ in r.actions]
        first = acts.index('mail')
        self.assertIn('turn_left:0.25', acts[first:], 'girou procurando a caixa')
        self.assertIn('interact', acts[acts.index('turn_left:0.25', first):])

    def test_mailbox_out_of_reach_explains_where_to_record(self):
        cfg = SimConfig(tab_cone=0.4, vendor_api=True, mail_api=True, soft_api=True, free_bags=2,
                        junk_per_loot=0, leather_per_skin=1)
        r, policy, w = play_mail(mobs(3), cfg, r=mail_route(vendor=False), box_at=(-60.0, -50.0))
        self.assertTrue(r.final.stop)
        self.assertIn('colado na caixa', r.final.reason)


class MailKeepsFarmingTests(unittest.TestCase):
    """12/12: depois do correio ele não voltava ao farm, e voltava em linha reta (prendia nas paredes)."""

    def test_mail_failure_with_room_in_bags_goes_back_to_the_route(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, mail_api=True, free_bags=3, junk_per_loot=1,
                        leather_per_skin=1, mail_error=True)
        r, policy, w = play_mail(mobs(4), cfg)
        text = ' '.join(reasons(r))
        self.assertIn('Seguindo sem o correio', text)
        self.assertIn('De volta à rota', text)      # e farma de novo até encher as bolsas

    def test_started_at_the_mailbox_walks_back_along_the_mail_path(self):
        npcs = [Mob(902, npc_id=0, pos=(-36.5, -26.5), friendly=True, service='mail', level=1, reaction=5)]
        w = World(mobs(2)+npcs, SimConfig(tab_cone=1.2), target=0)
        w.pos = MAIL_AT
        policy = GrindPolicy(mail_route(vendor=False), GrindSettings(survival=SurvivalSettings(food_key='8')))
        r = run(policy, w, limit=200)
        text = ' '.join(reasons(r))
        self.assertIn('voltando pelos caminhos gravados', text)
        self.assertIn('De volta à rota', text)


class MailBatchReopenTests(unittest.TestCase):
    def test_reopens_the_box_for_each_batch_until_all_leather_is_sent(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, mail_api=True, soft_api=True, mail_close_between=True,
                        free_bags=14, junk_per_loot=0, leather_per_skin=13)
        r, policy, w = play_mail(mobs(3), cfg, r=mail_route(vendor=False))
        batches = [e for e in w.events if e['event'] == 'mail_batch']
        self.assertGreaterEqual(len(batches), 1, reasons(r)[-12:])
        self.assertGreater(w.mailed, 12)
        self.assertEqual(policy.mails, len([e for e in w.events if e['event'] == 'mailed']))


class MailReopenTests(unittest.TestCase):
    """10/12: com a caixa fechada o app esperava 15 s e parava; agora abre de novo."""

    def test_mailbox_closing_before_send_reopens_it(self):
        cfg = SimConfig(tab_cone=1.2, vendor_api=True, mail_api=True, free_bags=2, junk_per_loot=0, leather_per_skin=1)
        original_apply = World.apply
        closed_once = {'done': False}

        def apply(self, action):
            out = original_apply(self, action)
            if self.mail_open and not closed_once['done']:
                closed_once['done'] = True
                self.mail_open = False          # a caixa fecha sozinha uma vez
            return out
        World.apply = apply
        try:
            r, policy, w = play_mail(mobs(3), cfg, r=mail_route(vendor=False))
        finally:
            World.apply = original_apply
        self.assertGreater(w.mailed, 0, reasons(r)[-8:])
        self.assertGreaterEqual(len([e for e in w.events if e['event'] == 'mail_open']), 2, 'abriu a caixa de novo')
