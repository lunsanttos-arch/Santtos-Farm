"""Aba Rota: gravar caminho, ponto seguro, sobrevivência, rodar a rota e rendimento."""
from dataclasses import asdict
from .focus import FocusKeeper
from .windows import FocusLost
import json
from pathlib import Path
import threading
import time
import tkinter as tk
from tkinter import ttk

from .theme import BG, PANEL, TEXT, MUTED, PURPLE, SURFACE_2, BORDER, TEAL, OK, WARN, FONT
from .navigation import Route, RouteRecorder, VendorRecorder, distance, keep_services
from .grind import GrindPolicy, GrindSettings
from .survival import SurvivalSettings
from .telemetry import TelemetryReader, PacketWatch
from .nav_strip import read_nav, POSITION
from .transitions import TransitionRecorder
from .windows import KEYS, parse_key
from .vision import save_profile, observe, validate_profile
from .diagnostic import capture_diagnostic
from . import yields, profit
from datetime import datetime

SERVICE_LABELS = {'vendor': 'vendedor', 'bank': 'banco', 'mail': 'correio'}
DEFAULT_ROUTE = {'potion_key': '', 'potion_below': 45, 'mana_potion_key': '', 'mana_potion_below': 30,
                 'flee_below': 35, 'flee_enabled': True,
                 'heal_key': '', 'food_key': '', 'rest_below': 60, 'rest_until': 95,
                 'max_hours': 2.0, 'require_known_skin': False, 'skip_elites': True, 'route': '',
                 'attack_neutral': True, 'level_above': 2, 'use_vendor': True, 'use_bank': True,
                 'sell_below': 4, 'sell_at_end': True, 'use_craft': True,
                 'use_mail': True, 'skin_found': True}


def routes_dir(app):
    path = Path(app.data)/'rotas'
    path.mkdir(parents=True, exist_ok=True)
    return path


def settings_from(config, cast_interval):
    def pct(name):
        return float(str(config[name]).replace(',', '.'))/100
    survival = SurvivalSettings(
        potion_key=config['potion_key'].strip().upper(), potion_below=pct('potion_below'),
        mana_potion_key=str(config.get('mana_potion_key', '')).strip().upper(),
        mana_potion_below=float(str(config.get('mana_potion_below', 30)).replace(',', '.'))/100,
        flee_below=pct('flee_below'), flee_enabled=bool(config['flee_enabled']),
        heal_key=config['heal_key'].strip().upper(), food_key=config['food_key'].strip().upper(),
        rest_below=pct('rest_below'), rest_until=pct('rest_until'))
    for key in (survival.potion_key, survival.mana_potion_key, survival.heal_key, survival.food_key):
        if key:
            parse_key(key)
    settings = GrindSettings(max_hours=float(str(config['max_hours']).replace(',', '.')),
                             require_known_skin=bool(config['require_known_skin']),
                             skip_elites=bool(config['skip_elites']), cast_interval=cast_interval,
                             allow_neutral=bool(config['attack_neutral']),
                             use_vendor=bool(config['use_vendor']), use_bank=bool(config['use_bank']),
                             sell_below=int(float(str(config['sell_below']).replace(',', '.'))),
                             sell_at_end=bool(config['sell_at_end']), use_craft=bool(config['use_craft']),
                             use_mail=bool(config['use_mail']), skin_found=bool(config.get('skin_found', True)),
                             level_above=int(float(str(config['level_above']).replace(',', '.'))),
                             survival=survival)
    settings.validate()
    return settings


# ------------------------------------------------------------------ executor
def run_grind(app, hwnd, profile, route_path, errand=None):
    try:
        _run_grind(app, hwnd, profile, route_path, errand)
    except Exception as exc:
        capture_diagnostic(app, profile, state='PARADO', reason=str(exc), live=True, stage='rota')
        app.log.exception('Falha na rota')
        app.events.put(('end', str(exc)))
    finally:
        try:
            app.windows_api.release()
        except Exception:
            app.log.exception('Falha ao soltar teclas')
        app.stop_event.set()
        app.events.put(('finished',))


def _run_grind(app, hwnd, profile, route_path, errand=None):
    from .autoui import load_stats
    route = Route.load(route_path)
    axis_before = route.axis
    config = {**DEFAULT_ROUTE, **profile.get('route', {})}
    settings = settings_from(config, float(profile.get('automatic', {}).get('cast_interval', 1.0)))
    stats_path = app.data/'automatic_stats-druid-bear.json'
    policy = GrindPolicy(route, settings, load_stats(stats_path), errand=errand)
    session_started = datetime.now()
    # A rota tem a própria opção de amarelos: o filtro visual segue a mesma escolha.
    vprofile = {**profile, 'targeting': {**profile.get('targeting', {}), 'attack_neutral': settings.allow_neutral}}
    reader = TelemetryReader(profile.get('telemetry_box'))
    watch = PacketWatch(limit=5.0)
    recorder = TransitionRecorder(lambda e: app.log.info(json.dumps({'event': 'transition', **e}, ensure_ascii=False)))
    names = {vk: name for name, vk in KEYS.items()}
    keys = {'attack': profile['keys']['attack'], 'potion': settings.survival.potion_key,
            'mana_potion': settings.survival.mana_potion_key,
            'heal': settings.survival.heal_key, 'food': settings.survival.food_key}
    packet = base = nav = None
    errors_since = None
    keeper = FocusKeeper(app, hwnd)
    def lost_focus():
        app.windows_api.release()
        policy.nav.forward = False
    from . import __version__, __addon_version__
    keys_logged = False
    app.log.info(json.dumps({'event': 'route_start', 'app': __version__, 'addon': __addon_version__,
                             'route': route.name, 'points': len(route.waypoints),
                             'amarelos': settings.allow_neutral, 'niveis_acima': settings.level_above,
                             'so_couro_conhecido': settings.require_known_skin}, ensure_ascii=False))
    import mss
    try:
        with mss.mss() as screen:
            while not app.stop_event.is_set():
                if app.windows_api.emergency():
                    raise RuntimeError('Rota interrompida pelo F8.')
                if not keeper.ensure(on_lost=lost_focus):
                    # 07/12: só o F8 para. Outra janela na frente: solta tudo e traz o WoW de volta.
                    app.stop_event.wait(.2)
                    continue
                now = time.monotonic()
                frame, geometry = app.windows_api.capture(hwnd, screen)
                base = observe(frame, vprofile, app.data, now, True, geometry == profile['geometry'])
                try:
                    packet = reader.read(frame, now)
                    errors_since = None
                except ValueError as exc:
                    errors_since = errors_since or now
                    if now-errors_since > 2.0:
                        raise RuntimeError(str(exc))
                    app.windows_api.release()     # nunca anda "às cegas"
                    policy.nav.forward = False
                    app.stop_event.wait(.15)
                    continue
                watch.check(packet, now)
                if watch.stale(now) > .6:
                    # O jogo engasgou: nunca anda com leitura velha. Solta o W e espera.
                    app.windows_api.release()
                    policy.nav.forward = False
                    app.stop_event.wait(.15)
                    continue
                nav = read_nav(frame, reader.box)
                if not keys_logged:
                    # 11/12: diz no registro quais atalhos o addon informou (diagnóstico).
                    keys_logged = True
                    app.log.info(json.dumps({'event': 'route_keys', 'interagir': packet.interact_vk,
                                             'tab': packet.next_vk, 'ultimo_alvo': packet.last_vk,
                                             'foco': [packet.focus_set_vk, packet.focus_get_vk],
                                             'corpos': packet.corpse_vk, 'destaque': packet.soft_api},
                                            ensure_ascii=False))
                decision = policy.step(base, packet, nav)
                recorder.record(decision, packet, base)
                app.events.put(('auto_tick', base, packet, decision, True, None))
                if decision.stop:
                    if decision.action == 'fwd_up' and nav is not None:
                        app.windows_api.key_up(names[nav.forward_vk])
                    capture_diagnostic(app, profile, packet, base, state=decision.state, reason=decision.reason,
                                       live=True, stage='rota', transitions=recorder.tail(40))
                    break
                if decision.action:
                    if app.windows_api.geometry(hwnd) != profile['geometry']:
                        raise RuntimeError('A janela do WoW mudou de tamanho ou posição.')
                    try:
                        execute(app, hwnd, decision.action, packet, nav, names, keys)
                    except FocusLost:
                        lost_focus()      # o WoW saiu da frente no meio do comando: tenta de novo depois
                app.stop_event.wait(.15)
    finally:
        if route.axis is not None and route.axis != axis_before:
            route.save(app.data)
        try:
            save_profile(stats_path, policy.stats)
        except OSError:
            app.log.exception('Não foi possível salvar estatísticas')
        app.log.info(json.dumps({'event': 'route_end', 'summary': policy.summary()}, ensure_ascii=False))
        try:
            profit.record_session(app.data, session_started, datetime.now(), policy, errand)
        except OSError:
            app.log.exception('Não foi possível gravar a sessão')


def execute(app, hwnd, action, packet, nav, names, keys):
    api, stop = app.windows_api, app.stop_event
    def name(vk, label):
        if vk not in names or vk == 0x77:
            raise RuntimeError(f'Associe uma tecla simples a {label} no WoW.')
        return names[vk]
    if action == 'fwd_down':
        api.key_down(name(nav.forward_vk, 'Andar para frente'), hwnd, stop)
    elif action == 'fwd_up':
        api.key_up(name(nav.forward_vk, 'Andar para frente'))
    elif action.startswith('turn_left:'):
        api.hold(name(nav.turn_left_vk, 'Virar à esquerda'), float(action.split(':')[1]), hwnd, stop)
    elif action.startswith('turn_right:'):
        api.hold(name(nav.turn_right_vk, 'Virar à direita'), float(action.split(':')[1]), hwnd, stop)
    elif action == 'jump':
        if nav.jump_vk in names:
            api.tap(names[nav.jump_vk], hwnd, stop)
    elif action in ('potion', 'mana_potion', 'heal', 'food', 'attack'):
        if keys.get(action):
            api.tap(keys[action], hwnd, stop)
    else:
        mapping = {'interact': packet.interact_vk, 'next': packet.next_vk, 'back': packet.back_vk,
                   'last': packet.last_vk, 'set_focus': packet.focus_set_vk, 'get_focus': packet.focus_get_vk,
                   'corpse': getattr(packet, 'corpse_vk', 0),
                   'vendor': nav.vendor_vk, 'bank': nav.bank_vk, 'craft': nav.craft_vk, 'mail': nav.mail_vk}
        if action not in mapping:
            raise RuntimeError(f'Ação desconhecida: {action}')
        api.tap(name(mapping[action], action), hwnd, stop)
    app.log.info(json.dumps({'event': 'route_action', 'action': action}, ensure_ascii=False))


# ------------------------------------------------------------------ gravação
def record_loop(app, hwnd, panel):
    import mss
    reader = TelemetryReader(app.profile.get('telemetry_box'))
    try:
        with mss.mss() as screen:
            while panel.recording and not app.stop_event.is_set():
                frame, _ = app.windows_api.capture(hwnd, screen)
                try:
                    reader.read(frame, time.monotonic())
                except ValueError:
                    panel.status_text = 'Faixa do addon não encontrada. Deixe o WoW visível.'
                    time.sleep(.3)
                    continue
                nav = read_nav(frame, reader.box)
                if nav is None or not nav.cap(POSITION):
                    panel.status_text = 'Linha de navegação ausente: instale o addon 0.7.0 e reinicie o WoW.'
                else:
                    panel.last_nav = nav
                    try:
                        panel.recorder.add((nav.x, nav.y), nav.map_id)
                    except ValueError as exc:
                        panel.status_text = str(exc)
                        if isinstance(panel.recorder, VendorRecorder):
                            # 26/12: a gravação do serviço não começou; o gravador da rota volta,
                            # senão "Salvar rota" salvava uma cópia da rota escolhida.
                            panel.recording = False
                            panel.recorder = RouteRecorder(panel.name.get())
                time.sleep(.25)
    except Exception as exc:
        app.log.exception('Falha na gravação da rota')
        panel.status_text = 'Gravação interrompida: '+str(exc)
    finally:
        panel.recording = False


# ------------------------------------------------------------------ painel
class RoutePanel:
    def __init__(self, app, ui, page):
        self.app, self.ui = app, ui
        self.recording = False
        self.recorder = RouteRecorder('rota-1')
        self.last_nav = None
        self.status_text = 'Nenhuma rota gravada nesta sessão.'
        config = {**DEFAULT_ROUTE, **app.profile.get('route', {})}
        self.vars = {k: (tk.BooleanVar(value=bool(v)) if isinstance(v, bool) else tk.StringVar(value=str(v)))
                     for k, v in config.items()}
        self.name = tk.StringVar(value='rota-1')
        self.build(page)
        app.root.after(400, self.poll)

    def build(self, page):
        """26/12 (pedido do dono): "Iniciar rota" em cima; "Preparar" e "Nova rota" logo abaixo. A gravação
        só aparece ao abrir Nova rota; depois os "Ir agora", todos os ajustes e o rendimento só em números."""
        app, ui = self.app, self.ui
        app.label(page, 'Couro: anda pela rota, luta, esfola e segue', 19, bold=True).pack(anchor='w', pady=(0, 10))

        top = ui.card(page, 'Rota')
        top.pack(fill='x', pady=(0, 12))
        row = tk.Frame(top, bg=PANEL)
        row.pack(fill='x')
        group = tk.Frame(row, bg=PANEL)
        group.pack(side='left', padx=(0, 18))
        app.label(group, 'Rota para farmar', 10, MUTED).pack(anchor='w')
        self.route_choice = ttk.Combobox(group, textvariable=self.vars['route'], state='readonly', width=22)
        self.route_choice.pack(anchor='w', pady=(6, 0))
        self.start_button = app.button(row, '▶  Iniciar rota', self.start, True)
        try:
            self.start_button.configure(font=('Segoe UI Semibold', 13), pady=12, padx=28)
        except tk.TclError:
            pass
        self.start_button.pack(side='left', anchor='s')
        row = tk.Frame(top, bg=PANEL)
        row.pack(fill='x', pady=(12, 0))
        app.button(row, '⚙  Preparar', lambda: ui.show('Preparar')).pack(side='left')
        self.new_button = app.button(row, '＋  Nova rota', self.toggle_new_route)
        self.new_button.pack(side='left', padx=8)
        app.label(row, 'F8 para tudo', 10, MUTED).pack(side='right')

        # Nova rota: fechada até o clique.
        self.new_box = tk.Frame(top, bg=PANEL)
        self.new_open = False
        box = self.new_box
        row = tk.Frame(box, bg=PANEL)
        row.pack(fill='x', pady=(14, 0))
        ui.field(row, 'Nome da rota nova', self.name, 16)
        buttons = tk.Frame(box, bg=PANEL)
        buttons.pack(fill='x', pady=(10, 0))
        self.rec_button = app.button(buttons, '●  Gravar', self.toggle_recording, True)
        self.rec_button.pack(side='left')
        app.button(buttons, '⚑  Ponto seguro aqui', self.mark_safe).pack(side='left', padx=8)
        app.button(buttons, '✓  Salvar rota', self.save_route).pack(side='left')
        app.button(buttons, 'Descartar', self.discard).pack(side='left', padx=8)
        self.status = app.label(box, self.status_text, 10, TEAL, wraplength=760, justify='left', anchor='w')
        self.status.pack(anchor='w', fill='x', pady=(8, 0))
        ui.hint(box, 'Grave andando pelo caminho e termine perto do início; marque o ponto seguro num lugar sem mobs. '
                     'Salve: a rota fica escolhida. Depois, parado no ponto seguro, grave o caminho de cada serviço '
                     'e clique em "aqui" ao chegar.')
        self.service_buttons = {}
        for kind, label, icon in (('vendor', 'vendedor', '🛒'), ('mail', 'correio', '📬'), ('bank', 'banco', '🏦')):
            buttons = tk.Frame(box, bg=PANEL)
            buttons.pack(fill='x', pady=(8, 0))
            self.service_buttons[kind] = app.button(buttons, f'●  Gravar caminho até o {label}',
                                                    lambda k=kind: self.toggle_service_recording(k))
            self.service_buttons[kind].pack(side='left')
            app.button(buttons, f'{icon}  {label.capitalize()} aqui',
                       lambda k=kind: self.mark_service(k)).pack(side='left', padx=8)
            app.button(buttons, f'Remover {label}', lambda k=kind: self.remove_service(k)).pack(side='left')
        self.vendor_button = self.service_buttons['vendor']
        ui.hint(box, 'No WoW, com o NPC no alvo: /stf vendedor, /stf banco ou /stf correio Nome Sobrenome.')

        go = ui.card(page, 'Ir agora')
        go.pack(fill='x', pady=(0, 12))
        errands = tk.Frame(go, bg=PANEL)
        errands.pack(fill='x')
        for kind, label in (('safe', '🛡  Ponto seguro'), ('vendor', '🛒  Vendedor'), ('mail', '📬  Correio'),
                            ('bank', '🏦  Banco')):
            app.button(errands, label, lambda k=kind: self.start(errand=k)).pack(side='left', padx=(0, 6))

        cfg = ui.card(page, 'Ajustes')
        cfg.pack(fill='x', pady=(0, 12))
        row = tk.Frame(cfg, bg=PANEL)
        row.pack(fill='x')
        ui.field(row, 'Sessão (horas)', self.vars['max_hours'], 5)
        ui.field(row, 'Mobs até N níveis acima', self.vars['level_above'], 4)
        ui.field(row, 'Ir vender quando sobrarem (espaços)', self.vars['sell_below'], 4)
        row = tk.Frame(cfg, bg=PANEL)
        row.pack(fill='x', pady=(10, 0))
        ui.field(row, 'Fugir abaixo (%)', self.vars['flee_below'], 4)
        ui.field(row, 'Descansar abaixo (%)', self.vars['rest_below'], 4)
        ui.field(row, 'até (%)', self.vars['rest_until'], 4)
        ui.field(row, 'Poção de vida abaixo (%)', self.vars['potion_below'], 4)
        row = tk.Frame(cfg, bg=PANEL)
        row.pack(fill='x', pady=(10, 0))
        ui.field(row, 'Tecla da poção de vida', self.vars['potion_key'], 5)
        ui.field(row, 'Tecla da cura', self.vars['heal_key'], 5)
        ui.field(row, 'Tecla da comida', self.vars['food_key'], 5)
        row = tk.Frame(cfg, bg=PANEL)
        row.pack(fill='x', pady=(10, 0))
        ui.field(row, 'Tecla da poção de mana', self.vars['mana_potion_key'], 5)
        ui.field(row, 'Mana abaixo (%)', self.vars['mana_potion_below'], 4)
        self.checks(cfg, (('Ir ao vendedor quando a bolsa encher', 'use_vendor'),
                          ('Mandar couro e tecido pelo correio', 'use_mail'),
                          ('Guardar couro e tecido no banco', 'use_bank'),
                          ('Fabricar Light Leather no vendedor', 'use_craft'),
                          ('Esfolar corpos deixados por outros jogadores', 'skin_found'),
                          ('Passar no vendedor no fim da sessão', 'sell_at_end'),
                          ('Fugir para o ponto seguro com vida baixa', 'flee_enabled'),
                          ('Atacar mobs amarelos (neutros)', 'attack_neutral'),
                          ('Ignorar elites e chefes', 'skip_elites'),
                          ('Só mobs com couro já aprendido', 'require_known_skin')))
        ui.hint(cfg, 'Deixe em branco a tecla que não usar. As poções de vida e de mana dividem a mesma espera '
                     '(2 min); a de vida tem preferência. Abaixo de 25% de vida o app sempre para.')

        yld = ui.card(page, 'Rendimento')
        yld.pack(fill='x', pady=(0, 12))
        self.yield_box = tk.Frame(yld, bg=PANEL)
        self.yield_box.pack(fill='x')
        app.button(yld, '↻  Atualizar', self.refresh_yield).pack(anchor='w', pady=(10, 0))
        self.refresh_routes()
        self.refresh_yield()

    def toggle_new_route(self):
        self.new_open = not self.new_open
        if self.new_open:
            self.new_box.pack(fill='x')
        else:
            self.new_box.pack_forget()
        self.new_button.configure(text='−  Fechar nova rota' if self.new_open else '＋  Nova rota')

    def refresh_yield(self):
        """Rendimento só em números: cada couro por dia e por sessão, e o ganho médio."""
        box = self.yield_box
        for child in box.winfo_children():
            child.destroy()
        label = self.app.label
        try:
            numbers = profit.summary(profit.load_characters(self.app), profit.load_sessions(self.app.data))
        except Exception as exc:
            label(box, str(exc), 10, MUTED, wraplength=760, justify='left').grid(row=0, column=0, sticky='w')
            return
        if not numbers:
            label(box, 'Ainda sem dias farmados. Farme, digite /reload no WoW e clique em Atualizar.', 10, MUTED
                  ).grid(row=0, column=0, sticky='w')
            return
        fmt = lambda v: f'{v:.0f}' if v >= 10 else f'{v:.1f}'.replace('.', ',')
        for col, head in enumerate(('Couro', 'por dia', 'por sessão')):
            label(box, head, 10, MUTED).grid(row=0, column=col, sticky='w' if not col else 'e', padx=(0, 28))
        for r, (name, per_day, per_session) in enumerate(numbers['rows'], start=1):
            label(box, name, 11).grid(row=r, column=0, sticky='w', padx=(0, 28), pady=1)
            label(box, fmt(per_day), 11, bold=True).grid(row=r, column=1, sticky='e', padx=(0, 28))
            label(box, fmt(per_session), 11).grid(row=r, column=2, sticky='e', padx=(0, 28))
        r = len(numbers['rows'])+1
        money = yields.money
        label(box, f'Ganho médio:  {money(numbers["gain_day"])} por dia  ·  {money(numbers["gain_session"])} por sessão',
              12, OK, bold=True).grid(row=r, column=0, columnspan=3, sticky='w', pady=(10, 0))
        sold = f' + vendas de {", ".join(numbers["sellers"])}' if numbers['sellers'] else ''
        label(box, f'Últimos {numbers["days"]} dias farmados, {numbers["sessions"]} sessões · {numbers["farm"]}{sold}. '
                   'Atualiza depois do /reload no WoW.', 9, MUTED).grid(row=r+1, column=0, columnspan=3, sticky='w')

    def fold(self, page, title, opened=False):
        """Seção recolhível: só o título aparece; um clique abre ou fecha."""
        box = tk.Frame(page, bg=PANEL, padx=18, pady=12, highlightthickness=1,
                       highlightbackground=BORDER, highlightcolor=BORDER)
        box.pack(fill='x', pady=(0, 12))
        head = tk.Label(box, text='', font=('Segoe UI Semibold', 12), fg=TEXT, bg=PANEL, cursor='hand2', anchor='w')
        head.pack(fill='x')
        body = tk.Frame(box, bg=PANEL)

        def show(open_):
            head.configure(text=('▾  ' if open_ else '▸  ') + title)
            if open_:
                body.pack(fill='x', pady=(10, 0))
            else:
                body.pack_forget()
            box.opened = open_
        head.bind('<Button-1>', lambda e: show(not box.opened))
        show(opened)
        self.folds = getattr(self, 'folds', {})
        self.folds[title] = (box, body, show)
        return body

    def checks(self, parent, items):
        """Opções em duas colunas (mais compacto que uma por linha)."""
        grid = tk.Frame(parent, bg=PANEL)
        grid.pack(fill='x', pady=(10, 0))
        grid.grid_columnconfigure(0, weight=1, uniform='checks')
        grid.grid_columnconfigure(1, weight=1, uniform='checks')
        for index, (text, key) in enumerate(items):
            box = tk.Checkbutton(grid, text=text, variable=self.vars[key], bg=PANEL, fg=TEXT, selectcolor=BG,
                                 activebackground=PANEL, activeforeground=TEXT, font=(FONT, 10), anchor='w')
            box.grid(row=index//2, column=index % 2, sticky='w', pady=3)
        return grid

    def check(self, parent, text, key):
        box = tk.Checkbutton(parent, text=text, variable=self.vars[key], bg=PANEL, fg=TEXT, selectcolor=BG,
                             activebackground=PANEL, activeforeground=TEXT, font=(FONT, 10))
        box.pack(anchor='w', pady=(8, 0))
        return box

    # ---------------------------------------------------------- ações
    def refresh_routes(self):
        names = sorted(p.stem for p in routes_dir(self.app).glob('*.json'))
        self.route_choice['values'] = names
        if names and self.vars['route'].get() not in names:
            self.vars['route'].set(names[-1])

    def poll(self):
        rec = self.recorder.route
        if self.recording or rec.waypoints:
            length = sum(distance(a, b) for a, b in zip(rec.waypoints, rec.waypoints[1:]))
            closing = ''
            if self.last_nav is not None and rec.waypoints:
                gap = distance((self.last_nav.x, self.last_nav.y), rec.waypoints[0])
                closing = f' · {gap:.0f} jd do início'
            text = (f"{'GRAVANDO · ' if self.recording else ''}{len(rec.waypoints)} pontos · {length:.0f} jardas"
                    f"{closing} · ponto seguro: {'marcado' if rec.safe else 'falta marcar'}")
            if isinstance(self.recorder, VendorRecorder):
                points = self.recorder.points
                label = SERVICE_LABELS[self.recorder.kind].upper()
                text = (f"{'GRAVANDO CAMINHO DO '+label+' · ' if self.recording else 'Caminho do '+label.lower()+': '}"
                        f"{len(points)} pontos desde o ponto seguro. Ao chegar, clique em {label.capitalize()} aqui.")
            if self.status_text.startswith(('Faixa', 'Linha', 'Você mudou', 'Gravação', 'Comece', 'O vendedor')):
                text = self.status_text
            self.status.configure(text=text, fg=WARN if 'falta' in text or 'ausente' in text else TEAL)
        else:
            self.status.configure(text=self.status_text)
        vendor_mode = isinstance(self.recorder, VendorRecorder)
        self.rec_button.configure(text='■  Parar gravação' if self.recording and not vendor_mode else '●  Gravar')
        for kind, button in self.service_buttons.items():
            active = self.recording and vendor_mode and self.recorder.kind == kind
            button.configure(text='■  Parar gravação' if active
                             else f"●  Gravar caminho até o {SERVICE_LABELS[kind]}")
        try:
            self.app.root.after(400, self.poll)
        except Exception:
            pass

    def toggle_recording(self):
        app = self.app
        if self.recording:
            self.recording = False
            return
        if app.busy():
            app.notify('Pare a operação atual antes de gravar uma rota.')
            return
        try:
            hwnd = app.selected_window()
        except Exception as exc:
            app.notify(str(exc))
            return
        self.recorder = RouteRecorder(self.name.get())
        self.status_text = 'Gravando… ande pelo caminho com o WoW na frente.'
        self.recording = True
        app.stop_event.clear()
        threading.Thread(target=record_loop, args=(app, hwnd, self), daemon=True).start()
        try:
            app.windows_api.activate(hwnd)
        except Exception:
            pass

    def selected_route(self):
        name = self.vars['route'].get()
        if not name:
            raise ValueError('Salve uma rota e escolha-a em "Rota salva" primeiro.')
        return Route.load(routes_dir(self.app)/f'{name}.json')

    def toggle_vendor_recording(self):
        return self.toggle_service_recording('vendor')

    def mark_vendor(self):
        return self.mark_service('vendor')

    def remove_vendor(self):
        return self.remove_service('vendor')

    def toggle_service_recording(self, kind):
        app = self.app
        if self.recording:
            self.recording = False
            return
        if app.busy():
            app.notify('Pare a operação atual antes de gravar.')
            return
        try:
            route = self.selected_route()
            self.recorder = VendorRecorder(route, kind=kind)
            hwnd = app.selected_window()
        except Exception as exc:
            self.recorder = RouteRecorder(self.name.get())
            app.notify(str(exc))
            return
        label = SERVICE_LABELS[kind]
        self.status_text = f'Gravando o caminho do {label} da rota "{route.name}": comece no ponto seguro.'
        self.recording = True
        app.stop_event.clear()
        threading.Thread(target=record_loop, args=(app, hwnd, self), daemon=True).start()
        try:
            app.windows_api.activate(hwnd)
        except Exception:
            pass

    def mark_service(self, kind):
        label = SERVICE_LABELS[kind]
        if (not isinstance(self.recorder, VendorRecorder) or self.recorder.kind != kind
                or self.last_nav is None):
            self.app.notify(f'Clique em "Gravar caminho até o {label}" no ponto seguro e ande até lá primeiro.')
            return
        self.recording = False
        try:
            route = self.recorder.finish((self.last_nav.x, self.last_nav.y))
            route.save(self.app.data)
        except Exception as exc:
            self.app.notify(f'{label.capitalize()} não salvo: '+str(exc))
            return
        self.recorder = RouteRecorder(self.name.get())
        path = route.service(kind)[1]
        command = {'bank': '/stf banco', 'mail': '/stf correio Nome Sobrenome'}.get(kind, '/stf vendedor')
        self.status_text = (f'{label.capitalize()} salvo na rota "{route.name}" ({len(path)} pontos de caminho). '
                            f'Não esqueça do {command} no WoW.')
        self.app.reason.configure(text=self.status_text)

    def remove_service(self, kind):
        try:
            route = self.selected_route()
            if getattr(route, kind) is None:
                self.status_text = f'A rota "{route.name}" não tem {SERVICE_LABELS[kind]} gravado.'
                return
            from tkinter import messagebox
            if not messagebox.askyesno('Remover', f'Apagar o {SERVICE_LABELS[kind]} e o caminho dele da rota '
                                                  f'"{route.name}"? Para usar de novo, terá que gravar outra vez.'):
                return
            setattr(route, kind, None)
            setattr(route, kind+'_path', [])
            route.save(self.app.data)
        except Exception as exc:
            self.app.notify(str(exc))
            return
        self.status_text = f"{SERVICE_LABELS[kind].capitalize()} removido da rota \"{route.name}\"."


    def mark_safe(self):
        if self.last_nav is None or not isinstance(self.recorder, RouteRecorder):
            self.app.notify('Clique em Gravar (rota nova) e fique no lugar seguro para marcar o ponto.')
            return
        self.recorder.mark_safe((self.last_nav.x, self.last_nav.y))
        self.status_text = 'Ponto seguro marcado.'

    def discard(self):
        self.recording = False
        self.recorder = RouteRecorder(self.name.get())
        self.status_text = 'Gravação descartada.'

    def save_route(self):
        self.recording = False
        if not isinstance(self.recorder, RouteRecorder) or not self.recorder.route.waypoints:
            # 26/12: sem isso, "Salvar rota" depois de tentar gravar o vendedor salvava uma cópia
            # da rota escolhida com o nome novo (rota-2 virou cópia da rota-1, sem serviços).
            self.app.notify('Nenhuma rota nova gravada. Clique em Gravar, ande pelo caminho, marque o '
                            'ponto seguro, pare e só então clique em Salvar rota.')
            return
        route = self.recorder.route
        route.name = self.name.get().strip() or 'rota'
        kept, lost = [], []
        try:
            old_path = routes_dir(self.app)/f'{route.name}.json'
            if old_path.exists():
                try:
                    kept, lost = keep_services(route, Route.load(old_path))
                except Exception:
                    kept, lost = [], []
            route.validate()
            path = route.save(self.app.data)
        except Exception as exc:
            self.app.notify('Rota não salva: '+str(exc))
            return
        self.vars['route'].set(path.stem)
        self.refresh_routes()
        names = lambda kinds: ', '.join(SERVICE_LABELS[k] for k in kinds)
        extra = (f' Mantidos: {names(kept)}.' if kept else '')+(
            f' O ponto seguro mudou: grave de novo o caminho do {names(lost)}.' if lost else '')
        todo = [SERVICE_LABELS[k] for k in ('vendor', 'mail') if getattr(route, k) is None]
        nxt = (f' Agora, do ponto seguro, grave o caminho até o {" e o ".join(todo)} (a rota já está escolhida).'
               if todo else '')
        self.status_text = f'Rota "{path.stem}" salva com {len(route.waypoints)} pontos.{extra}{nxt}'
        self.app.reason.configure(text=self.status_text)

    def config(self):
        return {k: v.get() for k, v in self.vars.items()}

    def start(self, errand=None):
        app = self.app
        if app.busy() or self.recording:
            app.notify('Pare a operação ou a gravação atual primeiro.')
            return
        try:
            validate_profile(app.profile, app.data)
            config = self.config()
            if not config['route']:
                raise ValueError('Grave e salve uma rota primeiro.')
            route_path = routes_dir(app)/f"{config['route']}.json"
            chosen = Route.load(route_path)
            settings_from(config, 1.0)
            missing = [label for flag, kind, label in (('use_vendor', 'vendor', 'vendedor'), ('use_mail', 'mail', 'correio'))
                       if config.get(flag) and getattr(chosen, kind) is None]
            if errand and errand != 'safe':
                if getattr(chosen, errand) is None:
                    raise ValueError(f'A rota "{chosen.name}" não tem {SERVICE_LABELS[errand]} gravado. '
                                     'Grave em "Vendedor e banco".')
                missing = []
            if errand == 'safe':
                missing = []
            key = app.keys['attack'].get().strip().upper()
            parse_key(key)
            app.profile['keys']['attack'] = key
            app.profile['route'] = config
            save_profile(app.profile_path, app.profile)
            profile = json.loads(json.dumps(app.profile))
            hwnd = app.selected_window()
        except Exception as exc:
            app.notify(str(exc))
            return
        if missing:
            self.status_text = (f'Atenção: a rota "{chosen.name}" não tem {" nem ".join(missing)} gravado. Com a bolsa '
                                'cheia ele volta ao ponto seguro e para. Grave em "Vendedor e banco".')
            app.reason.configure(text=self.status_text)
        def begin():
            app.stop_event.clear()
            app.worker = threading.Thread(target=run_grind, args=(app, hwnd, profile, route_path, errand), daemon=True)
            app.worker.start()
        app.countdown(begin, hwnd=hwnd)

    def show_profit(self):
        try:
            text = profit.report(self.app)
        except Exception as exc:
            text = 'Não foi possível montar a rentabilidade: '+str(exc)
        self.ui.show_diagnostic(text)

    def edit_prices(self):
        """Janela com os itens já farmados e o preço de cada um (quanto o secundário consegue)."""
        app = self.app
        try:
            db, _ = profit.load_ledger(app)
        except ValueError as exc:
            app.notify(str(exc))
            return
        names = profit.item_names(db)
        prices = yields.load_prices(app.data)
        if not names:
            app.notify('Ainda não há itens anotados pelo addon. Farme um pouco e digite /reload no WoW.')
            return
        win = tk.Toplevel(app.root)
        win.title('Preços dos itens')
        win.configure(bg=PANEL, padx=14, pady=12)
        app.label(win, 'Quanto o personagem secundário consegue por unidade', 12).pack(anchor='w')
        app.label(win, 'Exemplos: 1g 20s · 35s · 80c · ou só o número em prata. Vazio = sem preço.', 9,
                  MUTED).pack(anchor='w', pady=(2, 8))
        grid = tk.Frame(win, bg=PANEL)
        grid.pack(fill='both', expand=True)
        entries = {}
        for row, (item, name) in enumerate(sorted(names.items(), key=lambda kv: kv[1])):
            app.label(grid, name, 10).grid(row=row, column=0, sticky='w', padx=(0, 12), pady=2)
            var = tk.StringVar(value=yields.money(prices[item]).strip() if prices.get(item) else '')
            tk.Entry(grid, textvariable=var, width=12).grid(row=row, column=1, sticky='w', pady=2)
            entries[item] = var

        def save():
            new = dict(prices)
            try:
                for item, var in entries.items():
                    value = profit.parse_price(var.get())
                    if value:
                        new[item] = value
                    else:
                        new.pop(item, None)
            except ValueError as exc:
                app.notify(str(exc))
                return
            profit.save_prices(app.data, new)
            win.destroy()
            self.show_profit()
        app.button(win, 'Salvar preços', save, True).pack(anchor='e', pady=(10, 0))

    def show_yields(self):
        try:
            text = yields.report(self.app)
        except Exception as exc:
            text = 'Não foi possível ler o rendimento: '+str(exc)
        self.ui.show_diagnostic(text)
