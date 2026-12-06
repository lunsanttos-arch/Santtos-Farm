"""Paleta e tipografia da janela principal (0.6.11)."""
BG = '#0d0f17'          # fundo da janela
SURFACE = '#161a27'     # cartões
SURFACE_2 = '#1f2436'   # campos, chips, botões neutros
HOVER = '#2a3048'
BORDER = '#2b3147'
TEXT = '#eef1fa'
MUTED = '#98a1bb'
ACCENT = '#8b5cf6'      # roxo principal
ACCENT_HOVER = '#a27dff'
TEAL = '#2dd4bf'        # destaque "druida"
OK = '#34d399'
WARN = '#fbbf24'
DANGER = '#f87171'
DANGER_BG = '#6b2236'
DANGER_HOVER = '#8a2c45'

# Nomes antigos, usados por outros módulos.
PANEL = SURFACE
PURPLE = ACCENT

FONT = 'Segoe UI'
FONT_BOLD = 'Segoe UI Semibold'


def state_color(state):
    """Cor do indicador de status conforme o estado exibido."""
    text = str(state or '').upper()
    if any(k in text for k in ('ATENÇÃO', 'BLOQUEAD', 'ERRO', 'FALHA')):
        return WARN
    if 'CONCLUÍD' in text:
        return OK
    if any(k in text for k in ('COMBATE', 'AGRESSOR', 'FREAR', 'MORTE')):
        return DANGER
    if any(k in text for k in ('SAQUE', 'ESFOLA', 'COURO', 'COLET', 'CADÁVER', 'CORPO')):
        return TEAL
    if any(k in text for k in ('PARADO', 'ENCERRADA')):
        return MUTED
    return ACCENT
