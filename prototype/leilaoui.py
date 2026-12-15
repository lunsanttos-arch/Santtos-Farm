"""Aba Leilão: gravar o caminho leiloeiro -> correio e rodar o leilão automático."""
import json
import threading
import time
import tkinter as tk

from .theme import PANEL, TEXT, MUTED, TEAL, OK, WARN
from .leilao import (LeilaoPolicy, LeilaoRoute, LeilaoRecorder, LeilaoSettings, MODE_LABEL, read_leilao,
                     known_axis)
from .telemetry import TelemetryReader, PacketWatch
from .nav_strip import read_nav
from .windows import KEYS, FocusLost
from .focus import FocusKeeper
from .vision import save_profile
from .diagnostic import capture_diagnostic

DEFAULT_LEILAO = {'wait_minutes': '5', 'mode': 'essencia'}


def leilao_config(profile):
    return {**DEFAULT_LEILAO, **(profile or {}).get('leilao', {})}


def settings_from(config):
    settings = LeilaoSettings(mode=config['mode'], wait_minutes=float(str(config['wait_minutes']).replace(',', '.')))
    settings.validate()
    return settings


# ------------------------------------------------------------------ executor
def run_leilao(app, hwnd, profile, panel, settings):
    try:
        _run_leilao(app, hwnd, profile, panel, settings)
    except Exception as exc:
        capture_diagnostic(app, profile, state='PARADO', reason=str(exc), live=True, stage='leilao')
        app.log.exception('Falha no leilão')
        panel.live = {**panel.live, 'state': 'LEILÃO · PARADO', 'reason': str(exc), 'running': False}
        app.events.put(('end', str(exc)))
    finally:
        try:
            app.windows_api.release()
        except Exception:
            app.log.exception('Falha ao soltar teclas')
        app.stop_event.set()
        panel.live = {**panel.live, 'running': False}
        app.events.put(('finished',))


def _run_leilao(app, hwnd, profile, panel, settings):
    import mss
    from .routeui import execute as move
    api, stop = app.windows_api, app.stop_event
    route = LeilaoRoute.load(app.data)
    if route is None:
        raise RuntimeError('Grave o caminho do leiloeiro até a caixa de correio primeiro.')
    route.validate()
    axis_before = route.axis
    if route.axis is None:
        route.axis = known_axis(app.data)
    policy = LeilaoPolicy(route, settings)
    reader = TelemetryReader(profile.get('telemetry_box'))
    watch = PacketWatch(limit=5.0)
    names = {vk: name for name, vk in KEYS.items()}
    keeper = FocusKeeper(app, hwnd)
    errors_since = geometry0 = None
    last_state = None

    def lost_focus():
        # Só o F8 para. O WoW saiu da frente: solta tudo e continua quando ele voltar.
        api.release()
        policy.nav.forward = False
    app.log.info(json.dumps({'event': 'leilao_start', 'modo': settings.mode, 'espera_min': settings.wait_minutes,
                             'pontos': len(route.points())}, ensure_ascii=False))
    try:
        with mss.mss() as screen:
            while not stop.is_set():
                if api.emergency():
                    raise RuntimeError('Leilão interrompido pelo F8.')
                if not keeper.ensure(on_lost=lost_focus):
                    stop.wait(.2)
                    continue
                now = time.monotonic()
                frame, geometry = api.capture(hwnd, screen)
                if geometry0 is None:
                    geometry0 = geometry
                elif geometry != geometry0:
                    raise RuntimeError('A janela do WoW mudou de tamanho ou posição.')
                try:
                    packet = reader.read(frame, now)
                    errors_since = None
                except ValueError as exc:
                    errors_since = errors_since or now
                    if now-errors_since > 15.0:
                        raise RuntimeError('Faixa do addon não lida há mais de 15 s: '+str(exc))
                    api.release()          # nunca anda às cegas
                    policy.nav.forward = False
                    stop.wait(.15)
                    continue
                watch.check(packet, now)
                if watch.stale(now) > .6:
                    api.release()
                    policy.nav.forward = False
                    stop.wait(.15)
                    continue
                nav = read_nav(frame, reader.box)
                lp = read_leilao(frame, reader.box)
                decision = policy.step(now, packet, nav, lp)
                panel.live = {'state': decision.state, 'reason': decision.reason, 'summary': policy.summary(),
                              'running': True}
                if decision.state != last_state or decision.action or decision.stop:
                    app.log.info(json.dumps({'event': 'leilao', 'state': decision.state, 'reason': decision.reason,
                                             'action': decision.action,
                                             'leilao': None if lp is None else {'estado': lp.state,
                                                                                'pendentes': lp.pendentes,
                                                                                'ofertas': lp.ofertas,
                                                                                'no_correio': lp.no_correio}},
                                            ensure_ascii=False))
                    last_state = decision.state
                if decision.stop:
                    if decision.action == 'fwd_up' and nav is not None and nav.forward_vk in names:
                        api.key_up(names[nav.forward_vk])
                    capture_diagnostic(app, profile, packet, state=decision.state, reason=decision.reason,
                                       live=True, stage='leilao')
                    app.events.put(('end', f'{decision.state}: {decision.reason}'))
                    break
                if decision.action:
                    try:
                        if decision.action in ('passo', 'ess', 'po'):
                            vk = {'passo': lp.passo_vk, 'ess': lp.ess_vk, 'po': lp.po_vk}[decision.action]
                            if vk not in names:
                                raise RuntimeError('O atalho do macro do Leilão não é uma tecla simples. '
                                                   'Digite /leilao leiloeiro no WoW de novo.')
                            api.tap(names[vk], hwnd, stop)
                        else:
                            move(app, hwnd, decision.action, packet, nav, names, {})
                    except FocusLost:
                        lost_focus()
                stop.wait(.15)
    finally:
        if route.axis is not None and route.axis != axis_before:
            route.save(app.data)
        app.log.info(json.dumps({'event': 'leilao_end', 'resumo': policy.summary()}, ensure_ascii=False))


# ------------------------------------------------------------------ painel
class AuctionPanel:
    def __init__(self, app, ui, page):
        self.app, self.ui = app, ui
        self.live, self.shown = {}, None
        self.recording, self.recorder, self.last_nav, self.status_text = False, None, None, ''
        config = leilao_config(app.profile)
        app.label(page, 'Leilão', 21, bold=True).pack(anchor='w')
        ui.hint(page, 'Compra no leilão o que vale mais desencantado do que custa, vai ao correio, pega os itens e '
                      'desencanta. Repete até você apertar F8.')

        prep = ui.card(page, 'Preparar (uma vez)')
        prep.pack(fill='x', pady=(12, 12))
        self.step(prep, 1, 'No WoW, selecione o leiloeiro e digite /leilao leiloeiro.')
        self.step(prep, 2, 'Pare do lado do leiloeiro e clique em Gravar caminho. Ande até a caixa de correio, pare '
                           'de frente para ela e clique em Cheguei no correio.')
        buttons = tk.Frame(prep, bg=PANEL)
        buttons.pack(fill='x', pady=(8, 0))
        self.rec_button = app.button(buttons, '●  Gravar caminho', self.toggle_recording)
        self.rec_button.pack(side='left')
        app.button(buttons, '📬  Cheguei no correio', self.finish_recording).pack(side='left', padx=(8, 0))
        self.route_label = app.label(prep, '', 10, MUTED)
        self.route_label.pack(anchor='w', pady=(8, 0))

        run = ui.card(page, 'Rodar')
        run.pack(fill='x')
        row = tk.Frame(run, bg=PANEL)
        row.pack(fill='x')
        app.label(row, 'Esperar entre rodadas (min)', 10, TEXT).pack(side='left')
        self.wait_var = tk.StringVar(value=str(config['wait_minutes']))
        tk.Entry(row, textvariable=self.wait_var, width=5).pack(side='left', padx=(8, 0))
        self.start_button = app.button(run, '▶  Começar', self.ask_mode, True)
        self.start_button.pack(anchor='w', pady=(10, 0))
        self.status = app.label(run, '', 10, MUTED, wraplength=720, justify='left')
        self.status.pack(anchor='w', pady=(8, 0))
        self.counts = app.label(run, '', 10, MUTED)
        self.counts.pack(anchor='w')
        ui.hint(run, 'A cada rodada o preço da essência ou do pó é conferido no próprio leilão (o Auctionator fica '
                     'de reserva). Ligue o saque automático no WoW. Sem o app, a janela ao lado do leilão funciona '
                     'com cliques.')
        self.refresh_route()
        self.poll()

    def step(self, parent, number, text):
        row = tk.Frame(parent, bg=PANEL)
        row.pack(fill='x', pady=3)
        self.app.label(row, str(number), 14, TEAL, bold=True, width=2).pack(side='left', anchor='n')
        self.app.label(row, text, 10, MUTED, wraplength=720, justify='left').pack(side='left', anchor='w')

    def refresh_route(self):
        route = LeilaoRoute.load(self.app.data)
        if route is None or route.correio is None:
            self.route_label.configure(text='Caminho ainda não gravado.', fg=WARN)
        else:
            self.route_label.configure(text=f'Caminho gravado: {len(route.points())} pontos, '
                                            f'{route.length():.0f} jardas.', fg=OK)

    # ---------------------------------------------------------- gravação
    def toggle_recording(self):
        from .routeui import record_loop
        app = self.app
        if self.recording:
            self.recording = False
            self.recorder = None
            self.status_text = ''
            self.refresh_route()
            return
        if app.busy():
            app.notify('Pare a operação atual antes de gravar.')
            return
        try:
            hwnd = app.selected_window()
        except Exception as exc:
            app.notify(str(exc))
            return
        self.recorder = LeilaoRecorder()
        self.last_nav = None
        self.status_text = 'Gravando: ande até a caixa de correio e clique em Cheguei no correio.'
        self.recording = True
        app.stop_event.clear()
        threading.Thread(target=record_loop, args=(app, hwnd, self), daemon=True).start()
        try:
            app.windows_api.activate(hwnd)
        except Exception:
            pass

    def finish_recording(self):
        if not self.recording or self.recorder is None or self.last_nav is None:
            self.app.notify('Clique em Gravar caminho do lado do leiloeiro e ande até a caixa de correio primeiro.')
            return
        self.recording = False
        try:
            route = self.recorder.finish((self.last_nav.x, self.last_nav.y), self.last_nav.facing)
            old = LeilaoRoute.load(self.app.data)
            route.axis = old.axis if old is not None else None
            route.save(self.app.data)
        except Exception as exc:
            self.status_text = ''
            self.app.notify('Caminho não salvo: '+str(exc))
            return
        self.recorder = None
        self.status_text = ''
        self.refresh_route()

    # ---------------------------------------------------------- rodar
    def ask_mode(self):
        app = self.app
        if app.busy() or self.recording:
            app.notify('Pare a operação ou a gravação atual primeiro.')
            return
        top = tk.Toplevel(app.root)
        top.title('Leilão')
        top.configure(bg=PANEL, padx=24, pady=20)
        top.transient(app.root)
        top.resizable(False, False)
        self.dialog = top
        app.label(top, 'O que vamos farmar?', 14, TEXT, bold=True).pack(anchor='w', pady=(0, 12))
        for mode, text in (('essencia', 'Magic Essence  ·  compra armas'), ('po', 'Strange Dust  ·  compra roupas')):
            app.button(top, text, lambda m=mode: (top.destroy(), self.start(m)), True).pack(fill='x', pady=4)
        try:
            top.update_idletasks()
            root = app.root
            x = root.winfo_rootx()+(root.winfo_width()-top.winfo_reqwidth())//2
            y = root.winfo_rooty()+(root.winfo_height()-top.winfo_reqheight())//3
            top.geometry(f'+{max(0, x)}+{max(0, y)}')
            top.grab_set()
        except tk.TclError:
            pass

    def start(self, mode):
        app = self.app
        try:
            config = {**leilao_config(app.profile), 'mode': mode, 'wait_minutes': self.wait_var.get().strip()}
            settings = settings_from(config)
            route = LeilaoRoute.load(app.data)
            if route is None:
                raise ValueError('Grave o caminho do leiloeiro até a caixa de correio primeiro.')
            route.validate()
            app.profile['leilao'] = config
            save_profile(app.profile_path, app.profile)
            profile = json.loads(json.dumps(app.profile))
            hwnd = app.selected_window()
        except Exception as exc:
            app.notify(str(exc))
            return

        def begin():
            app.stop_event.clear()
            self.live = {'running': True, 'state': 'LEILÃO · INICIANDO',
                         'reason': f'Farmando {MODE_LABEL[mode]}. Lendo o jogo...'}
            app.worker = threading.Thread(target=run_leilao, args=(app, hwnd, profile, self, settings), daemon=True)
            app.worker.start()
        app.countdown(begin, hwnd=hwnd)

    def poll(self):
        if self.recording and self.recorder is not None:
            route = self.recorder.route
            pts = (1 if route.leiloeiro else 0)+len(route.caminho)
            self.route_label.configure(text=f'GRAVANDO · {pts} pontos. {self.status_text}', fg=TEAL)
        elif self.status_text:
            self.route_label.configure(text=self.status_text, fg=WARN)
        live = self.live
        if live is not self.shown and live.get('state'):
            self.shown = live
            bad = any(w in live['state'] for w in ('PARADO',)) or not live.get('running')
            self.status.configure(text=f"{live['state']} — {live.get('reason', '')}", fg=WARN if bad else TEAL)
            summary = live.get('summary')
            if summary:
                self.counts.configure(text=f"Rodadas {summary['rodadas']} · comprados {summary['comprados']} · "
                                           f"desencantados {summary['desencantados']}")
            if live.get('running'):
                self.app.state.configure(text=live['state'])
                self.app.reason.configure(text=live.get('reason', ''))
        try:
            self.app.root.after(300, self.poll)
        except Exception:
            pass
