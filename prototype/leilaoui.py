"""Aba Leilão: o addon SanTTos Leilão roda dentro do jogo; aqui ficam só os passos."""
import tkinter as tk

from .theme import PANEL, BORDER, TEXT, MUTED, TEAL

STEPS = (
    ('Prepare', 'Instale o Auctionator (versão Forever) e o nosso addon pela aba Addon. '
                'No jogo, faça um scan completo no Auctionator: é dele que saem os preços.'),
    ('Procure', 'Abra o leilão. Ao lado aparece a janela SanTTos Leilão. Clique em Procurar: ele lista as armas '
                'e armaduras verdes mais baratas que a essência que dão (Lesser ou Greater Magic Essence).'),
    ('Compre', 'Clique em Comprar: o 1º clique confere o preço e se o item desencanta, o 2º compra. '
               'Visto verde: o jogo confirma que desencanta. Relógio amarelo: o jogo não disse, confira. '
               'O que o jogo diz que não desencanta nem aparece. O item chega pelo correio.'),
    ('Desencante', 'Pegue os itens no correio. Aparece o botão Desencantar: um clique por item. '
                   'Ele só desencanta o que o addon comprou.'),
    ('Venda', 'Poste o pó e as essências na aba Vender do Auctionator.'),
)
COMMANDS = (
    ('/leilao modo valor', 'compra pelo valor de tudo que sai no desencanto (volta: /leilao modo essencia)'),
    ('/leilao margem 25', 'no modo valor: quanto abaixo do valor o item tem que estar (%)'),
    ('/leilao lucro 20', 'no modo valor: lucro mínimo por item, em prata'),
    ('/leilao gasto 100', 'gasto máximo por sessão, em ouro (0 = sem limite)'),
)


class AuctionPanel:
    def __init__(self, app, ui, page):
        self.app, self.ui = app, ui
        app.label(page, 'Leilão', 21, bold=True).pack(anchor='w')
        ui.hint(page, 'Compra no leilão o que vale mais desencantado do que custa. Tudo acontece dentro do jogo, '
                      'com um clique seu em cada compra.')
        steps = ui.card(page, 'Como usar')
        steps.pack(fill='x', pady=(12, 12))
        for number, (title, text) in enumerate(STEPS, 1):
            row = tk.Frame(steps, bg=PANEL)
            row.pack(fill='x', pady=4)
            app.label(row, str(number), 14, TEAL, bold=True, width=2).pack(side='left', anchor='n')
            body = tk.Frame(row, bg=PANEL)
            body.pack(side='left', fill='x', expand=True)
            app.label(body, title, 11, TEXT, bold=True).pack(anchor='w')
            app.label(body, text, 10, MUTED, wraplength=720, justify='left').pack(anchor='w')
        app.button(steps, 'Abrir aba Addon', lambda: ui.show('Addon')).pack(anchor='w', pady=(10, 0))
        tune = ui.card(page, 'Ajustes (no chat do jogo)')
        tune.pack(fill='x')
        for command, text in COMMANDS:
            row = tk.Frame(tune, bg=PANEL)
            row.pack(fill='x', pady=2)
            app.label(row, command, 10, TEXT, bold=True, width=18, anchor='w').pack(side='left')
            app.label(row, text, 10, MUTED).pack(side='left')
