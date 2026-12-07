import argparse
import sys
from dataclasses import asdict
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import queue
import tempfile
import threading
import time
import tkinter as tk
from tkinter import messagebox
from PIL import Image, ImageDraw
from . import __version__
from .theme import BG, PANEL, TEXT, MUTED, PURPLE, OK, SURFACE_2, HOVER, ACCENT_HOVER, DANGER_BG, DANGER_HOVER, FONT, FONT_BOLD
from .core import FeralPolicy, WarlockPolicy, WarlockSettings, DruidStarterPolicy, DruidBearPolicy
from .profiles import druid_starter, druid_bear, uses_mana, is_bear, restore_druid
from .vision import regions_for, calibrate, observe, save_profile, validate_profile
from .windows import Windows, parse_key
from .skinning import MARKERS, SkinningPolicy, SkinningObservation, calibrate_marker, import_reference, read_markers, validate_skinning


BASE = Path(__file__).resolve().parents[1]
ASSETS = BASE / "assets"


def set_window_icon(root):
    """Ícone do SanTTos Farm na janela e na barra de tarefas (assets/santtos.ico)."""
    try:
        if sys.platform == "win32" and (ASSETS / "santtos.ico").exists():
            root.iconbitmap(default=str(ASSETS / "santtos.ico"))
        elif (ASSETS / "santtos-64.png").exists():
            root._santtos_icon = tk.PhotoImage(file=str(ASSETS / "santtos-64.png"))
            root.iconphoto(True, root._santtos_icon)
    except Exception:
        pass


class App:
    def __init__(self, root, demo=False):
        self.root, self.demo = root, demo
        self.root.title(f"SanTTos Farm {__version__}")
        set_window_icon(self.root)
        self.root.geometry("980x840")
        self.root.minsize(880, 800)
        self.root.configure(bg=BG)
        self.data = Path(tempfile.mkdtemp(prefix="druid-demo-")) if demo else BASE / "data"
        self.data.mkdir(parents=True, exist_ok=True)
        self.profile_path = self.data / "profile.json"
        self.profile = druid_bear()
        if self.profile_path.exists():
            try:
                loaded = json.loads(self.profile_path.read_text(encoding="utf-8"))
                if loaded.get("class") != "druid":
                    self.profile_path.with_name("profile-before-druid.json").write_bytes(self.profile_path.read_bytes())
                if loaded.get('combat_profile_version') != 1:
                    self.profile_path.with_name('profile-before-0.6.3.json').write_bytes(self.profile_path.read_bytes())
                self.profile = restore_druid(loaded)
                save_profile(self.profile_path,self.profile)
            except (ValueError, OSError) as exc:
                messagebox.showwarning("Perfil", f"Não foi possível abrir o perfil: {exc}")
        self.windows_api = None if demo else Windows()
        self.profile.setdefault("targeting", {}).setdefault("attack_neutral", True)
        self.events = queue.Queue()
        self.stop_event = threading.Event()
        self.worker = None
        self.snapshot = None
        self.last_observation = None
        self.window_list = []
        self.regions = regions_for(self.profile)
        self.pending = False
        self.generation = 0
        self.checked_profile = None
        self.diag_frames = 0
        self.skin_checked = None
        self.skin_dialog = None
        self.skin_status = None
        self.auto_checked = None
        self.auto_panel = None
        self.log = logging.getLogger("santtosfarm")
        self.log.setLevel(logging.INFO)
        handler = RotatingFileHandler(self.data / "session.log", maxBytes=5_000_000, backupCount=6, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
        self.log.addHandler(handler)
        self.build_ui()
        self.refresh_windows()
        if demo:
            self.prepare_demo()
        self.root.after(80, self.pump)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    def label(self, parent, text, size=11, color=TEXT, bold=False, **kwargs):
        return tk.Label(parent, text=text, font=(FONT_BOLD if bold else FONT, size), fg=color, bg=parent["bg"], **kwargs)

    def button(self, parent, text, command, accent=False, kind=None):
        """Botão plano com realce ao passar o mouse. kind: 'accent', 'danger' ou neutro."""
        kind = kind or ("accent" if accent else "neutral")
        normal, hover = {"accent": (PURPLE, ACCENT_HOVER), "danger": (DANGER_BG, DANGER_HOVER)}.get(kind, (SURFACE_2, HOVER))
        button = tk.Button(parent, text=text, command=command, bg=normal, fg="#ffffff",
                           activebackground=hover, activeforeground="white", relief="flat", bd=0,
                           highlightthickness=0, padx=16, pady=8, cursor="hand2",
                           font=(FONT_BOLD if kind != "neutral" else FONT, 10),
                           disabledforeground="#6b7390")
        button._colors = (normal, hover)
        def enter(_):
            if str(button["state"]) != "disabled":
                button.configure(bg=button._colors[1])
        def leave(_):
            button.configure(bg=button._colors[0])
        button.bind("<Enter>", enter)
        button.bind("<Leave>", leave)
        return button

    def recolor(self, button, normal, hover):
        """Troca as cores de um botão criado por button() mantendo o realce."""
        button._colors = (normal, hover)
        button.configure(bg=normal, activebackground=hover)

    def build_ui(self):
        from .dashboard import Dashboard
        from .autoui import AutoPanel
        self.ui = Dashboard(self)
        self.auto_panel = AutoPanel(self)
        self.update_regions()

    def notify(self, text):
        from .diagnostic import capture_diagnostic
        self.last_error=text
        capture_diagnostic(self,state='ATENÇÃO',reason=text)
        self.reason.configure(text=text)
        self.state.configure(text="ATENÇÃO")
        self.ui.refresh()

    def select_region(self, frame, title, callback):
        self.ui.select_region(frame, title, callback)

    def import_profile(self):
        if self.busy():
            self.notify("Pare a operação antes de importar um perfil.")
            return
        from tkinter import filedialog
        import shutil
        filename = filedialog.askopenfilename(parent=self.root,
            title="Selecione profile.json dentro da pasta data da versão anterior",
            filetypes=[("Perfil do SanTTos Farm", "*.json")])
        if not filename:
            return
        try:
            source = Path(filename)
            profile = json.loads(source.read_text(encoding="utf-8"))
            if profile.get("class") not in ("warlock","druid","feral"):
                raise ValueError("Escolha um perfil anterior do SanTTos Farm.")
            validate_profile(profile, source.parent)
            profile = druid_bear(profile) if is_bear(self.profile) or is_bear(profile) else druid_starter(profile)
            templates = {region["template"] for region in profile["regions"].values()
                         if region.get("kind") == "template"}
            if profile.get("skinning"):
                try:
                    validate_skinning(profile["skinning"], profile["geometry"], source.parent)
                except (ValueError, KeyError, OSError):
                    profile.pop("skinning", None)  # Piloto incompleto não impede recuperar as barras válidas.
                else:
                    templates.update(region["template"] for region in profile["skinning"]["markers"].values())
            with tempfile.TemporaryDirectory(dir=self.data) as staged:
                for name in templates:
                    shutil.copy2(source.parent/name, Path(staged)/name)
                if self.profile_path.exists():
                    backup = Path(tempfile.mkdtemp(prefix="backup-before-import-", dir=self.data))
                    shutil.copy2(self.profile_path, backup/"profile.json")
                    for old in self.data.glob("*.png"):
                        shutil.copy2(old, backup/old.name)
                for name in templates:
                    shutil.copy2(Path(staged)/name, self.data/name)
            self.profile = profile
            self.regions = regions_for(profile)
            self.profile.setdefault("targeting", {}).setdefault("attack_neutral", True)
            self.profile.setdefault("automatic", {})
            self.snapshot = None
            self.checked_profile = self.skin_checked = self.auto_checked = None
            self.keys["attack"].set(profile.get("keys", {}).get("attack", "1"))
            self.attack_neutral.set(profile["targeting"]["attack_neutral"])
            if hasattr(self.ui,'operation'):
                self.ui.operation.set('Combate + loot + esfola · um alvo' if profile['operation']=='cycle' else 'Farm de couro · contínuo')
            if hasattr(self.ui,'combat_mode'):
                self.ui.combat_mode.set('Urso / macro' if is_bear(profile) else 'Druida iniciante / mana')
                self.ui.refresh_calibration_rows()
            from .automatic import AutoSettings
            defaults = AutoSettings()
            for name, (var, multiplier) in self.ui.values.items():
                var.set(f'{profile["automatic"].get(name, getattr(defaults, name))*multiplier:g}')
            self.cast_interval.set(str(profile["automatic"].get("cast_interval", profile.get("policy", {}).get("cast_interval", 3))))
            save_profile(self.profile_path, self.profile)
            self.update_regions()
            self.ui.show("Farm")
            self.reason.configure(text="Perfil anterior importado. Mantenha a mesma posição/tamanho do WoW e clique em Verificar jogo.")
        except Exception as exc:
            self.notify("Não foi possível importar: "+str(exc))

    def update_regions(self):
        for name, widget in self.region_status.items():
            done = name in self.profile.get("regions", {})
            widget.configure(text="✓ Salvo" if done else "○ Pendente", fg=OK if done else MUTED)
        if hasattr(self, "ui"):
            self.ui.refresh()

    def targeting_changed(self):
        self.stop()
        self.profile["targeting"]["attack_neutral"] = bool(self.attack_neutral.get())
        self.checked_profile = None
        self.auto_checked = None
        save_profile(self.profile_path, self.profile)
        self.reason.configure(text="Filtro de alvos atualizado. Confira a reação no diagnóstico antes de reiniciar.")

    def refresh_windows(self):
        if self.demo:
            self.window_list = [(0, "Demonstração com imagem sintética")]
        else:
            self.window_list = self.windows_api.windows()
        self.window_choice["values"] = [f"{title} [{hwnd}]" for hwnd, title in self.window_list]
        if self.window_list:
            self.window_choice.current(0)
        else:
            self.window_choice.set("")
        if hasattr(self, "ui"):
            self.ui.refresh()

    def selected_window(self):
        index = self.window_choice.current()
        hwnd = self.window_list[index][0] if 0 <= index < len(self.window_list) else None
        # O WoW reaberto ganha outra janela: a antiga deixa de existir. Procura de novo
        # sozinho em vez de esperar uma janela que não volta mais.
        stale = hwnd is None or (not self.demo and self.windows_api is not None
                                 and hasattr(self.windows_api, "is_window") and not self.windows_api.is_window(hwnd))
        if stale and not self.demo:
            self.refresh_windows()
            if not self.window_list:
                raise ValueError("Abra o WoW. O app não encontrou a janela do jogo.")
            hwnd = self.window_list[0][0]
        if hwnd is None:
            raise ValueError("Abra o WoW e clique em Atualizar para selecionar a janela.")
        return hwnd

    def stop(self):
        self.generation += 1
        self.pending = False
        self.stop_event.set()
        self.state.configure(text="PARADO")
        self.reason.configure(text="Parada solicitada. F8 também funciona com o jogo em foco.")
        if hasattr(self, "ui"):
            self.ui.refresh()

    def busy(self):
        return self.pending or (self.worker and self.worker.is_alive())

    def countdown(self, callback, seconds=5, hwnd=None):
        """Contagem antes de agir. Com hwnd, o app traz o WoW para a frente
        sozinho e, se ainda não estiver na frente no fim, espera até 15 s."""
        self.pending = True
        self.generation += 1
        token = self.generation
        api = self.windows_api if hwnd is not None and not self.demo else None
        if api is not None:
            try:
                if api.activate(hwnd):
                    self.reason.configure(text="O WoW foi trazido para a frente. Ajuste o alvo se precisar; começa ao fim da contagem.")
            except Exception:
                self.log.exception("Não foi possível trazer o WoW para a frente")
        def run_callback():
            self.pending = False
            try:
                callback()
            except Exception as exc:
                self.notify(str(exc))
                self.state.configure(text="PARADO")
                self.ui.refresh()
        def wait_focus(left):
            if token != self.generation:
                return
            if self.windows_api.emergency():
                self.stop()
                return
            if api.focused(hwnd):
                run_callback()
                return
            if left <= 0:
                self.pending = False
                self.notify("O WoW não ficou em primeiro plano. Clique na janela do WoW e tente de novo.")
                self.state.configure(text="PARADO")
                self.ui.refresh()
                return
            if left % 4 == 0:
                try:
                    api.activate(hwnd)
                except Exception:
                    pass
            self.state.configure(text=f"AGUARDANDO O WOW NA FRENTE · {left//2} s")
            self.root.after(500, lambda: wait_focus(left - 1))
        def tick(left):
            if token != self.generation:
                return
            if self.windows_api and self.windows_api.emergency():
                self.stop()
                return
            self.state.configure(text=f"VOLTAR AO WOW · {left} s")
            if left:
                self.root.after(1000, lambda: tick(left - 1))
            elif api is not None and not api.focused(hwnd):
                wait_focus(30)
            else:
                run_callback()
        tick(seconds)
        self.ui.refresh()

    def capture_countdown(self):
        if self.busy():
            self.notify("Pare a sessão antes de capturar outra imagem.")
            return
        try:
            hwnd = self.selected_window()
        except Exception as exc:
            self.notify(str(exc))
            return
        if self.demo:
            self.prepare_demo()
            return
        def capture():
            import mss
            if not self.windows_api.focused(hwnd):
                raise ValueError("O WoW precisa estar em primeiro plano ao fim da contagem.")
            with mss.mss() as screen:
                frame, geometry = self.windows_api.capture(hwnd, screen)
            previous = self.profile.get("geometry")
            self.checked_profile = None
            self.skin_checked = None
            self.auto_checked = None
            if previous and previous != geometry:
                self.profile["regions"] = {}
                self.update_regions()
            self.profile["geometry"] = geometry
            self.snapshot = frame
            save_profile(self.profile_path, self.profile)
            self.capture_status.configure(text=f"Captura pronta: {frame.width} × {frame.height}. Selecione as regiões abaixo.")
            self.state.configure(text="CAPTURA PRONTA")
            self.ui.show("Preparar")
            self.ui.refresh()
        self.countdown(capture, hwnd=hwnd)

    def pick(self, name):
        if self.busy():
            self.notify("Pare a sessão antes de calibrar.")
            return
        if self.snapshot is None:
            self.notify("Capture a janela do jogo primeiro.")
            return
        def save(box):
            region = calibrate(self.snapshot, name, box, self.data)
            self.profile["regions"][name] = asdict(region)
            self.checked_profile = None
            self.skin_checked = None
            self.auto_checked = None
            save_profile(self.profile_path, self.profile)
            self.update_regions()
        self.select_region(self.snapshot, self.regions[name], save)

    def start(self, live):
        if self.busy():
            self.notify("Pare a sessão atual antes de iniciar outra.")
            return
        try:
            validate_profile(self.profile, self.data)
            keys = {name: var.get().strip().upper() for name, var in self.keys.items()}
            for value in keys.values():
                parse_key(value)
            if len(set(keys.values())) != len(keys):
                raise ValueError("As ações precisam usar teclas diferentes.")
            self.profile["keys"] = keys
            self.profile["targeting"] = {"attack_neutral": bool(self.attack_neutral.get())}
            policy_values = {"cast_interval": float(self.cast_interval.get().replace(",", ".")),
                             "minimum_mana": .15 if is_bear(self.profile) else float(self.minimum_mana.get().replace(",", ".")) / 100}
            if self.profile.get("class")=="druid":
                policy_values["maximum_session"]=float(self.ui.values["maximum_session"][0].get().replace(",","."))*60
                if not .5 <= policy_values["maximum_session"]/60 <= 5:
                    raise ValueError("O treino em um alvo permite sessões de 0,5 a 5 minutos.")
                self.profile.setdefault("automatic",{})["maximum_session"]=policy_values["maximum_session"]
            WarlockSettings(**policy_values).validate()
            self.profile["policy"] = policy_values
            save_profile(self.profile_path, self.profile)
            hwnd = self.selected_window()
            # Copie a configuração: a thread nunca lê valores mutáveis da interface.
            profile = json.loads(json.dumps(self.profile))
            profile['_check_once']=True
            if not live:
                self.checked_profile=None
            if live and self.checked_profile != self.combat_signature(profile):
                raise ValueError("Execute primeiro o diagnóstico com este perfil e confira as leituras.\nSão necessárias pelo menos cinco leituras válidas antes do teste com teclas.")
        except Exception as exc:
            self.notify(str(exc))
            return
        def begin():
            if not self.demo and not self.windows_api.focused(hwnd):
                raise ValueError("O WoW precisa estar em primeiro plano.")
            self.stop_event.clear()
            self.diag_frames = 0
            self.worker = threading.Thread(target=self.run, args=(hwnd, profile, live), daemon=True)
            self.worker.start()
        self.ui.show(self.ui.tools_page)
        self.countdown(begin, 5 if not self.demo else 0, hwnd=hwnd)

    def run(self, hwnd, profile, live):
        if is_bear(profile):
            policy = DruidBearPolicy(WarlockSettings(**profile.get('policy',{})))
        elif profile.get("class")=="druid" and uses_mana(profile):
            policy = DruidStarterPolicy(WarlockSettings(**profile.get("policy",{})))
        elif profile.get("class")=="warlock":
            policy = WarlockPolicy(WarlockSettings(**profile.get("policy",{})),profile.get("profession","Skinning"))
        else:
            policy = FeralPolicy()
        policy.reset()
        self.log.info(json.dumps({"event": "session", "class": profile.get("class", "feral"),
                                  "profession": profile.get("profession"), "live": live}, ensure_ascii=False))
        try:
            if self.demo:
                screen = None
            else:
                import mss
                screen = mss.mss()
            try:
                while not self.stop_event.is_set():
                    captured_at = time.monotonic()
                    if self.windows_api and self.windows_api.emergency():
                        self.events.put(("end", "Parada de emergência F8."))
                        break
                    if self.demo:
                        frame, geometry, focused = self.snapshot.copy(), profile["geometry"], True
                    else:
                        focused = self.windows_api.focused(hwnd)
                        if not focused:
                            self.events.put(("end", "O WoW perdeu o foco."))
                            break
                        frame, geometry = self.windows_api.capture(hwnd, screen)
                    obs = observe(frame, profile, self.data, captured_at, focused,
                                  geometry == profile["geometry"])
                    decision = policy.step(obs)
                    self.events.put(("tick", obs, decision, live))
                    if not live and profile.get('_check_once') and policy.valid_frames>=5 and not decision.stop:
                        break
                    if decision.stop:
                        self.log.info(json.dumps({"event": "stop", "reason": decision.reason}, ensure_ascii=False))
                        break
                    if decision.action:
                        if live:
                            # Reconfere foco e parada imediatamente antes de cada tecla.
                            if self.windows_api.geometry(hwnd) != profile["geometry"]:
                                raise RuntimeError("A geometria do jogo mudou antes do comando.")
                            self.windows_api.tap(profile["keys"][decision.action], hwnd, self.stop_event)
                        self.log.info(json.dumps({"event": "action" if live else "simulation",
                                                  "action": decision.action, "health": obs.health,
                                                  "resource": obs.energy}, ensure_ascii=False))
                    self.stop_event.wait(0.15)
            finally:
                if screen:
                    screen.close()
        except Exception as exc:
            self.log.exception("Falha na sessão")
            self.events.put(("end", str(exc)))
        finally:
            if self.windows_api:
                try:
                    self.windows_api.release()
                except Exception:
                    self.log.exception("Falha ao soltar tecla")
            self.stop_event.set()
            self.events.put(("finished",))

    def combat_signature(self, profile):
        return json.dumps({key: profile.get(key) for key in ("class", "combat_mode", "profession", "geometry", "regions", "keys", "policy", "targeting")}, sort_keys=True)

    def open_automatic(self):
        self.ui.show(self.ui.tools_page)

    def skin_signature(self, profile):
        return json.dumps({"geometry": profile.get("geometry"), "skinning": profile.get("skinning"),
                           "combat": profile.get("regions", {}).get("combat")}, sort_keys=True)

    def open_skinning(self):
        self.ui.show("Avançado")

    def set_skin_status(self, text):
        if self.skin_status and self.skin_status.winfo_exists():
            self.skin_status.configure(text=text)

    def use_skin_reference(self):
        if self.busy():
            self.notify("Pare a sessão antes de importar a referência.")
            return
        try:
            geometry = self.profile.get("geometry")
            if geometry is None:
                raise ValueError("Capture a janela do jogo primeiro.")
            self.profile["skinning"] = import_reference(BASE / "reference", geometry, self.data)
            self.skin_checked = None
            save_profile(self.profile_path, self.profile)
            self.set_skin_status("Referência importada. Execute o diagnóstico com o cursor sobre o cadáver já saqueado.")
        except Exception as exc:
            self.notify(str(exc))

    def pick_skin_marker(self, name):
        if self.busy():
            self.notify("Pare a sessão antes de calibrar.")
            return
        if self.snapshot is None:
            self.notify("Use Capturar em 5 s na janela principal primeiro.")
            return
        def save(box):
            config = self.profile.setdefault("skinning", {"size": list(self.snapshot.size), "markers": {}})
            if config.get("size") != list(self.snapshot.size):
                config = {"size": list(self.snapshot.size), "markers": {}}
                self.profile["skinning"] = config
            config["markers"][name] = calibrate_marker(self.snapshot, name, box, self.data)
            self.skin_checked = None
            save_profile(self.profile_path, self.profile)
            self.set_skin_status("Marcador salvo: " + MARKERS[name] + ".")
        self.select_region(self.snapshot, MARKERS[name], save)

    def start_skinning(self, live):
        if self.busy():
            self.notify("Pare a sessão atual antes de iniciar este teste.")
            return
        try:
            validate_profile(self.profile, self.data)
            validate_skinning(self.profile.get("skinning"), self.profile["geometry"], self.data)
            if live and self.skin_checked != self.skin_signature(self.profile):
                raise ValueError("Execute primeiro o diagnóstico de Skinning e confira o reconhecimento dos dois textos.")
            profile = json.loads(json.dumps(self.profile))
            hwnd = self.selected_window()
        except Exception as exc:
            self.notify(str(exc))
            return
        self.set_skin_status("Volte ao jogo na contagem e deixe o cursor sobre o cadáver já saqueado.")
        def begin():
            if not self.windows_api.focused(hwnd):
                raise ValueError("O WoW precisa estar em primeiro plano.")
            self.stop_event.clear()
            self.worker = threading.Thread(target=self.run_skinning, args=(hwnd, profile, live), daemon=True)
            self.worker.start()
        self.countdown(begin, hwnd=hwnd)

    def run_skinning(self, hwnd, profile, live):
        policy = SkinningPolicy()
        signature = self.skin_signature(profile)
        try:
            import mss
            with mss.mss() as screen:
                while not self.stop_event.is_set():
                    if self.windows_api.emergency() or not self.windows_api.focused(hwnd):
                        raise RuntimeError("Teste de Skinning interrompido por F8 ou perda de foco.")
                    timestamp = time.monotonic()
                    cursor = self.windows_api.cursor_position(hwnd)
                    frame, geometry = self.windows_api.capture(hwnd, screen)
                    base = observe(frame, profile, self.data, timestamp, True, geometry == profile["geometry"])
                    flags, scores = read_markers(frame, profile["skinning"], self.data)
                    obs = SkinningObservation(timestamp, flags["dead"], flags["skinnable"], cursor,
                                              True, base.geometry_ok, base.valid, base.combat, base.health,
                                              scores["dead"], scores["skinnable"], flags["loot_open"])
                    decision = policy.step(obs)
                    self.events.put(("skin_tick", obs, decision, live, signature))
                    if decision.stop:
                        break
                    if decision.action:
                        if live:
                            if self.windows_api.geometry(hwnd) != profile["geometry"]:
                                raise RuntimeError("A janela mudou antes do clique.")
                            self.windows_api.right_click(hwnd, obs.cursor, self.stop_event)
                        self.log.info(json.dumps({"event": "skinning_click" if live else "skinning_simulation",
                                                  "dead_score": obs.dead_score, "skin_score": obs.skin_score}, ensure_ascii=False))
                    self.stop_event.wait(.15)
        except Exception as exc:
            self.log.exception("Falha no teste de Skinning")
            self.events.put(("end", str(exc)))
        finally:
            try:
                self.windows_api.release()
            except Exception:
                self.log.exception("Falha ao liberar entrada")
            self.stop_event.set()
            self.events.put(("finished",))

    def pump(self):
        if self.windows_api and self.busy() and self.windows_api.emergency():
            self.stop()
        try:
            while True:
                event = self.events.get_nowait()
                if event[0] == "tick":
                    _, o, d, live = event
                    self.last_observation = o
                    if not live and o.valid and o.geometry_ok and o.focused and not d.stop:
                        self.diag_frames += 1
                        if self.diag_frames >= 5:
                            self.checked_profile = self.combat_signature(self.profile)
                    pct = lambda v: "—" if v is None else f"{v:.0%}"
                    reaction = {"red": "vermelho", "yellow": "amarelo", "red_yellow": "vermelho/amarelo", "green": "verde", "ambiguous": "ambígua", "unknown": "não reconhecida"}[o.target_reaction]
                    resource = 'Ataque por macro' if is_bear(self.profile) else f'Mana {pct(o.mana)}'
                    self.metrics.configure(text=f"Vida {pct(o.health)}   {resource}   Alvo {pct(o.target_health)}   Reação {reaction}   Permitido {'sim' if o.attackable else 'não'}")
                    self.state.configure(text=d.state if live else f"DIAGNÓSTICO · {d.state}")
                    self.reason.configure(text=d.reason + (f" Próxima ação simulada: {d.action}." if d.action and not live else ""))
                    hud = getattr(self.ui, "hud_update", None)
                    if hud: hud(o, None, d, live)
                elif event[0] == "skin_tick":
                    _, o, d, live, signature = event
                    if not live and d.action == "right_click":
                        self.skin_checked = signature
                    self.state.configure(text=d.state if live else "DIAGNÓSTICO · " + d.state)
                    self.metrics.configure(text=f"Morto {'sim' if o.dead else 'não'} ({o.dead_score:.0%})   Esfolável {'sim' if o.skinnable else 'não'} ({o.skin_score:.0%})   Itens {'aberto' if o.loot_open else 'não reconhecido'}")
                    self.reason.configure(text=d.reason)
                    self.set_skin_status(d.reason)
                elif event[0] == "auto_tick":
                    _, o, p, d, live, approved = event
                    if approved:
                        self.auto_checked = approved
                    if live and d.stop and d.state!='CONCLUÍDO':
                        self.auto_checked=None
                    self.state.configure(text=d.state)
                    pct = lambda v: '—' if v is None else f'{v:.0%}'
                    resource = 'Urso / macro' if is_bear(self.profile) else f'mana {pct(o.mana)}'
                    free_bags=str(p.free_bags) if p.cap(32) else 'não confirmado'
                    self.metrics.configure(text=f'NPC {p.npc_id} · nível {p.target_level} · couro {"confirmado" if p.known_skin == 1 else "desconhecido"} · Skinning {p.skill} · vida {pct(o.health)} · {resource} · espaços livres {free_bags}')
                    text = d.reason + (' Diagnóstico liberado; confira as leituras antes de iniciar.' if approved else '')
                    self.reason.configure(text=text)
                    hud = getattr(self.ui, "hud_update", None)
                    if hud: hud(o, p, d, live)
                    self.ui.on_packet(p)
                elif event[0] == "auto_status":
                    self.reason.configure(text=event[1])
                elif event[0] == "end":
                    self.auto_checked=self.checked_profile=None
                    self.state.configure(text="PARADO")
                    self.reason.configure(text=event[1])
                elif event[0] == "finished":
                    if str(self.state["text"]).startswith("DIAGNÓSTICO") and self.ui.is_verified():
                        self.state.configure(text="VERIFICAÇÃO CONCLUÍDA")
                        self.reason.configure(text="Leituras verificadas. Confira os valores acima e use o botão principal para iniciar o modo escolhido.")
                    elif self.state['text'] in ('CONCLUÍDO', 'VERIFICAÇÃO BLOQUEADA'):
                        pass  # Preserva o resultado concreto, inclusive a razão do bloqueio.
                    elif "PARADO" not in self.state["text"] and "SKINNING" not in self.state["text"]:
                        self.state.configure(text="SESSÃO ENCERRADA")
                    self.ui.refresh()
        except queue.Empty:
            pass
        self.ui.refresh()
        self.root.after(80, self.pump)

    def prepare_demo(self):
        frame = Image.new("RGB", (800, 450), "#252838")
        draw = ImageDraw.Draw(frame)
        boxes = {"health": [40, 55, 270, 68], "energy": [40, 85, 270, 98],
                 "target": [460, 55, 690, 68], "hostile": [460, 25, 570, 35],
                 "cat": [40, 370, 60, 390], "combat": [100, 370, 120, 390]}
        for name, color in (("health", "#00c050"), ("energy", "#0055ff"), ("target", "#00c050"),
                            ("hostile", "#f02020"), ("cat", "#a478ed"), ("combat", "#e59530")):
            if name not in self.regions:
                continue
            draw.rectangle(boxes[name], fill=color)
            region = calibrate(frame, name, boxes[name], self.data)
            self.profile["regions"][name] = asdict(region)
        self.profile["geometry"] = [0, 0, 800, 450]
        self.snapshot = frame
        self.capture_status.configure(text="Demonstração sintética. O envio de teclas está desativado.")
        self.update_regions()

    def close(self):
        self.stop_event.set()
        if self.worker and self.worker.is_alive():
            self.worker.join(timeout=1)
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo", action="store_true", help="Interface com imagem sintética, sem entrada de teclado.")
    args = parser.parse_args()
    if sys.platform == "win32":
        # Barra de tarefas agrupa e mostra o ícone do SanTTos Farm (não o do Python).
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("SanTTos.Farm")
        except Exception:
            pass
    if not args.demo:
        # Configure DPI antes de inicializar o Tk para manter as coordenadas consistentes.
        Windows()
    root = tk.Tk()
    try:
        App(root, args.demo)
    except Exception as exc:
        messagebox.showerror("SanTTos Farm", str(exc))
        root.destroy()
        raise
    root.mainloop()


if __name__ == "__main__":
    main()
