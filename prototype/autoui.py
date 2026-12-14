"""Configuração e execução do ciclo automático, sem dependências além do app."""
from dataclasses import asdict
import json
from pathlib import Path
import shutil
import threading
import time
from tkinter import filedialog
from .automatic import AutoSettings, AutoPolicy, eligibility
from .selected_cycle import SelectedCyclePolicy, selected_eligible
from .telemetry import read_packet, TelemetryReader, PacketWatch, setup_errors
from .strip import diagnostic_crop
from .vision import validate_profile, save_profile, observe
from .windows import KEYS, parse_key
from .profiles import is_bear
from .diagnostic import capture_diagnostic
from .transitions import TransitionRecorder
from . import __version__, __addon_version__


def signature(app, profile):
    return app.combat_signature(profile)+json.dumps({key: profile.get(key) for key in ('automatic', 'telemetry_box')}, sort_keys=True)


def load_stats(path):
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            return {}
        result = {}
        for npc, record in data.items():
            if str(npc).isdigit() and isinstance(record, dict):
                cost = float(record.get('max_cost', 0))
                fights = int(record.get('fights', 0))
                if 0 <= cost <= 1 and 0 <= fights < 10000000:
                    result[str(npc)] = {'max_cost': cost, 'fights': fights}
        return result
    except (OSError, ValueError, TypeError):
        return {}


def run_automatic(app, hwnd, profile, live):
    # Inclui erros de construcao da politica: antes eles escapavam da thread
    # antes do bloco que criava diagnostico e enviava o resultado para a UI.
    try:
        _run_automatic(app,hwnd,profile,live)
    except Exception as exc:
        capture_diagnostic(app,profile,state='PARADO',reason=str(exc),live=live,stage='inicialização')
        app.log.exception('Falha ao inicializar a operação')
        app.events.put(('end',str(exc)))
        try:
            app.windows_api.release()
        except Exception:
            app.log.exception('Falha ao liberar entrada após erro de inicialização')
        app.stop_event.set()
        app.events.put(('finished',))


def _run_automatic(app, hwnd, profile, live):
    bear=is_bear(profile)
    stats_path=app.data/('automatic_stats-druid-bear.json' if bear else 'automatic_stats-druid-starter.json' if profile.get('class')=='druid' else 'automatic_stats.json')
    cycle=profile.get('operation')=='cycle'
    settings=AutoSettings(**profile['automatic'])
    if cycle:
        policy=SelectedCyclePolicy(settings,load_stats(stats_path),profile['targeting']['attack_neutral'],profile.get('policy',{}).get('minimum_mana',.15),bear=bear)
    else:
        policy=AutoPolicy(settings,load_stats(stats_path),profile['targeting']['attack_neutral'],bear=bear)
    watch = PacketWatch()
    reader = TelemetryReader(profile.get("telemetry_box"))
    frame_errors_since = None
    stable = 0
    key_names = {value: key for key, value in KEYS.items()}
    last_back = None
    movement_requested = False
    check_started = None
    last_decision = None
    packet=base=None
    # Cada transição vai para o log rotativo (uma linha JSON) e as últimas 40
    # entram no diagnostico.json, para reconstruir o que levou à parada.
    recorder=TransitionRecorder(lambda entry: app.log.info(json.dumps({'event':'transition',**entry},ensure_ascii=False)))
    def snapshot(state,reason):
        capture_diagnostic(app,profile,packet,base,state=state,reason=reason,live=live,stage='leitura',
                           transitions=recorder.tail(40))
    snapshot('INICIANDO','Aguardando a primeira leitura do jogo.')
    try:
        import mss
        with mss.mss() as screen:
            while not app.stop_event.is_set():
                if app.windows_api.emergency() or not app.windows_api.focused(hwnd):
                    raise RuntimeError('Ciclo interrompido por F8 ou perda de foco.')
                now = time.monotonic()
                if check_started is None:
                    check_started=now
                frame, geometry = app.windows_api.capture(hwnd, screen)
                base = observe(frame, profile, app.data, now, True, geometry == profile['geometry'])
                try:
                    packet = reader.read(frame,now)
                except ValueError as exc:
                    stable = 0
                    if frame_errors_since is None:
                        frame_errors_since = now
                    if now-frame_errors_since > 2.0:
                        try:
                            diagnostic_crop(frame,app.data,exc,box=profile.get('telemetry_box'),reader_box=reader.box)
                        except OSError:
                            app.log.exception('Não foi possível salvar o recorte da faixa')
                        raise RuntimeError(str(exc)+' Veja Avançado → Ver última faixa capturada.')
                    app.events.put(('auto_status', 'Aguardando leitura íntegra do addon; nenhuma nova tecla.'))
                    app.stop_event.wait(.15)
                    continue
                frame_errors_since = None
                watch.check(packet, now)
                errors = setup_errors(packet,require_skin=not cycle,require_next=not cycle,require_attack=not bear and not(cycle and packet.flag(4)))
                attack_vk = parse_key(profile['keys']['attack'])
                if attack_vk in (packet.interact_vk, packet.next_vk, packet.back_vk):
                    conflict='Magia ofensiva precisa de tecla diferente de interagir, próximo alvo e andar para trás.'
                    if live: raise RuntimeError(conflict)
                    errors.append(conflict)
                last_back = key_names.get(packet.back_vk)
                if live:
                    decision = policy.step(base, packet)
                    recorder.record(decision, packet, base)
                    app.events.put(('auto_tick', base, packet, decision, True, None))
                    summary=(decision.state,decision.reason,decision.stop)
                    if summary!=last_decision:
                        app.log.info(json.dumps({'event':'cycle_state','state':decision.state,'reason':decision.reason,'stop':decision.stop,'npc':packet.npc_id,'caps':packet.caps,'flags':packet.flags,'target_level':packet.target_level,'token':packet.token,'known_skin':packet.known_skin,'known_rank':packet.known_rank,'free_bags':packet.free_bags,'profile':profile.get('combat_mode')},ensure_ascii=False))
                        last_decision=summary
                    if decision.stop:
                        snapshot(decision.state,decision.reason)
                        break
                    if decision.action:
                        if decision.action == 'last' and packet.last_vk == attack_vk:
                            raise RuntimeError('Use uma tecla diferente da macro para Target Last Target.')
                        pair_keys = {'set_focus':packet.focus_set_vk, 'get_focus':packet.focus_get_vk,
                                     'last':packet.last_vk, 'next':packet.next_vk, 'corpse':packet.corpse_vk}
                        if decision.action in pair_keys and pair_keys[decision.action] in (0, 0x77, attack_vk, packet.interact_vk, packet.back_vk):
                            raise RuntimeError('Confira os atalhos de seleção, foco, movimento e macro.')
                        action_keys = {'set_focus':key_names.get(packet.focus_set_vk), 'get_focus':key_names.get(packet.focus_get_vk), 'last': key_names.get(packet.last_vk), 'attack': profile['keys']['attack'], 'interact': key_names.get(packet.interact_vk),
                                       'next': key_names.get(packet.next_vk), 'back': last_back,
                                       'corpse': key_names.get(packet.corpse_vk)}
                        if app.windows_api.geometry(hwnd) != profile['geometry']:
                            raise RuntimeError('A janela mudou antes do comando automático.')
                        if decision.action == 'interact':
                            movement_requested = True
                        app.windows_api.tap(action_keys[decision.action], hwnd, app.stop_event)
                        app.log.info(json.dumps({'event': 'automatic_action', 'state': decision.state,
                                                  'action': decision.action, 'npc': packet.npc_id,
                                                  'mana': base.mana}, ensure_ascii=False))
                else:
                    from .core import Decision
                    check=selected_eligible if cycle else eligibility
                    allowed, text = check(packet, base, profile['targeting']['attack_neutral'])
                    if not base.valid:
                        errors.extend(base.errors or ('Confira as regiões calibradas.',))
                    if not base.geometry_ok:
                        errors.append('A janela mudou. Capture e calibre novamente.')
                    if not packet.free_bags:
                        errors.append('Bolsas cheias. Libere espaço antes de iniciar.')
                    valid = base.valid and base.geometry_ok and not errors and allowed
                    stable = stable+1 if valid else 0
                    detail = errors[0] if errors else text
                    blocked=not valid and now-check_started>=15
                    decision = Decision('VERIFICAÇÃO BLOQUEADA' if blocked else 'DIAGNÓSTICO AUTOMÁTICO', detail,stop=blocked)
                    approved = signature(app, profile) if stable >= 5 else None
                    app.events.put(('auto_tick', base, packet, decision, False, approved))
                    if approved or blocked:
                        snapshot(decision.state,decision.reason)
                    if blocked:
                        app.log.info(json.dumps({'event':'verification_blocked','reason':detail,'free_bags':packet.free_bags},ensure_ascii=False))
                        break
                    if approved and profile.get('_check_once'):
                        break
                    if policy.started is not None and now-policy.started > 120:
                        break
                    if policy.started is None:
                        policy.started = now
                app.stop_event.wait(.15)
    except Exception as exc:
        snapshot('PARADO',str(exc))
        app.log.exception('Falha no ciclo automático')
        app.events.put(('end', str(exc)))
    finally:
        if live and movement_requested and last_back:
            try:
                app.windows_api.cancel_movement(last_back, hwnd)
            except Exception:
                app.log.exception('Não foi possível cancelar Click to Move')
                app.events.put(('auto_status', 'Não foi possível confirmar a parada do movimento. Pare o personagem no jogo.'))
        try:
            app.windows_api.release()
        except Exception:
            app.log.exception('Falha ao liberar teclado')
        if live:
            try:
                save_profile(stats_path, policy.stats)
            except OSError as exc:
                app.events.put(('end', 'Não foi possível salvar o custo de mana observado: '+str(exc)))
        app.stop_event.set()
        app.events.put(('finished',))


class AutoPanel:
    """Controlador dos botões da janela principal; não cria outra janela."""
    def __init__(self, app):
        self.app = app
        self.dialog = app.root  # Apenas o seletor nativo de arquivo usa parent.
        self.values = app.ui.values
        self.status = app.reason

    def install(self, ask=True):
        """Instala/atualiza o addon. ask=False usa a pasta do WoW já salva (se existir)."""
        from . import addon_setup
        if self.app.busy():
            return
        wow_dir = self.app.profile.get('wow_dir')
        if ask or not wow_dir or not Path(wow_dir).is_dir():
            filename = filedialog.askopenfilename(parent=self.dialog, title='Selecione Wow.exe dentro da pasta _forever_ do WoW', filetypes=[('World of Warcraft', '*.exe')])
            if not filename:
                return
        try:
            if ask or not wow_dir or not Path(wow_dir).is_dir():
                wow_dir = addon_setup.wow_dir_from_exe(filename)
            target = addon_setup.install(wow_dir)
            self.app.profile['wow_dir'] = str(wow_dir)   # usado pelo relatório de rendimento e pelo menu
            save_profile(self.app.profile_path, self.app.profile)
            self.status.configure(text=addon_setup.done_message(target))
        except Exception as exc:
            self.app.notify('Não foi possível instalar o addon: '+str(exc))
        refresh = getattr(self.app.ui, 'refresh_addon', None)
        if refresh:
            refresh()

    def pick_strip(self):
        if self.app.busy() or self.app.snapshot is None:
            self.app.notify('Pare a operação e capture o jogo em Preparar antes de ajustar a faixa.')
            return
        def save(box):
            packet = read_packet(self.app.snapshot, box)
            self.app.profile['telemetry_box'] = box
            self.app.auto_checked = None
            save_profile(self.app.profile_path, self.app.profile)
            self.status.configure(text=f'Faixa reconhecida. NPC {packet.npc_id}; Skinning {packet.skill}.')
        self.app.select_region(self.app.snapshot, 'Selecione a faixa inteira: três linhas, sem margem', save)

    def start(self, live):
        app = self.app
        if app.busy():
            app.notify('Pare a operação atual primeiro.')
            return
        try:
            validate_profile(app.profile, app.data)
            bear=is_bear(app.profile)
            defaults=AutoSettings()
            config = {name: getattr(defaults,name) if bear and name in ('reserve','initial_cost','margin') else float(var.get().replace(',', '.'))/multiplier for name, (var, multiplier) in self.values.items()}
            config['cast_interval'] = float(app.cast_interval.get().replace(',', '.'))
            settings = AutoSettings(**config)
            settings.validate()
            if app.profile.get('operation')=='cycle' and settings.maximum_session>300:
                raise ValueError('O ciclo em um alvo permite sessões de até 5 minutos.')
            key = app.keys['attack'].get().strip().upper()
            parse_key(key)
            app.profile['keys']['attack'] = key
            app.profile.setdefault('policy',{})['minimum_mana']=.15 if bear else float(app.minimum_mana.get().replace(',','.'))/100
            from .core import WarlockSettings
            WarlockSettings(minimum_mana=app.profile['policy']['minimum_mana']).validate()
            app.profile['targeting']['attack_neutral'] = bool(app.attack_neutral.get())
            app.profile['automatic'] = asdict(settings)
            if live and app.auto_checked != signature(app, app.profile):
                raise ValueError('Execute o diagnóstico automático com esta configuração e confira as leituras. Precisa de cinco leituras válidas.')
            save_profile(app.profile_path, app.profile)
            profile = json.loads(json.dumps(app.profile))
            profile['_check_once'] = True
            if not live:
                app.auto_checked = None
            hwnd = app.selected_window()
        except Exception as exc:
            app.notify(str(exc))
            return
        def begin():
            if not app.windows_api.focused(hwnd):
                raise ValueError('Volte ao jogo antes de terminar a contagem.')
            app.stop_event.clear()
            app.worker = threading.Thread(target=run_automatic, args=(app, hwnd, profile, live), daemon=True)
            app.worker.start()
        capture_diagnostic(app,profile,state='CONTAGEM',reason='Configuração aceita. Aguardando voltar ao WoW durante a contagem.',live=live)
        app.ui.show('Farm')
        app.countdown(begin, hwnd=hwnd)
