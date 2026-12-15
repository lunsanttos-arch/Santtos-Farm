"""Menu de entrada: a lista de farms do SanTTos Farm.

Para ganhar um farm novo no menu, acrescente um Farm em FARMS com as abas dele
(cada aba é uma página do dashboard). Enquanto não existir, deixe-o em COMING.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Farm:
    key: str                 # nome curto, salvo no perfil como último farm usado
    title: str
    icon: str
    summary: str             # uma frase
    points: tuple            # o que ele faz (3 linhas no cartão)
    tabs: tuple              # abas que aparecem quando este farm está aberto
    start: str               # aba que abre primeiro
    label: str = ''          # texto embaixo do nome do app
    pages: tuple = ()        # telas abertas por botões dentro do farm (não viram aba)


FARMS = (
    Farm('couro', 'Farm de couro', '⚔',
         'Druida urso que mata, esfola e junta couro andando numa rota.',
         ('Rota com ponto seguro, fuga e comida', 'Esfola automática e venda no vendedor',
          'Manda o couro pelo correio para o seu outro personagem'),
         ('Farm',), 'Farm', pages=('Preparar', 'Avançado')),
    Farm('pesca', 'Pesca', '🎣',
         'Lança a linha, acha a SUA boia e puxa na hora da fisgada.',
         ('Funciona com boias de outros jogadores na água',
          'Confirma a sua boia pelo cursor do mouse', 'Para com bolsa cheia, combate ou F8'),
         ('Pesca',), 'Pesca', 'Pesca'),
    Farm('leilao', 'Leilão', '💰',
         'Compra no leilão, pega no correio e desencanta. Em loop até o F8.',
         ('Magic Essence (armas) ou Strange Dust (roupas)', 'Preços do Auctionator decidem o que compensa',
          'Só desencanta o que ele mesmo comprou'),
         ('Leilão',), 'Leilão', 'Leilão'),
)

# Aparecem no menu como "em breve" (sem botão).
COMING = (
    ('⛏', 'Mineração', 'Achar veios e minerar numa rota.'),
    ('✿', 'Herbalismo', 'Colher ervas numa rota.'),
)


def by_key(key):
    return next((farm for farm in FARMS if farm.key == key), None)


def farm_for_tab(tab):
    """Farm dono de uma aba (para quando o app pede uma aba de outro farm)."""
    return next((farm for farm in FARMS if tab in farm.tabs or tab in farm.pages), None)
