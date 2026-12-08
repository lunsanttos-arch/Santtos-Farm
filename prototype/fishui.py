"""Aba Pesca: configuração, ensaio e executor da pesca automática."""
import json
import threading
import time
import tkinter as tk

from .theme import PANEL, TEXT, MUTED, TEAL, OK, WARN, FONT
from .fishing import FishingPolicy, FishSettings, observation_from, setup_errors
from .fish_vision import BobberDetector, DEFAULT_AREA, area_from_box
from .telemetry import TelemetryReader, PacketWatch
from .nav_strip import read_nav, DEAD, MOUSEOVER, MOUSE_BOBBER, MOUSE_UNIT
from .windows import parse_key, KEYS, FocusLost
from .focus import FocusKeeper
from .vision import save_profile
from .diagnostic import capture_diagnostic

DEFAULT_FISH = {'fish_key': '', 'sensitivity': '1.0', 'max_hours': '0', 'stop_free_slots': '1',
                'stop_on_combat': True, 'save_images': True, 'area': None}
LOCATE_AFTER = 1.3        # segundos depois que a pesca começa: a boia já caiu e parou
CAP_MOVING, FLAG_MOVING = 8, 64      # faixa principal: o personagem está andando
KEY_NAMES = {vk: name for name, vk in KEYS.items() if len(name) == 1}


def fish_config(profile):
    """Ajustes da pesca salvos no perfil + padrões. 08/12: o padrão antigo de 2 h vira sem limite."""
    saved = dict((profile or {}).get('fishing', {}))
    if not saved.get('sem_limite') and str(saved.get('max_hours', '')).strip().replace(',', '.') in ('2', '2.0'):
        saved['max_hours'] = '0'
    saved['sem_limite'] = True
    return {**DEFAULT_FISH, **saved}


def number(value):
    return float(str(value).strip().replace(',', '.'))


def settings_from(config, dry_run=False):
    settings = FishSettings(max_hours=number(config['max_hours']), sensitivity=number(config['sensitivity']),
                            stop_free_slots=int(number(config['stop_free_slots'])),
                            stop_on_combat=bool(config['stop_on_combat']), dry_run=dry_run)
    settings.validate()
    return settings


# ------------------------------------------------------------------ executor
def run_fishing(app, hwnd, profile, panel, dry_run=False):
    try:
        _run_fishing(app, hwnd, profile, panel, dry_run)
    except Exception as exc:
        capture_diagnostic(app, profile, state='PARADO', reason=str(exc), live=True, stage='pesca')
        app.log.exception('Falha na pesca')
        panel.live = {**panel.live, 'state': 'PESCA · PARADA', 'reason': str(exc), 'running': False}
        app.events.put(('end', str(exc)))
    finally:
        try:
            app.windows_api.release()
        except Exception:
            app.log.exception('Falha ao soltar teclas')
        app.stop_event.set()
        panel.live = {**panel.live, 'running': False}
        app.events.put(('finished',))


def _run_fishing(app, hwnd, profile, panel, dry_run):
    import mss
    api, stop = app.windows_api, app.stop_event
    config = fish_config(profile)
    settings = settings_from(config, dry_run)
    key = config['fish_key'].strip().upper()
    parse_key(key)
    policy = FishingPolicy(settings)
    detector = BobberDetector(area=config.get('area') or DEFAULT_AREA, sensitivity=settings.sensitivity)
    hover = {'base': None, 'works': False}
    reader = TelemetryReader(profile.get('telemetry_box'))
    watch = PacketWatch(limit=5.0)
    images = bool(config['save_images'])
    geometry0 = packet = None
    errors_since = None
    checked = False
    saved_not_found = 0
    keeper = FocusKeeper(app, hwnd)
    def lost_focus():
        # 07/12: só o F8 para. O WoW saiu da frente: solta tudo e recomeça o lance quando ele voltar.
        api.release()
        policy.go('pronto', time.monotonic())
    frame_gaps, last_frame_at = [], None
    clicked_at = None         # rede de segurança: andou logo depois do clique? para na hora
    last_state = None
    app.log.info(json.dumps({'event': 'fish_start', 'ensaio': dry_run, 'tecla': key,
                             'sensibilidade': settings.sensitivity}, ensure_ascii=False))
    try:
        with mss.mss() as screen:
            while not stop.is_set():
                if api.emergency():
                    raise RuntimeError('Pesca interrompida pelo F8.')
                if not keeper.ensure(on_lost=lost_focus):
                    stop.wait(.2)
                    continue
                now = time.monotonic()
                if last_frame_at is not None:
                    frame_gaps.append(now-last_frame_at)
                    del frame_gaps[:-20]
                last_frame_at = now
                frame, geometry = api.capture(hwnd, screen)
                if geometry0 is None:
                    geometry0 = geometry
                elif geometry != geometry0:
                    raise RuntimeError('A janela do WoW mudou de tamanho ou posição durante a pesca.')
                try:
                    packet = reader.read(frame, now)
                    errors_since = None
                except ValueError as exc:
                    errors_since = errors_since or now
                    if now-errors_since > 15.0:
                        raise RuntimeError('Faixa do addon não lida há mais de 15 s: ' + str(exc))
                    stop.wait(.15)
                    continue
                watch.check(packet, now)
                if clicked_at is not None and now-clicked_at < 2.0 and packet.cap(CAP_MOVING) and packet.flag(FLAG_MOVING):
                    # O clique pegou fora da boia e o "Clique para mover" levou o personagem: um toque
                    # na tecla de andar para trás cancela o movimento.
                    back = KEY_NAMES.get(packet.back_vk & 255)
                    if back:
                        api.tap(back, hwnd, stop)
                    app.log.info(json.dumps({'event': 'fish_stop_walk', 'tecla': back}, ensure_ascii=False))
                    clicked_at = None
                elif clicked_at is not None and now-clicked_at >= 2.0:
                    clicked_at = None
                nav = read_nav(frame, reader.box)
                if not checked:
                    problems = setup_errors(packet, key)
                    if nav is None or not nav.cap(MOUSEOVER):
                        problems.append('Atualize o addon na aba Addon e digite /reload no WoW: a versão nova diz se '
                                        'o mouse está numa boia ou num jogador/NPC (sem isso a pesca clicava em pessoas).')
                    if problems:
                        raise RuntimeError(' '.join(problems))
                    checked = True
                dead = nav is not None and nav.flag(DEAD)

                bite = False
                if policy.phase == 'procurando' and detector.bobber is None and now-policy.since >= LOCATE_AFTER:
                    found = detector.find(frame)
                    if found:
                        chosen = confirm(app, hwnd, detector, found, hover, packet, screen, reader)
                        if chosen is not None:
                            detector.lock(chosen, frame)
                elif policy.phase == 'observando' and detector.bobber is not None:
                    detector.sensitivity = policy.sensitivity          # ajuste automático da política
                    detector.confirm_frames = policy.confirm_frames
                    bite = detector.update(frame)
                observation = observation_from(packet, now, bobber=detector.bobber is not None,
                                               bite=bite, dead=dead)
                decision = policy.step(observation, now)
                summary = policy.summary(now)
                panel.live = {'state': decision.state, 'reason': decision.reason, 'summary': summary,
                              'running': True, 'dry_run': dry_run}
                if decision.state != last_state or decision.action or decision.stop:
                    app.log.info(json.dumps({'event': 'fish', 'state': decision.state, 'reason': decision.reason,
                                             'action': decision.action, 'visao': detector.last,
                                             'cursor_confirma': hover['works'],
                                             'resumo': summary}, ensure_ascii=False))
                    last_state = decision.state
                if images and policy.stats.not_found != saved_not_found:
                    # Não achou a boia: guarda o que o app via, para conferir depois.
                    saved_not_found = policy.stats.not_found
                    _image(app, detector, frame, 'pesca-boia.png', f'BOIA NAO ACHADA: {detector.last}')
                if decision.stop:
                    if images:
                        _image(app, detector, frame, 'pesca-boia.png', decision.reason)
                    capture_diagnostic(app, profile, packet, state=decision.state, reason=decision.reason,
                                       live=True, stage='pesca')
                    app.events.put(('end', f'{decision.state}: {decision.reason}'))
                    break
                if decision.action:
                    try:
                        result = execute(app, hwnd, decision.action, key, detector, screen, hover, packet, reader,
                                         policy)
                    except FocusLost:
                        lost_focus()
                        continue
                    if decision.action == 'click':
                        if result and 'ponto' in result:
                            clicked_at = time.monotonic()
                        elif result and 'clique_evitado' in result:
                            # A fisgada era de verdade: não conta como fisgada falsa.
                            policy.skipped_click(time.monotonic())
                        app.log.info(json.dumps({'event': 'fish_click', **(result or {}),
                                                 'fisgada_ate_clique_ms': round((time.monotonic()-now)*1000),
                                                 'quadro_ms': round(1000*sum(frame_gaps)/len(frame_gaps)) if frame_gaps else None},
                                                ensure_ascii=False))
                if bite and images:
                    # Depois do clique: salvar a imagem leva ~0,3 s e atrasava a puxada.
                    _image(app, detector, frame, 'pesca-fisgada.png', f'FISGADA: {detector.last}')
                # Observando a boia: quadros mais seguidos para ver a fisgada mais cedo.
                stop.wait(.015 if policy.phase in ('observando', 'reagindo') else .05)
    finally:
        app.log.info(json.dumps({'event': 'fish_end', 'resumo': policy.summary()}, ensure_ascii=False))
        if settings.auto_tune and not dry_run and policy.adjustments:
            # A próxima sessão começa com o que esta aprendeu (a aba Pesca grava no perfil).
            panel.live = {**panel.live, 'learned': round(policy.sensitivity, 2)}


def _image(app, detector, frame, name, note):
    try:
        detector.debug_image(frame, app.data/name, note)
    except Exception:
        app.log.exception('Não foi possível salvar a imagem da pesca')


def under_mouse(app, hwnd, screen, reader, hover, wait=.08, timeout=.35):
    """Com o mouse já parado num ponto, pergunta ao jogo o que está embaixo dele.

    'boia'  — o addon leu "Fishing Bobber" no tooltip e o cursor mudou;
    'unidade' — um jogador ou NPC (nunca clicar);
    None    — nada (água, chão, vermelho de outra coisa).
    """
    api, stop = app.windows_api, app.stop_event
    started = time.monotonic()
    stop.wait(wait)
    while True:
        frame, _ = api.capture(hwnd, screen)
        nav = read_nav(frame, reader.box) if reader.box else None
        handle = api.cursor_handle() if hasattr(api, 'cursor_handle') else None
        changed = handle is not None and hover.get('base') is not None and handle != hover['base']
        if nav is not None and nav.cap(MOUSEOVER):
            if nav.flag(MOUSE_UNIT):
                return 'unidade'
            # O tooltip pode demorar a sumir: exige também o cursor de "usar" em cima do ponto.
            if nav.flag(MOUSE_BOBBER) and (changed or handle is None):
                return 'boia'
        if time.monotonic()-started >= timeout or stop.is_set():
            return None
        stop.wait(.04)


def confirm(app, hwnd, detector, found, hover, packet=None, screen=None, reader=None):
    """Passa o mouse em cima de cada candidato e só aceita o que o jogo disser que é uma boia de pesca.
    Jogadores e NPCs (06/12: a pesca confundia) são descartados."""
    api = app.windows_api
    seen = []
    for bobber in found:
        api.move_cursor(hwnd, bobber.x, bobber.y)
        what = under_mouse(app, hwnd, screen, reader, hover)
        seen.append(what or 'nada')
        if what == 'boia':
            hover['works'] = True
            detector.last['mouse'] = 'boia confirmada pelo jogo'
            return bobber
        detector.reject(bobber, unit=what == 'unidade')
    detector.last['mouse'] = 'descartados: ' + ', '.join(seen)
    return None


def execute(app, hwnd, action, key, detector, screen, hover=None, packet=None, reader=None, policy=None):
    api, stop = app.windows_api, app.stop_event
    if action == 'photo':
        # Mouse para o alto da tela (fora da água) e foto antes do lançamento.
        _, _, width, height = api.geometry(hwnd)
        api.move_cursor(hwnd, width*0.5, height*0.05)
        stop.wait(.25)
        if hover is not None and hasattr(api, 'cursor_handle'):
            hover['base'] = api.cursor_handle()
        frame, _ = api.capture(hwnd, screen)
        if policy is not None:
            detector.level = policy.search_level
            if policy.clear_avoid:
                detector.avoid = []
        # Relançando com a linha ainda na água: a boia antiga some no lançamento novo.
        old = detector.bobber if packet is not None and packet.flag(128) else None
        detector.begin(frame, forget=old)
    elif action == 'cast':
        api.tap(key, hwnd, stop)
    elif action == 'click':
        if detector.bobber is None:
            raise RuntimeError('Fisgada sem boia localizada.')
        points = detector.click_points()
        # 08/12: com um jogador atrás da boia, o meio dela mostrava "jogador". A rolha (embaixo da pena)
        # e as laterais costumam ficar livres: tenta esses pontos também, rapidinho.
        x0, y0 = points[0]
        step = max(6, detector.bobber.half//3)
        for dx, dy in ((0, step), (0, 2*step), (-step, step//2), (step, step//2), (0, -step)):
            extra = (x0+dx, y0+dy)
            if all(abs(extra[0]-p[0]) > 3 or abs(extra[1]-p[1]) > 3 for p in points):
                points.append(extra)
        chosen, confirmed, seen = points[0], False, []
        if hover is not None and reader is not None:
            # Confere no jogo onde está a boia (agora, depois onde boiava); nunca clica em jogador/NPC.
            for x, y in points:
                api.move_cursor(hwnd, x, y)
                what = under_mouse(app, hwnd, screen, reader, hover, wait=.03, timeout=.15)
                seen.append(what or 'nada')
                if what == 'boia':
                    chosen, confirmed = (x, y), True
                    break
        info = {'pontos': [[round(x), round(y)] for x, y in points], 'embaixo_do_mouse': seen}
        if not confirmed:
            # Sem o jogo confirmar a boia, não clica: fora dela o personagem anda ("Clique para mover")
            # ou fala/ataca um NPC ou jogador.
            return {**info, 'clique_evitado': 'o jogo não confirmou a boia embaixo do mouse'}
        api.click_at(hwnd, chosen[0], chosen[1], stop, settle=0)
        return {**info, 'ponto': [round(chosen[0]), round(chosen[1])], 'confirmado_pelo_jogo': True}
    else:
        raise RuntimeError(f'Ação de pesca desconhecida: {action}')


# ------------------------------------------------------------------ painel
class FishPanel:
    def __init__(self, app, ui, page):
        self.app, self.ui = app, ui
        config = fish_config(app.profile)
        self.area = config.get('area')
        self.vars = {k: (tk.BooleanVar(value=bool(v)) if isinstance(v, bool) else tk.StringVar(value=str(v)))
                     for k, v in config.items() if k != 'area'}
        self.live = {'running': False}
        self.shown = None
        self.build(page)
        app.root.after(300, self.poll)

    def build(self, page):
        app, ui = self.app, self.ui
        app.label(page, 'Pesca: lança, espera a fisgada, puxa e repete', 19, bold=True).pack(anchor='w', pady=(0, 10))

        prep = ui.card(page, '1  Antes de começar (no WoW)')
        prep.pack(fill='x', pady=(0, 12))
        ui.hint(prep, '• Vara de pesca equipada e a Pesca (Fishing) numa tecla da barra, por exemplo 0.\n'
                      '• Saque automático ligado (o mesmo do farm) e o addon SanTTos Farm Telemetry ativo.\n'
                      '• Fique na beira da água, longe de mobs, de frente para a água.\n'
                      '• Câmera em primeira pessoa: role a roda do mouse para frente até o fim. A boia fica '
                      'grande e o personagem some da tela.\n'
                      '• Mire numa água sem reflexo de sol e sem nada vermelho (nomes de inimigos, '
                      'barcos, flores).\n'
                      '• Com outros jogadores pescando perto, tudo bem: o app só aceita a boia que aparece '
                      'depois do SEU lançamento e confirma passando o mouse por cima (o cursor muda só na sua).\n'
                      '• O addon desliga o "Clique para mover" enquanto você pesca e religa 20 s depois da última '
                      'pesca (o farm de couro continua igual). Assim o personagem não sai andando.')

        cfg = ui.card(page, '2  Ajustes')
        cfg.pack(fill='x', pady=(0, 12))
        row = tk.Frame(cfg, bg=PANEL)
        row.pack(fill='x')
        ui.field(row, 'Tecla da Pesca', self.vars['fish_key'], 5)
        ui.field(row, 'Sensibilidade (ajusta sozinha)', self.vars['sensitivity'], 5)
        ui.field(row, 'Sessão em horas (0 = sem limite)', self.vars['max_hours'], 5)
        ui.field(row, 'Parar com N espaços livres', self.vars['stop_free_slots'], 4)
        water = tk.Frame(cfg, bg=PANEL)
        water.pack(fill='x', pady=(12, 0))
        app.button(water, '▭  Marcar a água', self.mark_water).pack(side='left')
        app.button(water, 'Usar área padrão', self.clear_water).pack(side='left', padx=8)
        self.area_label = app.label(water, '', 10, MUTED)
        self.area_label.pack(side='left', padx=8)
        self.show_area()
        ui.hint(cfg, 'Marcar a água: o WoW vem para a frente, o app tira uma foto em 3 s e você arrasta um '
                     'retângulo só sobre a água onde a SUA boia cai. Deixe de fora árvores, bandeiras, '
                     'pessoas e o céu.')
        self.check(cfg, 'Em combate, parar de lançar e esperar a luta acabar', 'stop_on_combat')
        self.check(cfg, 'Salvar imagens do que o app viu (data/pesca-boia.png e pesca-fisgada.png)', 'save_images')
        ui.hint(cfg, 'A sensibilidade se ajusta sozinha durante a pesca: clicou e não veio peixe, ela baixa; '
                     'a pesca acabou sem perceber a fisgada, ela sobe. O valor aprendido fica para a próxima vez.')

        run = ui.card(page, '3  Pescar')
        run.pack(fill='x', pady=(0, 12))
        actions = tk.Frame(run, bg=PANEL)
        actions.pack(fill='x')
        self.start_button = app.button(actions, '▶  Pescar em 5 s', lambda: self.start(False), True)
        self.start_button.configure(font=('Segoe UI Semibold', 12), pady=10, padx=20)
        self.start_button.pack(side='left')
        self.test_button = app.button(actions, 'Ensaio: 1 lançamento sem clicar', lambda: self.start(True))
        self.test_button.pack(side='left', padx=10)
        ui.hint(run, 'Faça o Ensaio primeiro: o app lança uma vez, acha a boia e avisa quando perceber a '
                     'fisgada, sem clicar. Depois use Pescar. O mouse se move sozinho até a boia; '
                     'não mexa nele. F8 para tudo.')
        self.status = app.label(run, 'Pronto para pescar.', 11, TEAL, wraplength=760, justify='left', anchor='w')
        self.status.pack(anchor='w', fill='x', pady=(10, 0))
        self.counts = app.label(run, '', 10, MUTED, wraplength=760, justify='left', anchor='w')
        self.counts.pack(anchor='w', fill='x', pady=(4, 0))
        if app.demo:
            self.start_button.configure(state='disabled')
            self.test_button.configure(state='disabled')

    def check(self, parent, text, key):
        box = tk.Checkbutton(parent, text=text, variable=self.vars[key], bg=PANEL, fg=TEXT, selectcolor='#0d0f17',
                             activebackground=PANEL, activeforeground=TEXT, font=(FONT, 10))
        box.pack(anchor='w', pady=(8, 0))
        return box

    def config(self):
        return {**{k: v.get() for k, v in self.vars.items()}, 'area': self.area}

    def show_area(self):
        self.area_label.configure(text='Água marcada por você.' if self.area else 'Usando a área padrão (meio da tela).',
                                  fg=TEAL if self.area else MUTED)

    def save_area(self, area):
        self.area = list(area) if area else None
        self.app.profile.setdefault('fishing', {}).update(self.config())
        save_profile(self.app.profile_path, self.app.profile)
        self.show_area()

    def clear_water(self):
        self.save_area(None)

    def mark_water(self):
        app = self.app
        if app.busy():
            app.notify('Pare a operação atual primeiro.')
            return
        if app.demo:
            app.notify('Indisponível na demonstração.')
            return
        try:
            hwnd = app.selected_window()
        except Exception as exc:
            app.notify(str(exc))
            return

        def capture():
            import mss
            with mss.mss() as screen:
                frame, _ = app.windows_api.capture(hwnd, screen)
            try:
                app.root.deiconify()
                app.root.lift()
                app.root.attributes('-topmost', True)
                app.root.after(300, lambda: app.root.attributes('-topmost', False))
                app.root.focus_force()
            except Exception:
                pass
            app.state.configure(text='MARCAR A ÁGUA')
            app.reason.configure(text='Arraste um retângulo sobre a água onde a sua boia cai e clique em Salvar seleção.')
            app.select_region(frame, 'Água onde a SUA boia cai', lambda box: self.save_area(area_from_box(frame.size, box)))
        app.countdown(capture, seconds=3, hwnd=hwnd)

    def start(self, dry_run):
        app = self.app
        if app.busy():
            app.notify('Pare a operação atual primeiro.')
            return
        try:
            config = self.config()
            config['fish_key'] = config['fish_key'].strip().upper()
            self.vars['fish_key'].set(config['fish_key'])
            if not config['fish_key']:
                raise ValueError('Digite a tecla da barra onde está a Pesca (ex.: 0).')
            try:
                parse_key(config['fish_key'])
            except ValueError as exc:
                raise ValueError('Tecla da Pesca: ' + str(exc)) from None
            settings_from(config, dry_run)
            app.profile['fishing'] = config
            save_profile(app.profile_path, app.profile)
            profile = json.loads(json.dumps(app.profile))
            hwnd = app.selected_window()
        except Exception as exc:
            app.notify(str(exc))
            return

        def begin():
            app.stop_event.clear()
            self.live = {'running': True, 'state': 'PESCA · INICIANDO', 'reason': 'Lendo o jogo...',
                         'dry_run': dry_run}
            app.worker = threading.Thread(target=run_fishing, args=(app, hwnd, profile, self, dry_run), daemon=True)
            app.worker.start()
        app.countdown(begin, hwnd=hwnd)

    def poll(self):
        live = self.live
        if live is not self.shown and live.get('state'):
            self.shown = live
            text = f"{live['state']} — {live.get('reason', '')}"
            bad = any(word in live['state'] for word in ('PARADA', 'NÃO', 'SEM', 'FALSAS', 'COMBATE', 'CHEIAS'))
            self.status.configure(text=text, fg=WARN if bad else OK if 'CONCLUÍDO' in live['state'] else TEAL)
            summary = live.get('summary')
            if summary:
                rate = summary['peixes_por_hora']
                self.counts.configure(text=(f"Peixes {summary['peixes']} · lançamentos {summary['lancamentos']} · "
                                            f"sem fisgada {summary['sem_fisgada']} · cliques sem peixe "
                                            f"{summary['cliques_sem_peixe']} · boia não achada "
                                            f"{summary['boia_nao_achada']} · {summary['minutos']} min · "
                                            f"sensibilidade {str(summary.get('sensibilidade', '')).replace('.', ',')}"
                                            + (f" · {rate} peixes/h" if rate is not None else '')))
            if live.get('running'):
                self.app.state.configure(text=live['state'])
                self.app.reason.configure(text=live.get('reason', ''))
            learned = live.get('learned')
            if learned and not live.get('running') and not getattr(self, 'saved_learned', None) is live:
                self.saved_learned = live
                value = f'{learned:.2f}'.replace('.', ',')
                self.vars['sensitivity'].set(value)
                self.app.profile.setdefault('fishing', {}).update(self.config())
                try:
                    save_profile(self.app.profile_path, self.app.profile)
                except Exception:
                    self.app.log.exception('Não foi possível salvar a sensibilidade aprendida')
        try:
            self.app.root.after(250, self.poll)
        except Exception:
            pass
