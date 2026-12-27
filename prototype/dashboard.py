"""Interface de uma janela; captura, ajustes e operação no mesmo aplicativo."""
import tkinter as tk
from tkinter import ttk
import time
from .theme import (BG, PANEL, TEXT, MUTED, PURPLE, SURFACE_2, BORDER, TEAL, OK, WARN, DANGER,
                    ACCENT_HOVER, FONT, FONT_BOLD, state_color)
from . import __version__
from .automatic import AutoSettings
from .profiles import is_bear, druid_bear, druid_starter
from .vision import WARLOCK_REGIONS, regions_for, save_profile
from .farms import FARMS, COMING, by_key, farm_for_tab

GREEN = OK


class Dashboard:
    def __init__(self, app):
        self.app = app
        self.page = 'Início'
        self.farm = None          # farm aberto (farms.FARMS); None = menu de entrada
        self.picker = None
        self.last_packet = None
        width=min(1080, app.root.winfo_screenwidth()-80)
        height=min(760, app.root.winfo_screenheight()-80)
        app.root.geometry(f'{width}x{height}')
        app.root.minsize(min(940,width), min(680,height))
        self.style_widgets()
        self.session = {'started': None, 'cycles': 0, 'skins': 0, 'last_state': None, 'live': False}
        shell = self.shell = tk.Frame(app.root, bg=BG)
        shell.pack(fill='both', expand=True)
        top = tk.Frame(shell, bg=BG, padx=24, pady=16)
        top.pack(fill='x')
        self.logo(top).pack(side='left', padx=(0, 12))
        titles = tk.Frame(top, bg=BG)
        titles.pack(side='left')
        title_row = tk.Frame(titles, bg=BG)
        title_row.pack(anchor='w')
        app.label(title_row, 'SanTTos Farm', 21, bold=True).pack(side='left')
        app.label(title_row, f'  v{__version__}', 10, MUTED).pack(side='left', pady=(8, 0))
        # Aviso de versão nova no GitHub: só aparece quando existe uma (tela limpa).
        self.update_label = tk.Label(title_row, text='', font=(FONT_BOLD, 10), fg=WARN, bg=BG, cursor='hand2')
        self.update_label.bind('<Button-1>', lambda e: self.run_update())
        self.update_result = None
        self.updating = False
        app.root.after(4000, self.check_updates)
        self.profile_label=app.label(titles, 'Druida  /  Skinning', 10, TEAL)
        self.profile_label.pack(anchor='w')
        self.stop_button = app.button(top, '■  PARAR  ·  F8', app.stop, kind='danger')
        self.stop_button.pack(side='right')
        self.status_pill = tk.Frame(top, bg=SURFACE_2, padx=12, pady=7)
        self.status_pill.pack(side='right', padx=12)
        self.status_dot = tk.Canvas(self.status_pill, width=10, height=10, bg=SURFACE_2, highlightthickness=0)
        self.status_dot.pack(side='left', padx=(0, 8))
        self.status_dot_item = self.status_dot.create_oval(1, 1, 9, 9, fill=MUTED, outline='')
        self.status_text = app.label(self.status_pill, 'Parado', 10, TEXT, bold=True)
        self.status_text.pack(side='left')
        self.nav = tk.Frame(shell, bg=BG, padx=24)
        self.nav.pack(fill='x')
        tk.Frame(shell, bg=BORDER, height=1).pack(fill='x', padx=24)
        self.nav_buttons = {}
        self.nav_bars = {}
        self.nav_tabs = {}
        for name, icon in (('Início', '⌂'), ('Farm', '⚔'), ('Pesca', '🎣'), ('Leilão', '💰'), ('Preparar', '⚙'), ('Avançado', '☰'),
                           ('Addon', '🧩')):
            tab = tk.Frame(self.nav, bg=BG, cursor='hand2')
            self.nav_tabs[name] = tab
            tab.pack(side='left', padx=(0, 18))
            label = tk.Label(tab, text=f'{icon}  {name}', font=(FONT_BOLD, 11), fg=MUTED, bg=BG, cursor='hand2', pady=6)
            label.pack()
            bar = tk.Frame(tab, bg=BG, height=3)
            bar.pack(fill='x')
            for widget in (tab, label):
                widget.bind('<Button-1>', lambda e, n=name: self.show(n))
                widget.bind('<Enter>', lambda e, l=label, n=name: l.configure(fg=TEXT) if n != self.page else None)
                widget.bind('<Leave>', lambda e, l=label, n=name: l.configure(fg=MUTED) if n != self.page else None)
            self.nav_buttons[name] = label
            self.nav_bars[name] = bar
        # Bolinha na aba Addon: amarela quando falta instalar ou atualizar.
        self.nav_buttons['Addon'].configure(text='🧩  Addon    ')
        self.addon_tab_dot = tk.Label(self.nav_tabs['Addon'], text='●', font=(FONT, 9), fg=MUTED, bg=BG, cursor='hand2')
        self.addon_tab_dot.place(relx=1.0, x=-2, y=7, anchor='ne')
        self.addon_tab_dot.bind('<Button-1>', lambda e: self.show('Addon'))
        self.content = tk.Frame(shell, bg=BG, padx=24, pady=12)
        self.content.pack(fill='both', expand=True)
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)
        self.pages = {}
        self.page_hosts = {}
        self.page_canvases = {}
        for name in self.nav_buttons:
            host = tk.Frame(self.content, bg=BG)
            host.grid(row=0, column=0, sticky='nsew')
            canvas = tk.Canvas(host, bg=BG, highlightthickness=0, yscrollincrement=22)
            scroll = ttk.Scrollbar(host, orient='vertical', command=canvas.yview)
            scroll.pack(side='right', fill='y')
            canvas.pack(side='left', fill='both', expand=True)
            canvas.configure(yscrollcommand=scroll.set)
            frame = tk.Frame(canvas, bg=BG)
            item = canvas.create_window(0,0,window=frame,anchor='nw')
            frame.bind('<Configure>', lambda e,c=canvas: c.configure(scrollregion=c.bbox('all')))
            canvas.bind('<Configure>', lambda e,c=canvas,i=item: c.itemconfigure(i,width=e.width))
            self.pages[name] = frame
            self.page_hosts[name] = host
            self.page_canvases[name] = canvas
        self.build_footer()
        self.tools_page = 'Avançado'      # testes de um alvo e farm parado (sem rota)
        self.build_farm()
        self.build_prepare()
        self.build_advanced()
        from .routeui import RoutePanel
        self.route_panel = RoutePanel(app, self, self.pages['Farm'])
        from .fishui import FishPanel
        self.fish_panel = FishPanel(app, self, self.pages['Pesca'])
        from .leilaoui import AuctionPanel
        self.auction_panel = AuctionPanel(app, self, self.pages['Leilão'])
        self.build_addon_page(self.pages['Addon'])
        for name in ('Preparar', 'Avançado'):
            self.back_link(self.pages[name])
        self.build_home()
        self.go_home()
        app.root.bind('<F8>', lambda event: app.stop())
        app.root.bind('<Escape>', lambda event: self.cancel_picker())
        app.root.bind('<Return>', self.confirm_picker)
        app.root.bind('<MouseWheel>', self.scroll_page)
        app.root.bind('<Button-4>', lambda e: self.scroll_page(e,-1))
        app.root.bind('<Button-5>', lambda e: self.scroll_page(e,1))
        for var in [*app.keys.values(), app.cast_interval, app.minimum_mana, *[v[0] for v in self.values.values()]]:
            var.trace_add('write', self.settings_changed)
        self.refresh()

    def card(self, parent, title):
        card = tk.Frame(parent, bg=PANEL, padx=18, pady=14, highlightthickness=1,
                        highlightbackground=BORDER, highlightcolor=BORDER)
        head = tk.Frame(card, bg=PANEL)
        head.pack(anchor='w', fill='x', pady=(0, 10))
        tk.Frame(head, bg=PURPLE, width=4, height=18).pack(side='left', padx=(0, 10))
        self.app.label(head, title, 12, bold=True).pack(side='left')
        return card

    # ------------------------------------------------------------ atualização pelo GitHub
    UPDATE_EVERY_MS = 30*60*1000

    def check_updates(self):
        import threading
        from . import updater
        box = {}
        threading.Thread(target=lambda: box.setdefault('v', updater.remote_version()), daemon=True).start()
        def wait(tries=0):
            if 'v' not in box and tries < 40:
                self.app.root.after(500, lambda: wait(tries+1))
                return
            remote = box.get('v')
            if remote and updater.is_newer(remote, __version__) and not self.updating:
                self.remote_version = remote
                self.update_label.configure(text=f'   ●  v{remote} disponível · atualizar')
                self.update_label.pack(side='left', pady=(8, 0))
            self.app.root.after(self.UPDATE_EVERY_MS, self.check_updates)
        wait()

    def run_update(self):
        from tkinter import messagebox
        import threading
        from . import updater
        remote = getattr(self, 'remote_version', None)
        if not remote or self.updating:
            return
        if self.session.get('live'):
            messagebox.showinfo('SanTTos Farm', 'Pare o farm (F8) antes de atualizar.')
            return
        if not messagebox.askyesno('Atualizar o SanTTos Farm',
                                   f'Baixar a versão {remote} do GitHub e atualizar agora?\n\n'
                                   'Seu perfil, suas rotas e seus ajustes ficam como estão.'):
            return
        from .app import BASE
        self.updating = True
        self.update_label.configure(text='   Atualizando…', cursor='watch')
        box = {}
        def work():
            try:
                box['ok'] = updater.update(BASE, __version__)
            except Exception as error:
                box['erro'] = str(error) or error.__class__.__name__
        threading.Thread(target=work, daemon=True).start()
        def wait():
            if not box:
                self.app.root.after(400, wait)
                return
            self.updating = False
            if 'erro' in box:
                self.update_label.configure(text=f'   ●  v{remote} disponível · atualizar', cursor='hand2')
                messagebox.showerror('SanTTos Farm', f'Não deu para atualizar: {box["erro"]}\nConfira a internet e tente de novo.')
                return
            changed, added, failed = box['ok']
            self.update_label.configure(text=f'   ✓  v{remote} baixada · feche e abra o app', cursor='arrow')
            extra = f'\n\nNão deu para trocar (em uso): {", ".join(failed)}' if failed else ''
            messagebox.showinfo('SanTTos Farm',
                                f'Pronto: versão {remote} baixada.\n\n'
                                '1. Feche e abra o SanTTos Farm.\n'
                                '2. Na aba Addon, clique em Atualizar e dê /reload no WoW.'+extra)
        wait()

    def logo(self, parent):
        """Brasão do SanTTos Farm (assets/santtos.png); sem o arquivo, a marca antiga desenhada."""
        from pathlib import Path
        art = Path(__file__).resolve().parents[1]/'assets'/'santtos.png'
        if art.exists():
            try:
                from PIL import Image, ImageTk
                self.logo_image = ImageTk.PhotoImage(Image.open(art).resize((52, 52), Image.LANCZOS))
                return tk.Label(parent, image=self.logo_image, bg=BG, bd=0)
            except Exception:
                pass
        canvas = tk.Canvas(parent, width=44, height=44, bg=BG, highlightthickness=0)
        canvas.create_oval(2, 2, 42, 42, fill=PURPLE, outline='')
        canvas.create_oval(6, 6, 38, 38, fill='#6d43e0', outline='')
        canvas.create_polygon(14, 30, 18, 15, 31, 11, 28, 25, smooth=True, fill=TEAL, outline='')
        canvas.create_line(15, 30, 28, 14, fill='#0f766e', width=2)
        return canvas

    def style_widgets(self):
        style = ttk.Style(self.app.root)
        try:
            style.theme_use('clam')
        except Exception:
            pass
        style.configure('TCombobox', fieldbackground=SURFACE_2, background=SURFACE_2, foreground=TEXT,
                        arrowcolor=TEXT, bordercolor=BORDER, lightcolor=SURFACE_2, darkcolor=SURFACE_2,
                        selectbackground=SURFACE_2, selectforeground=TEXT, padding=6)
        style.map('TCombobox', fieldbackground=[('readonly', SURFACE_2), ('disabled', BG)],
                  foreground=[('disabled', MUTED)], background=[('active', BORDER)])
        style.configure('Vertical.TScrollbar', background=SURFACE_2, troughcolor=BG, bordercolor=BG,
                        arrowcolor=MUTED, lightcolor=SURFACE_2, darkcolor=SURFACE_2)
        style.map('Vertical.TScrollbar', background=[('active', BORDER)])
        root = self.app.root
        root.option_add('*TCombobox*Listbox.background', SURFACE_2)
        root.option_add('*TCombobox*Listbox.foreground', TEXT)
        root.option_add('*TCombobox*Listbox.selectBackground', PURPLE)
        root.option_add('*TCombobox*Listbox.selectForeground', '#ffffff')
        root.option_add('*TCombobox*Listbox.font', (FONT, 10))

    def meter(self, parent, title, color):
        """Barra de progresso desenhada (vida, alvo)."""
        box = tk.Frame(parent, bg=PANEL)
        head = tk.Frame(box, bg=PANEL)
        head.pack(fill='x')
        self.app.label(head, title, 9, MUTED).pack(side='left')
        value = self.app.label(head, '—', 9, TEXT, bold=True)
        value.pack(side='right')
        canvas = tk.Canvas(box, width=170, height=10, bg=SURFACE_2, highlightthickness=0)
        canvas.pack(fill='x', pady=(4, 0))
        bar = canvas.create_rectangle(0, 0, 0, 10, fill=color, outline='')
        box.meter = (canvas, bar, value, color)
        return box

    def set_meter(self, box, fraction):
        canvas, bar, value, color = box.meter
        try:
            width = max(int(canvas.winfo_width()), 170)
        except Exception:
            width = 170
        if fraction is None:
            canvas.coords(bar, 0, 0, 0, 10)
            value.configure(text='—')
            return
        fraction = max(0.0, min(1.0, float(fraction)))
        fill = DANGER if fraction < .3 else WARN if fraction < .55 else color
        canvas.coords(bar, 0, 0, int(width*fraction), 10)
        canvas.itemconfigure(bar, fill=fill)
        value.configure(text=f'{fraction:.0%}')

    def hud_update(self, observation, packet, decision, live):
        """Atualiza barras, indicador de status e contadores da sessão."""
        session = self.session
        self.set_meter(self.health_meter, getattr(observation, 'health', None))
        self.set_meter(self.target_meter, getattr(observation, 'target_health', None))
        if packet is not None:
            skin = 'couro conhecido' if packet.known_skin == 1 else 'couro ?'
            self.target_info.configure(text=f'NPC {packet.npc_id or "—"} · nv {packet.target_level or "—"} · {skin}')
        if live:
            if not session['live']:
                session.update(started=time.monotonic(), cycles=0, skins=0, last_state=None, live=True)
            previous = session['last_state']
            if decision.state != previous:
                if decision.state == 'COURO':
                    session['skins'] += 1
                if decision.state == 'CONCLUÍDO' or (decision.action == 'next' and 'Ciclo ' in decision.reason):
                    session['cycles'] += 1
            session['last_state'] = decision.state
        self.update_session_tile()

    def update_session_tile(self):
        session = self.session
        if session['started'] is None:
            self.session_value.configure(text='—')
            return
        elapsed = int(time.monotonic()-session['started'])
        self.session_value.configure(text=f'{elapsed//60:02d}:{elapsed%60:02d}')
        cycles, skins = session['cycles'], session['skins']
        self.session_detail.configure(text=f"{cycles} {'ciclo' if cycles == 1 else 'ciclos'} · "
                                           f"{skins} {'esfola' if skins == 1 else 'esfolas'}")

    def update_status_pill(self):
        try:
            state = str(self.app.state['text'])
        except Exception:
            return
        color = state_color(state)
        self.status_dot.itemconfigure(self.status_dot_item, fill=color)
        self.status_text.configure(text=(state[:28]+'…') if len(state) > 29 else state.capitalize())
        self.state_dot.itemconfigure(self.state_dot_item, fill=color)
        self.app.state.configure(fg=color)
        if self.session['live'] and not self.app.busy():
            self.session['live'] = False

    def hint(self, parent, text, width=780):
        label = self.app.label(parent, text, 10, MUTED, wraplength=width, justify='left', anchor='w')
        label.pack(anchor='w', fill='x', pady=4)
        return label

    def field(self, parent, label, variable, width=7):
        group = tk.Frame(parent, bg=parent['bg'])
        group.pack(side='left', padx=(0, 22))
        self.app.label(group, label, 10, MUTED).pack(anchor='w')
        entry = tk.Entry(group, textvariable=variable, width=width, bg=SURFACE_2, fg=TEXT,
                         insertbackground=TEXT, relief='flat', font=(FONT, 12),
                         disabledbackground=BG, disabledforeground='#5d6582', readonlybackground=BG,
                         highlightthickness=1, highlightbackground=BORDER, highlightcolor=PURPLE)
        entry.pack(anchor='w', pady=(6, 0), ipady=5)
        self.edit_widgets.append(entry)
        return entry

    def build_footer(self):
        app = self.app
        footer = tk.Frame(self.shell, bg=PANEL, padx=24, pady=14)
        footer.pack(side='bottom', fill='x')
        tk.Frame(self.shell, bg=BORDER, height=1).pack(side='bottom', fill='x')
        tiles = self.footer_tiles = tk.Frame(footer, bg=PANEL)
        tiles.pack(side='right', padx=(18, 0))
        self.health_meter = self.meter(tiles, 'SUA VIDA', OK)
        self.health_meter.grid(row=0, column=0, sticky='ew', padx=(0, 16))
        self.target_meter = self.meter(tiles, 'VIDA DO ALVO', DANGER)
        self.target_meter.grid(row=0, column=1, sticky='ew', padx=(0, 16))
        session = tk.Frame(tiles, bg=PANEL)
        session.grid(row=0, column=2, rowspan=2, sticky='n')
        app.label(session, 'SESSÃO', 9, MUTED).pack(anchor='w')
        self.session_value = app.label(session, '—', 16, TEXT, bold=True)
        self.session_value.pack(anchor='w')
        self.session_detail = app.label(session, '0 ciclos · 0 esfolas', 9, TEAL)
        self.session_detail.pack(anchor='w')
        self.target_info = app.label(tiles, 'NPC — · nv — · couro ?', 9, MUTED)
        self.target_info.grid(row=1, column=0, columnspan=2, sticky='w', pady=(6, 0))
        left = self.footer_left = tk.Frame(footer, bg=PANEL)
        left.pack(side='left', fill='x', expand=True)
        state_row = tk.Frame(left, bg=PANEL)
        state_row.pack(anchor='w')
        self.state_dot = tk.Canvas(state_row, width=12, height=12, bg=PANEL, highlightthickness=0)
        self.state_dot.pack(side='left', padx=(0, 8))
        self.state_dot_item = self.state_dot.create_oval(1, 1, 11, 11, fill=MUTED, outline='')
        app.state = app.label(state_row, 'PARADO', 14, PURPLE, bold=True)
        app.state.pack(side='left')
        app.reason = app.label(left, 'Comece pelo botão principal. Ele indica o próximo passo.', 10, TEXT,
                               wraplength=460, justify='left', anchor='w')
        app.reason.pack(anchor='w', fill='x', pady=(4, 2))
        app.metrics = app.label(left, 'Vida —   Mana —   Alvo —', 9, MUTED, wraplength=460, justify='left', anchor='w')
        app.metrics.pack(anchor='w')

    def build_farm(self):
        app = self.app
        page = self.pages[self.tools_page]
        self.edit_widgets = []
        self.heading = app.label(page, 'Testes sem rota: um alvo ou farm parado', 19, bold=True)
        self.heading.pack(anchor='w', pady=(0, 12))
        mode_row=tk.Frame(page,bg=BG)
        mode_row.pack(fill='x',pady=(0,10))
        app.label(mode_row,'Modo',10,MUTED,width=7,anchor='w').pack(side='left',padx=(0,6))
        self.operation=tk.StringVar(value='Combate + loot + esfola · um alvo' if app.profile.get('operation','cycle')=='cycle' else 'Farm de couro · contínuo')
        self.operation_choice=ttk.Combobox(mode_row,textvariable=self.operation,state='readonly',width=36,
            values=['Combate + loot + esfola · um alvo','Farm de couro · contínuo'])
        self.operation_choice.pack(side='left')
        self.operation_choice.bind('<<ComboboxSelected>>',self.operation_changed)
        profile_row=tk.Frame(page,bg=BG)
        profile_row.pack(fill='x',pady=(0,10))
        app.label(profile_row,'Perfil',10,MUTED,width=7,anchor='w').pack(side='left',padx=(0,6))
        self.combat_mode=tk.StringVar(value='Urso / macro' if is_bear(app.profile) else 'Druida iniciante / mana')
        self.combat_choice=ttk.Combobox(profile_row,textvariable=self.combat_mode,state='readonly',width=36,
            values=['Urso / macro','Druida iniciante / mana'])
        self.combat_choice.pack(side='left')
        self.combat_choice.bind('<<ComboboxSelected>>',self.combat_changed)
        ready = self.ready_card = self.card(page, 'Próximo passo')
        ready.pack(fill='x', pady=(0, 12))
        steps = tk.Frame(ready, bg=PANEL)
        steps.pack(anchor='w', fill='x')
        self.step_chips = {}
        for key, text in (('game', 'Jogo selecionado'), ('regions', 'Regiões salvas'), ('verified', 'Verificado nesta sessão')):
            chip = tk.Frame(steps, bg=SURFACE_2, padx=12, pady=7)
            chip.pack(side='left', padx=(0, 10))
            icon = app.label(chip, '○', 11, MUTED, bold=True)
            icon.pack(side='left', padx=(0, 6))
            label = app.label(chip, text, 10, TEXT)
            label.pack(side='left')
            self.step_chips[key] = (icon, label, text)
        self.checklist = steps
        self.next_hint = self.hint(ready, '')
        options = self.card(page, 'Opções do farm')
        options.pack(fill='x', pady=(0, 12))
        app.keys = {'attack': tk.StringVar(value=app.profile.get('keys', {}).get('attack', '1'))}
        defaults = AutoSettings()
        config = app.profile.get('automatic', {})
        self.values = {}
        for name, multiplier in [('reserve', 100), ('initial_cost', 100), ('margin', 100), ('maximum_session', 1/60)]:
            value = config.get(name, getattr(defaults, name))
            self.values[name] = (tk.StringVar(value=f'{value*multiplier:g}'), multiplier)
        app.cast_interval = tk.StringVar(value=str(config.get('cast_interval', app.profile.get('policy', {}).get('cast_interval', 3.0))))
        app.minimum_mana = tk.StringVar(value=str(round(app.profile.get('policy', {}).get('minimum_mana', .15)*100)))
        fields = tk.Frame(options, bg=PANEL)
        fields.pack(fill='x')
        self.field(fields, 'Tecla do ataque / macro', app.keys['attack'])
        self.field(fields, 'Sessão (min)', self.values['maximum_session'][0])
        self.reserve_entry=self.field(fields, 'Reserva de mana (%)', self.values['reserve'][0])
        app.attack_neutral = tk.BooleanVar(value=app.profile['targeting']['attack_neutral'])
        checkbox = tk.Checkbutton(fields, text='Incluir alvos amarelos', variable=app.attack_neutral,
                                  command=app.targeting_changed, bg=PANEL, fg=TEXT, selectcolor=BG,
                                  activebackground=PANEL, activeforeground=TEXT, font=('Segoe UI', 10))
        checkbox.pack(side='left', padx=8, pady=(18,0))
        self.edit_widgets.append(checkbox)
        self.mana_hint = self.hint(options, '')
        actions = tk.Frame(self.ready_card, bg=PANEL)
        actions.pack(fill='x', pady=(10, 0))
        self.primary = app.button(actions, 'Preparar o jogo', self.primary_action, True)
        self.primary.configure(font=(FONT_BOLD, 12), pady=12, padx=22)
        self.primary.pack(side='left')
        self.verify = app.button(actions, 'Verificar novamente', lambda: self.start_selected(False))
        self.verify.pack(side='left', padx=12)
        from .diagnostic import copy_diagnostic
        self.copy_diagnostic_button=app.button(actions,'Ver / copiar diagnóstico',lambda:copy_diagnostic(app))
        self.copy_diagnostic_button.pack(side='left')
        self.hint(page, 'Ciclo em um alvo: luta, saque e esfola quando possível. Você seleciona o alvo inicial. F8 interrompe.')

    def build_prepare(self):
        app = self.app
        page = self.pages['Preparar']
        app.label(page, 'Configuração inicial', 19, bold=True).pack(anchor='w', pady=(0,10))
        columns = tk.Frame(page, bg=BG)
        columns.pack(fill='both', expand=True)
        left = tk.Frame(columns, bg=BG)
        left.pack(side='left', fill='both', expand=True, padx=(0,12))
        right = tk.Frame(columns, bg=BG, width=360)
        right.pack(side='left', fill='both')
        game = self.card(left, '1  Selecionar o jogo')
        game.pack(fill='x', pady=(0,10))
        row = tk.Frame(game, bg=PANEL)
        row.pack(fill='x')
        app.window_choice = ttk.Combobox(row, state='readonly', width=30)
        app.window_choice.pack(side='left', fill='x', expand=True, padx=(0,8))
        app.window_choice.bind('<<ComboboxSelected>>', self.window_changed)
        self.refresh_button = app.button(row, 'Atualizar', app.refresh_windows)
        self.refresh_button.pack(side='left')
        bars = self.card(left, '2  Mostrar onde estão as barras')
        bars.pack(fill='both', expand=True)
        row = tk.Frame(bars, bg=PANEL)
        row.pack(fill='x')
        app.capture_button = app.button(row, 'Capturar jogo em 5 s', app.capture_countdown, True)
        app.capture_button.pack(side='left')
        app.capture_status = self.hint(bars, 'Volte ao WoW durante a contagem. Depois ajuste cada região.', 520)
        grid = tk.Frame(bars, bg=PANEL)
        grid.pack(fill='x', pady=4)
        grid.columnconfigure(0, weight=1)
        app.region_status = {}
        self.calibration_buttons = []
        self.calibration_rows = {}
        titles = {'health':'Sua vida (barra cheia)', 'energy':'Sua mana (barra cheia)',
                  'target':'Vida do alvo (barra cheia)', 'hostile':'Nome vermelho ou amarelo',
                  'combat':'Ícone que aparece em combate'}
        for i, name in enumerate(WARLOCK_REGIONS):
            title=app.label(grid, titles.get(name, WARLOCK_REGIONS[name]), 10)
            title.grid(row=i,column=0,sticky='w',pady=2)
            label = app.label(grid, 'Pendente', 9, MUTED)
            label.grid(row=i,column=1,padx=10)
            app.region_status[name] = label
            button = app.button(grid, 'Ajustar', lambda n=name: app.pick(n))
            button.configure(pady=4,padx=9)
            button.grid(row=i,column=2,pady=2)
            self.calibration_buttons.append(button)
            self.calibration_rows[name]=(title,label,button)
        self.refresh_calibration_rows()
        addon = self.card(right, '3  Conferir o addon e os atalhos')
        addon.pack(fill='x', pady=(0,10))
        self.hint(addon, 'Se a faixa colorida já aparece no jogo, o addon já está instalado.', 310)
        self.install_button = app.button(addon, 'Instalar / atualizar addon', lambda: app.auto_panel.install())
        self.install_button.pack(anchor='w', pady=6)
        self.hint(addon, 'No WoW: ative Click to Move e Saque automático.\n\nAtalhos sugeridos:\nF — Interagir com alvo\nTab — Próximo inimigo\nS — Andar para trás\n1 — Ataque ou macro\n\nUrso / macro: entre na forma antes de iniciar. Não exige uma magia direta no slot 1.', 310)
        learn = self.card(right, 'Ensinar quais mobs dão couro')
        learn.pack(fill='both',expand=True)
        self.hint(learn, 'Uma vez por tipo: mate, selecione o cadáver, saqueie e esfole manualmente. Depois o app reconhece os próximos antes da luta.', 310)
        app.button(learn, 'Ir para o Farm', lambda:self.show('Farm')).pack(anchor='w',pady=8)

    def build_advanced(self):
        app = self.app
        page = self.pages['Avançado']
        app.label(page, 'Ajustes', 19, bold=True).pack(anchor='w', pady=(14,10))
        options = self.card(page, 'Intervalo do ataque e estimativa de mana')
        options.pack(fill='x', pady=(0,10))
        row = tk.Frame(options, bg=PANEL)
        row.pack(fill='x')
        self.cost_entry=self.field(row, 'Custo inicial (%)', self.values['initial_cost'][0])
        self.margin_entry=self.field(row, 'Margem extra (%)', self.values['margin'][0])
        self.field(row, 'Intervalo do ataque (s)', app.cast_interval)
        self.hint(options, 'Urso / macro: repete sua tecla no intervalo configurado, sem exigir mana ou fúria mínima. O app não escolhe as habilidades da macro. No perfil iniciante, custo + reserva + margem controlam a mana.')
        tools = self.card(page, 'Ajustes de leitura')
        tools.pack(fill='x', pady=(0,10))
        self.hint(tools, 'A faixa de três linhas é localizada automaticamente. Se falhar, atualize o addon e confira o recorte capturado.')
        row = tk.Frame(tools, bg=PANEL)
        row.pack(fill='x',pady=3)
        app.button(row, 'Ajustar faixa do addon', lambda:app.auto_panel.pick_strip()).pack(side='left')
        app.button(row, 'Importar perfil anterior…', app.import_profile).pack(side='left',padx=10)
        app.button(tools, 'Ver última faixa capturada', self.show_strip_diagnostic).pack(anchor='w',pady=(8,0))
        tests = self.card(page, 'Testes isolados · não fazem o ciclo completo')
        tests.pack(fill='x')
        row = tk.Frame(tests, bg=PANEL)
        row.pack(fill='x')
        app.button(row,'Ler combate',lambda:app.start(False)).pack(side='left')
        app.live_button = app.button(row,'Testar só o ataque',lambda:app.start(True))
        app.live_button.pack(side='left',padx=10)
        self.minimum_mana_entry=self.field(row, 'Mana mínima do teste (%)', app.minimum_mana,5)
        app.skin_status = self.hint(tests, 'Piloto de esfola: exige cadáver já saqueado e cursor sobre ele.')
        row = tk.Frame(tests, bg=PANEL)
        row.pack(fill='x',pady=3)
        app.button(row,'Usar referência 1642 × 773',app.use_skin_reference).pack(side='left')
        for name,title in (('dead','Morto'),('skinnable','Esfolável'),('loot_open','Itens')):
            b=app.button(row,title,lambda n=name:app.pick_skin_marker(n)); b.configure(padx=9)
            b.pack(side='left',padx=4)
        row = tk.Frame(tests,bg=PANEL)
        row.pack(fill='x',pady=3)
        app.button(row,'Ler esfola',lambda:app.start_skinning(False)).pack(side='left')
        self.skin_live = app.button(row,'Testar só a esfola',lambda:app.start_skinning(True))
        self.skin_live.pack(side='left',padx=10)
        if app.demo:
            app.live_button.configure(state='disabled')
            self.skin_live.configure(state='disabled')

    # ------------------------------------------------------------ menu de entrada
    def build_home(self):
        app, page = self.app, self.pages['Início']
        app.label(page, 'Qual farm vamos fazer?', 21, bold=True).pack(anchor='w')
        self.hint(page, 'Escolha um farm para abrir as telas dele. Para trocar depois, clique em ⌂ Início.')
        # Aviso só quando o addon precisa de atenção; o resto fica na aba Addon.
        self.addon_banner = tk.Frame(page, bg=SURFACE_2, padx=14, pady=10, cursor='hand2')
        self.addon_banner_text = app.label(self.addon_banner, '', 11, WARN)
        self.addon_banner_text.pack(side='left')
        self.addon_banner_go = app.button(self.addon_banner, 'Abrir aba Addon', lambda: self.show('Addon'), True)
        self.addon_banner_go.pack(side='right')
        for widget in (self.addon_banner, self.addon_banner_text):
            widget.bind('<Button-1>', lambda e: self.show('Addon'))
        self.home_grid_anchor = grid = tk.Frame(page, bg=BG)
        grid.pack(fill='x', pady=(14, 0))
        grid.grid_columnconfigure(0, weight=1, uniform='farm')
        grid.grid_columnconfigure(1, weight=1, uniform='farm')
        self.home_cards = {}
        last = app.profile.get('last_farm')
        items = [('farm', farm) for farm in FARMS] + [('coming', item) for item in COMING]
        for index, (kind, item) in enumerate(items):
            card = self.farm_card(grid, item, last) if kind == 'farm' else self.coming_card(grid, *item)
            card.grid(row=index//2, column=index % 2, sticky='nsew', padx=(0 if index % 2 == 0 else 8, 8 if index % 2 == 0 else 0), pady=(0, 14))
        self.home_note = app.label(page, '', 10, MUTED, wraplength=760, justify='left')
        self.home_note.pack(anchor='w', pady=(4, 0))

    def back_link(self, page):
        """Preparar e Avançado deixaram de ser abas: abrem de dentro do Farm e voltam por aqui."""
        first = page.winfo_children()[0] if page.winfo_children() else None
        link = tk.Label(page, text='←  Voltar para o Couro', font=(FONT, 10), fg=TEAL, bg=BG, cursor='hand2')
        link.bind('<Button-1>', lambda e: self.show('Farm'))
        if first is not None:
            link.pack(anchor='w', pady=(0, 8), before=first)
        else:
            link.pack(anchor='w', pady=(0, 8))

    # ------------------------------------------------------------ aba Addon
    def build_addon_page(self, page):
        """Aba Addon (canto direito, vale para todos os farms): situação, instalar e testar no jogo."""
        app = self.app
        app.label(page, 'Addon do WoW', 21, bold=True).pack(anchor='w')
        self.hint(page, 'O addon desenha a faixa colorida no canto do jogo. É por ela que todos os farms leem o WoW.')

        hero = tk.Frame(page, bg=PANEL, padx=22, pady=20, highlightthickness=1, highlightbackground=BORDER)
        hero.pack(fill='x', pady=(12, 12))
        top = tk.Frame(hero, bg=PANEL)
        top.pack(fill='x')
        self.addon_dot = tk.Canvas(top, width=18, height=18, bg=PANEL, highlightthickness=0)
        self.addon_dot.pack(side='left', padx=(0, 12))
        self.addon_dot_item = self.addon_dot.create_oval(2, 2, 16, 16, fill=MUTED, outline='')
        self.addon_title = app.label(top, '', 17, TEXT, bold=True)
        self.addon_title.pack(side='left')
        self.addon_detail = app.label(hero, '', 10, MUTED, wraplength=760, justify='left', anchor='w')
        self.addon_detail.pack(anchor='w', fill='x', pady=(8, 14))
        buttons = tk.Frame(hero, bg=PANEL)
        buttons.pack(fill='x')
        self.addon_button = app.button(buttons, 'Instalar addon', lambda: app.auto_panel.install(ask=False), True)
        self.addon_button.configure(font=(FONT_BOLD, 11), padx=20, pady=9)
        self.addon_button.pack(side='left')
        self.addon_other = app.button(buttons, 'Trocar pasta do WoW', lambda: app.auto_panel.install(ask=True))
        self.addon_other.pack(side='left', padx=10)

        test = self.card(page, 'Conferir no jogo')
        test.pack(fill='x', pady=(0, 12))
        row = tk.Frame(test, bg=PANEL)
        row.pack(fill='x')
        self.addon_test_button = app.button(row, 'Testar agora', self.test_addon_in_game)
        self.addon_test_button.pack(side='left')
        app.label(row, 'Com o WoW aberto e o personagem no mundo. O app olha a tela por 1 segundo.', 10, MUTED).pack(side='left', padx=12)
        self.addon_checks = tk.Frame(test, bg=PANEL)
        self.addon_checks.pack(fill='x', pady=(10, 0))
        self.show_addon_checks(None)

        steps = tk.Frame(page, bg=BG)
        steps.pack(fill='x')
        steps.grid_columnconfigure(0, weight=1, uniform='steps')
        steps.grid_columnconfigure(1, weight=1, uniform='steps')
        after = self.card(steps, 'Depois de instalar')
        after.grid(row=0, column=0, sticky='nsew', padx=(0, 6))
        moving = self.card(steps, 'Trocou de PC?')
        moving.grid(row=0, column=1, sticky='nsew', padx=(6, 0))
        for parent, lines in ((after, ('Feche o WoW por completo', 'Abra de novo', 'Na lista de addons, ligue SanTTos Farm Telemetry',
                                       'A faixa colorida aparece no canto superior esquerdo')),
                              (moving, ('Copie a pasta SanTTos-Farm inteira', 'Abra o SanTTos Farm.exe (instala o que faltar)',
                                        'Aqui: Instalar addon e escolha o Wow.exe', 'Clique em Testar agora'))):
            for number, line in enumerate(lines, 1):
                item = tk.Frame(parent, bg=PANEL)
                item.pack(fill='x', pady=2)
                tk.Label(item, text=str(number), font=(FONT_BOLD, 9), fg=TEXT, bg=SURFACE_2, width=2).pack(side='left', padx=(0, 10))
                app.label(item, line, 10, TEXT, wraplength=330, justify='left').pack(side='left')
        self.refresh_addon()

    def show_addon_checks(self, checks):
        for child in self.addon_checks.winfo_children():
            child.destroy()
        if not checks:
            self.app.label(self.addon_checks, 'Ainda não testado.', 10, MUTED).pack(anchor='w')
            return
        for ok, text in checks:
            line = tk.Frame(self.addon_checks, bg=PANEL)
            line.pack(fill='x', pady=1)
            self.app.label(line, '✔' if ok else '✖', 11, OK if ok else WARN, bold=True).pack(side='left', padx=(0, 8))
            self.app.label(line, text, 10, TEXT, wraplength=720, justify='left').pack(side='left')

    def test_addon_in_game(self):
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
            import time as clock
            from .telemetry import TelemetryReader
            from .nav_strip import read_nav
            with mss.mss() as screen:
                frame, _ = app.windows_api.capture(hwnd, screen)
            try:
                app.root.lift()
                app.root.focus_force()
            except Exception:
                pass
            reader = TelemetryReader(app.profile.get('telemetry_box'))
            try:
                packet = reader.read(frame, clock.monotonic())
            except ValueError as exc:
                self.show_addon_checks([(False, 'O jogo não está mostrando a faixa do addon. Confira se ele está ligado '
                                                'na lista de addons e se o WoW foi reaberto depois de instalar. (' + str(exc)[:120] + ')')])
                app.reason.configure(text='Addon não encontrado na tela do WoW.')
                return
            nav = read_nav(frame, reader.box)
            checks = [(True, 'Faixa do addon lida: o jogo está conversando com o app.'),
                      (nav is not None, 'Linha de navegação lida (usada pela rota do farm de couro).' if nav is not None
                       else 'Linha de navegação não lida: o addon pode estar desatualizado. Atualize e reabra o WoW.'),
                      (bool(packet.auto_loot), 'Saque automático ligado.' if packet.auto_loot
                       else 'Saque automático desligado: ligue em Interface > Controles.'),
                      (bool(packet.interact_vk), 'Tecla Interagir com alvo configurada.' if packet.interact_vk
                       else 'Tecla Interagir com alvo sem atalho (usada no farm de couro).')]
            self.show_addon_checks(checks)
            app.reason.configure(text='Teste do addon: ' + ('tudo certo.' if all(ok for ok, _ in checks) else 'veja os itens marcados com ✖.'))
        app.countdown(capture, seconds=3, hwnd=hwnd)

    def refresh_addon(self):
        from . import addon_setup
        if not hasattr(self, 'addon_title'):
            return
        try:
            info = addon_setup.describe(self.app.profile.get('wow_dir'))
        except Exception as exc:
            info = {'state': addon_setup.MISSING, 'title': 'Não consegui conferir', 'detail': str(exc),
                    'action': 'Instalar addon', 'text': str(exc)}
        current = info['state'] == addon_setup.CURRENT
        color = OK if current else WARN
        self.addon_title.configure(text=info['title'])
        self.addon_detail.configure(text=info['detail'])
        self.addon_dot.itemconfigure(self.addon_dot_item, fill=color)
        self.addon_button.configure(text=info['action'])
        self.app.recolor(self.addon_button, *((SURFACE_2, '#2a3048') if current else (PURPLE, ACCENT_HOVER)))
        self.addon_tab_dot.configure(fg=OK if current else WARN)
        if hasattr(self, 'addon_banner'):
            if current:
                self.addon_banner.pack_forget()
            else:
                title = info['title']
                self.addon_banner_text.configure(text='⚠  Addon ' + title[0].lower() + title[1:])
                self.addon_banner.pack(fill='x', pady=(10, 0), before=self.home_grid_anchor)

    def farm_card(self, parent, farm, last):
        app = self.app
        card = tk.Frame(parent, bg=PANEL, padx=20, pady=18, highlightthickness=2 if farm.key == last else 1,
                        highlightbackground=PURPLE if farm.key == last else BORDER, cursor='hand2')
        head = tk.Frame(card, bg=PANEL)
        head.pack(fill='x')
        app.label(head, farm.icon, 26, PURPLE).pack(side='left', padx=(0, 12))
        names = tk.Frame(head, bg=PANEL)
        names.pack(side='left', fill='x')
        app.label(names, farm.title, 16, bold=True).pack(anchor='w')
        if farm.key == last:
            app.label(names, 'Último usado', 9, TEAL, bold=True).pack(anchor='w')
        app.label(card, farm.summary, 11, TEXT, wraplength=380, justify='left').pack(anchor='w', pady=(12, 8))
        for point in farm.points:
            app.label(card, '•  ' + point, 10, MUTED, wraplength=380, justify='left').pack(anchor='w', pady=1)
        button = app.button(card, f'Abrir {farm.title}', lambda f=farm: self.choose(f), True)
        button.pack(anchor='w', pady=(14, 0))
        def hover(on, c=card, f=farm):
            c.configure(highlightbackground=ACCENT_HOVER if on else (PURPLE if f.key == app.profile.get('last_farm') else BORDER))
        for widget in [card, head, names, *card.winfo_children(), *head.winfo_children(), *names.winfo_children()]:
            if widget is not button:
                widget.bind('<Button-1>', lambda e, f=farm: self.choose(f))
                widget.bind('<Enter>', lambda e: hover(True))
                widget.bind('<Leave>', lambda e: hover(False))
        self.home_cards[farm.key] = card
        return card

    def coming_card(self, parent, icon, title, text):
        app = self.app
        card = tk.Frame(parent, bg=BG, padx=20, pady=18, highlightthickness=1, highlightbackground=BORDER)
        head = tk.Frame(card, bg=BG)
        head.pack(fill='x')
        app.label(head, icon, 22, MUTED).pack(side='left', padx=(0, 12))
        app.label(head, title, 14, MUTED, bold=True).pack(side='left')
        chip = tk.Label(head, text='EM BREVE', font=(FONT_BOLD, 8), fg=MUTED, bg=SURFACE_2, padx=8, pady=2)
        chip.pack(side='right')
        app.label(card, text, 10, MUTED, wraplength=380, justify='left').pack(anchor='w', pady=(10, 0))
        return card

    def choose(self, farm):
        app = self.app
        if app.busy() and self.farm is not None and farm.key != self.farm.key:
            app.notify(f'Pare o {self.farm.title} antes de abrir outro farm.')
            return
        self.farm = farm
        if app.profile.get('last_farm') != farm.key:
            app.profile['last_farm'] = farm.key
            try:
                save_profile(app.profile_path, app.profile)
            except Exception:
                app.log.exception('Não foi possível salvar o último farm')
        self.update_nav()
        self.show(farm.start)

    def go_home(self):
        self.show('Início')
        self.refresh_addon()

    def update_nav(self):
        visible = ['Início', *(self.farm.tabs if self.farm else ())]
        for tab in self.nav_tabs.values():
            tab.pack_forget()
        self.nav_tabs['Addon'].pack(side='right', padx=(18, 4))     # sempre visível, no canto direito
        for name in visible:
            self.nav_tabs[name].pack(side='left', padx=(0, 18))
        # Vida, alvo e esfolas no rodapé são do farm de couro.
        couro = self.farm is not None and self.farm.key == 'couro'
        if couro and not self.footer_tiles.winfo_manager():
            self.footer_tiles.pack(side='right', padx=(18, 0), before=self.footer_left)
            self.app.metrics.pack(anchor='w')
        elif not couro and self.footer_tiles.winfo_manager():
            self.footer_tiles.pack_forget()
            self.app.metrics.pack_forget()
        if not self.app.busy():
            key = self.farm.key if self.farm else None
            self.app.reason.configure(text={None: 'Escolha um farm para começar.',
                                            'pesca': 'Siga os passos da aba Pesca: Ensaio primeiro, depois Pescar.',
                                            'leilao': 'Grave o caminho até o correio e clique em Começar na aba Leilão.'}.get(
                key, 'Comece pelo botão principal. Ele indica o próximo passo.'))
        if hasattr(self, 'home_note'):
            self.home_note.configure(text=(f'{self.farm.title} está rodando. Pare (F8) antes de trocar de farm.'
                                           if self.app.busy() and self.farm else ''))

    def show(self, name):
        if self.picker:
            self.cancel_picker()
        if name == 'Início':
            # No menu as abas do farm somem; durante uma sessão elas ficam para você voltar.
            if not self.app.busy():
                self.farm = None
            self.update_nav()
            self.refresh_addon()
        elif name == 'Addon':
            self.refresh_addon()
        elif self.farm is None or (name not in self.farm.tabs and name not in self.farm.pages):
            # O app pediu uma aba de outro farm (ex.: o ciclo automático abre "Farm").
            owner = farm_for_tab(name)
            if owner is not None:
                self.farm = owner
                self.update_nav()
        self.page = name
        self.page_hosts[name].tkraise()
        # Telas internas do farm (Preparar, Avançado) deixam a aba do farm acesa.
        lit = self.farm.tabs[0] if self.farm is not None and name in self.farm.pages else name
        for title, label in self.nav_buttons.items():
            active = title == lit
            label.configure(fg=TEXT if active else MUTED)
            self.nav_bars[title].configure(bg=PURPLE if active else BG)
        self.refresh()

    def scroll_page(self, event, units=None):
        if self.picker:
            return
        # A roda sobre campos numéricos/combos não altera a página por acidente.
        if isinstance(event.widget, (tk.Entry,ttk.Combobox)):
            return
        if units is None:
            # Windows manda 120 por "dente" da roda; 3 linhas por dente.
            notches = max(1, abs(int(event.delta))//120)
            units = (-3 if event.delta > 0 else 3)*notches
        self.page_canvases[self.page].yview_scroll(units,'units')

    def settings_changed(self, *_):
        self.app.auto_checked = None
        self.app.checked_profile = None
        self.refresh()

    def window_changed(self, *_):
        self.app.stop()
        self.app.auto_checked = None
        self.last_packet = None
        self.refresh()

    def calibrated(self):
        app = self.app
        return bool(app.profile.get('geometry')) and all(name in app.profile.get('regions',{}) for name in app.regions)

    def starter_mode(self):
        return getattr(self.app,'profile',{}).get('operation')=='starter'

    def operation_changed(self, *_):
        self.app.profile['operation']='cycle' if self.operation.get().startswith('Combate') else 'farm'
        self.app.auto_checked = self.app.checked_profile = None
        from .vision import save_profile
        save_profile(self.app.profile_path,self.app.profile)
        self.refresh()

    def refresh_calibration_rows(self):
        for name,widgets in self.calibration_rows.items():
            for widget in widgets:
                if name in self.app.regions:
                    widget.grid()
                else:
                    widget.grid_remove()

    def combat_changed(self, *_):
        app=self.app
        if app.busy():
            return
        app.profile['keys']['attack']=app.keys['attack'].get().strip().upper()
        app.profile=druid_bear(app.profile) if self.combat_mode.get()=='Urso / macro' else druid_starter(app.profile)
        app.profile['combat_profile_version']=1
        app.regions=regions_for(app.profile)
        app.cast_interval.set(str(app.profile.get('automatic',{}).get('cast_interval',3)))
        app.auto_checked=app.checked_profile=None
        self.refresh_calibration_rows()
        save_profile(app.profile_path,app.profile)
        app.update_regions()
        app.reason.configure(text='Perfil Urso / macro: entre na forma no jogo e confira a tecla da macro. A calibração de mana não é usada.' if is_bear(app.profile) else 'Perfil iniciante: calibre a barra azul de mana antes de verificar.')
        self.refresh()

    def start_selected(self, live):
        if self.starter_mode():
            self.app.start(live)
        else:
            self.app.auto_panel.start(live)

    def is_verified(self):
        from .autoui import signature
        # A assinatura vem do perfil conferido pelo diagnóstico; qualquer edição invalida.
        if self.starter_mode():
            return self.app.checked_profile is not None and self.app.checked_profile==self.app.combat_signature(self.app.profile)
        return self.app.auto_checked is not None and self.app.auto_checked==signature(self.app,self.app.profile)

    def primary_action(self):
        app = self.app
        if app.busy():
            return
        if not app.window_list or not self.calibrated():
            self.show('Preparar')
            app.reason.configure(text='Selecione o jogo, capture uma imagem e ajuste as regiões exibidas. Se já configurou antes, importe o perfil em Avançado.')
        else:
            self.start_selected(self.is_verified())

    def refresh(self):
        app = self.app
        busy = bool(app.busy())
        calibrated = self.calibrated()
        verified = self.is_verified()
        starter=self.starter_mode()
        cycle=app.profile.get('operation')=='cycle'
        bear=is_bear(app.profile)
        if self.farm is None:
            self.profile_label.configure(text='Escolha um farm')
        elif self.farm.label:
            self.profile_label.configure(text=self.farm.label)
        else:
            self.profile_label.configure(text='Urso / macro  /  Skinning' if bear else 'Druida iniciante  /  Skinning')
        self.heading.configure(text='Teste sem rota: um alvo, com luta, saque e esfola.' if cycle else 'Teste sem rota: Druida iniciante.' if starter else 'Teste sem rota: farm parado num lugar.')
        count = sum(name in app.profile.get('regions',{}) for name in app.regions)
        states = {'game': (bool(app.window_list), None),
                  'regions': (count == len(app.regions), f'{count}/{len(app.regions)} regiões salvas'),
                  'verified': (verified, None)}
        for key, (done, text) in states.items():
            icon, label, default = self.step_chips[key]
            icon.configure(text='✓' if done else '○', fg=OK if done else MUTED)
            label.configure(text=text or default, fg=TEXT if done else MUTED)
        self.update_status_pill()
        if self.session['started'] is not None and self.session['live']:
            self.update_session_tile()
        if app.demo:
            title='Demonstração · teclas desativadas'
            hint='Explore Preparar e Avançado. Esta imagem é sintética; nenhum comando será enviado ao WoW.'
        elif busy:
            title='Aguarde · volte ao WoW'
            hint='A operação aparece no rodapé. Para interromper, use PARAR ou F8.'
        elif not app.window_list or not calibrated:
            title='Preparar o jogo'
            hint='A configuração está incompleta. O botão abre os ajustes nesta mesma janela.'
        elif verified:
            title='Iniciar ciclo em 5 s' if cycle else 'Iniciar treino em 5 s' if starter else 'Iniciar farm em 5 s'
            hint='Entre na Forma de Urso, selecione um inimigo próximo ou um cadáver e volte ao WoW na contagem.' if bear else 'Selecione um inimigo em alcance da magia, ou um cadáver para começar pelo saque. Volte ao WoW na contagem.' if cycle else 'Selecione um inimigo em alcance da magia e vire para ele. O treino termina após esse alvo.' if starter else 'Leitura verificada. Confira o alvo e os valores no rodapé; ao iniciar, volte ao WoW na contagem.'
        else:
            title='Verificar ciclo em 5 s' if cycle else 'Verificar ataque em 5 s' if starter else 'Verificar jogo em 5 s'
            hint='O treino verifica as barras sem enviar teclas. Não exige Forma Felina ou Skinning.' if starter else 'O teste lê o addon e as barras, sem atacar. Volte ao WoW durante a contagem e aguarde o resultado.'
        self.primary.configure(text=title, state='disabled' if busy or app.demo else 'normal')
        self.next_hint.configure(text=hint)
        self.verify.configure(state='normal' if calibrated and app.window_list and not busy and not app.demo else 'disabled')
        try:
            reserve=float(self.values['reserve'][0].get().replace(',','.'))
            cost=float(self.values['initial_cost'][0].get().replace(',','.'))
            margin=float(self.values['margin'][0].get().replace(',','.'))
            self.mana_hint.configure(text=f'Ciclo em um alvo: mana mínima {app.minimum_mana.get()}%. O saque é automático; a esfola depende de Skinning e da identificação do cadáver.' if cycle else f'Treino: uma magia, mana mínima {app.minimum_mana.get()}%, sessão de 0,5 a 5 min. Selecione e aproxime o alvo manualmente.' if starter else f'Antes da luta: pelo menos {reserve+cost+margin:g}% de mana e 85% de vida. O gasto aprendido pode elevar esse limite.')
        except ValueError:
            self.mana_hint.configure(text='Preencha percentuais válidos para conferir a mana exigida.')
        if bear:
            self.mana_hint.configure(text='Urso / macro: aproxima do alvo e repete a tecla configurada. Não espera mana nem fúria. Você entra na forma; a macro controla as habilidades. Saque e esfola seguem os eventos do jogo.')
        for widget in self.edit_widgets+[self.install_button,self.refresh_button,app.capture_button,*self.calibration_buttons,*[w for w in (getattr(self,'addon_button',None),getattr(self,'addon_other',None),getattr(self,'addon_test_button',None)) if w is not None]]:
            widget.configure(state='disabled' if busy else 'normal')
        app.window_choice.configure(state='disabled' if busy else 'readonly')
        self.operation_choice.configure(state='disabled' if busy else 'readonly')
        self.combat_choice.configure(state='disabled' if busy else 'readonly')
        if starter or cycle or bear:
            for widget in (self.reserve_entry,self.cost_entry,self.margin_entry): widget.configure(state='disabled')
        if bear:
            self.minimum_mana_entry.configure(state='disabled')

    def on_packet(self, packet):
        self.last_packet = packet
        self.refresh()

    def show_diagnostic(self,text):
        self.cancel_picker()
        app=self.app
        host=tk.Frame(self.content,bg=PANEL,padx=14,pady=12)
        host.grid(row=0,column=0,sticky='nsew')
        host.tkraise()
        self.picker=host
        self.picker_confirm=lambda:None
        app.label(host,'Diagnóstico da operação',17).pack(anchor='w')
        self.diagnostic_status=self.hint(host,'Selecione o texto e use Ctrl+C, ou salve um arquivo para enviar.')
        buttons=tk.Frame(host,bg=PANEL)
        buttons.pack(side='bottom',fill='x',pady=(8,0))
        body=tk.Frame(host,bg=PANEL)
        body.pack(fill='both',expand=True,pady=8)
        viewer=tk.Text(body,wrap='word',bg=BG,fg=TEXT,insertbackground=TEXT,
                       relief='flat',font=('Consolas',10),padx=10,pady=10)
        scroll=ttk.Scrollbar(body,orient='vertical',command=viewer.yview)
        scroll.pack(side='right',fill='y')
        viewer.pack(side='left',fill='both',expand=True)
        viewer.configure(yscrollcommand=scroll.set)
        viewer.insert('1.0',text)
        viewer.configure(state='disabled')
        self.diagnostic_text=viewer
        def select_all(event=None):
            viewer.tag_add('sel','1.0','end-1c')
            return 'break'
        def copy(event=None):
            from .diagnostic import copy_text
            copy_text(app,text)
            return 'break'
        def save():
            from tkinter import filedialog
            from pathlib import Path
            filename=filedialog.asksaveasfilename(parent=app.root,title='Salvar diagnóstico',
                initialfile='SanTTos-diagnostico.txt',defaultextension='.txt',filetypes=[('Texto','*.txt')])
            if not filename:return
            try:
                Path(filename).write_text(text,encoding='utf-8')
                self.diagnostic_status.configure(text='Diagnóstico salvo. Anexe esse arquivo na conversa.')
            except OSError as exc:
                self.diagnostic_status.configure(text='Não foi possível salvar: '+str(exc))
        viewer.bind('<Control-a>',select_all)
        viewer.bind('<Control-c>',copy)
        app.button(buttons,'Copiar texto',copy,True).pack(side='left')
        app.button(buttons,'Salvar texto…',save).pack(side='left',padx=10)
        app.button(buttons,'Voltar',self.cancel_picker).pack(side='left')
        viewer.focus_set()
        select_all()

    def show_strip_diagnostic(self):
        from PIL import Image
        path=self.app.data/'telemetry-strip.png'
        if not path.exists():
            self.app.notify('Ainda não há recorte. Execute a verificação do farm e, se falhar, veja a faixa aqui.')
            return
        with Image.open(path) as image:
            self.select_region(image.convert('RGB'),'Faixa capturada · não envia comandos ao jogo',None)

    def select_region(self, frame, title, callback):
        if self.picker:
            return
        self.cancel_picker()
        host = tk.Frame(self.content,bg=PANEL,padx=14,pady=12)
        host.grid(row=0,column=0,sticky='nsew')
        host.tkraise()
        self.picker=host
        self.app.root.update_idletasks()
        self.app.label(host,title,15).pack(anchor='w')
        instruction=self.hint(host,'Recorte salvo no PC. A faixa nova deve aparecer inteira, com três linhas. Esc ou Voltar fecha.' if callback is None else 'Arraste sobre a imagem. Enter salva; Esc cancela. A seleção acontece nesta mesma janela.')
        available_w=max(200,host.winfo_width()-32)
        available_h=max(100,host.winfo_height()-170)
        factor=min(1,available_w/frame.width,available_h/frame.height)
        from PIL import ImageTk
        self.preview=ImageTk.PhotoImage(frame.resize((max(1,round(frame.width*factor)),max(1,round(frame.height*factor)))))
        canvas=tk.Canvas(host,width=self.preview.width(),height=self.preview.height(),bg=BG,highlightthickness=0,cursor='crosshair')
        canvas.pack(expand=True)
        canvas.create_image(0,0,anchor='nw',image=self.preview)
        selection={'box':None,'rect':None,'origin':None}
        def begin(event):
            selection['origin']=(max(0,event.x),max(0,event.y))
            selection['box']=None
            if selection['rect'] is not None: canvas.delete(selection['rect'])
            selection['rect']=canvas.create_rectangle(*selection['origin'],*selection['origin'],outline='#c0a1ff',width=2)
        def drag(event):
            if selection['origin'] is None: return
            x=min(max(0,event.x),self.preview.width()); y=min(max(0,event.y),self.preview.height())
            ox,oy=selection['origin']
            selection['box']=[min(ox,x),min(oy,y),max(ox,x),max(oy,y)]
            canvas.coords(selection['rect'],ox,oy,x,y)
        def confirm():
            if callback is None:
                self.cancel_picker()
                return
            box=selection['box']
            if not box or box[0]==box[2] or box[1]==box[3]:
                instruction.configure(text='Arraste um retângulo sobre a região antes de salvar.')
                return
            try:
                callback([round(v/factor) for v in box])
            except Exception as exc:
                instruction.configure(text=str(exc),fg='#f1acb7')
                return
            self.cancel_picker()
            self.app.reason.configure(text=title+' salvo. Ajuste as outras regiões ou volte à aba Farm.')
            self.refresh()
        self.picker_confirm=confirm
        self.picker_canvas=canvas
        buttons=tk.Frame(host,bg=PANEL)
        buttons.pack(fill='x',pady=(8,0))
        if callback is not None:
            self.app.button(buttons,'Salvar seleção',confirm,True).pack(side='left')
            canvas.bind('<ButtonPress-1>',begin)
            canvas.bind('<B1-Motion>',drag)
        self.app.button(buttons,'Voltar' if callback is None else 'Cancelar',self.cancel_picker).pack(side='left',padx=10)
        canvas.focus_set()

    def confirm_picker(self, event=None):
        if self.picker:
            self.picker_confirm()
            return 'break'

    def cancel_picker(self):
        if self.picker:
            self.picker.destroy()
            self.picker=None
            self.preview=None
            self.diagnostic_status=None
            self.page_hosts[self.page].tkraise()
