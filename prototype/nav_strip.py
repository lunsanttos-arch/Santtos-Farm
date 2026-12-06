"""Linha 4 da faixa (addon 0.7.0): posição, direção, atalhos de movimento e rendimento.

Fica logo abaixo das três linhas originais, usa a mesma paleta da linha 1 e
tem assinatura e CRC24 próprios. Sem ela (addon antigo), NavPacket é None e
só a navegação fica indisponível.
"""
from dataclasses import dataclass
import math

from .strip import sample, crc24, StripError

NAV_MAGIC = 0x534E56
OFFSET = 8388608

# caps
POSITION, FACING, MAP_POSITION, DEATH, DISTANCE, EATING, CLASSIFICATION, VENDOR, BANK, CRAFT, MAIL = (
    1, 2, 4, 8, 16, 32, 64, 128, 256, 512, 1024)
# flags
DEAD, GHOST, NEAR_28, NEAR_10, IS_EATING, MOUNTED, RESTING, SWIMMING = 1, 2, 4, 8, 16, 32, 64, 128
# Addon 0.7.16: o bit 16 de caps e os bits 4/8 de flags (antes distância, removida do addon) dizem o que
# está debaixo do mouse: boia de pesca (nome no tooltip) ou um jogador/NPC.
MOUSEOVER = DISTANCE
MOUSE_BOBBER, MOUSE_UNIT = NEAR_28, NEAR_10
# estado do vendedor (addon 0.7.8, campo 17: bits 0-7 estado, 8-15 tecla do macro, 16-23 vendas)
MERCHANT_OPEN, SELLING, SOLD, SELL_BLOCKED, AUTO_SELL = 1, 2, 4, 8, 16   # bits 5-7: itens vendidos (até 7)
# banco (addon 0.7.9, campo 13 no lugar dos passos laterais: 8-15 tecla do macro, 16-20 estado, 21-23 contador)
BANK_OPEN, DEPOSITING, DEPOSITED, BANK_FULL, BANK_BLOCKED = 1, 2, 4, 8, 16
# couro leve (addon 0.7.12, campo 16 junto com o tipo de criatura: bits 4-7 estado, 8-15 tecla, 16-23 contador)
CRAFT_OPEN, CRAFTING, CRAFTED, NOTHING_TO_CRAFT = 1, 2, 4, 8
# correio (addon 0.7.13, campo 15 junto com a classificação: bits 4-7 estado, 8-15 tecla, 16-23 contador)
MAIL_OPEN, MAIL_SENDING, MAIL_DONE, MAIL_ERROR = 1, 2, 4, 8


@dataclass(frozen=True)
class NavPacket:
    heartbeat: int = 0
    caps: int = 0
    flags: int = 0
    x: float = 0.0          # jardas, eixo norte
    y: float = 0.0          # jardas, eixo oeste
    facing: float = 0.0     # radianos, 0 = norte, anti-horário
    map_id: int = 0
    map_x: float = 0.0
    map_y: float = 0.0
    forward_vk: int = 0
    turn_left_vk: int = 0
    turn_right_vk: int = 0
    jump_vk: int = 0
    strafe_left_vk: int = 0
    strafe_right_vk: int = 0
    yield_seq: int = 0
    classification: int = 0  # 0 normal, 1 elite, 2 raro, 3 raro elite, 4 chefe, 5 trivial
    creature: int = 0        # 1 fera, 2 humanoide, 3 outro, 0 sem alvo/desconhecido
    vendor_state: int = 0    # MERCHANT_OPEN | SELLING | SOLD | SELL_BLOCKED | AUTO_SELL
    vendor_vk: int = 0       # tecla do macro /targetexact do vendedor (criado por /stf vendedor)
    vendor_seq: int = 0      # conta vendas concluídas (0-255)
    bank_vk: int = 0         # tecla do macro do banqueiro (/stf banco)
    bank_state: int = 0      # BANK_OPEN | DEPOSITING | DEPOSITED | BANK_FULL | BANK_BLOCKED
    bank_seq: int = 0        # conta idas ao banco concluídas (0-7)
    craft_state: int = 0     # CRAFT_OPEN | CRAFTING | CRAFTED | NOTHING_TO_CRAFT
    craft_vk: int = 0        # tecla do macro da Couraria (/stf couro)
    craft_seq: int = 0
    mail_state: int = 0      # MAIL_OPEN | MAIL_SENDING | MAIL_DONE | MAIL_ERROR
    mail_vk: int = 0         # tecla do macro do correio (/stf correio Nome)
    mail_seq: int = 0

    def cap(self, bits):
        return self.caps & bits == bits

    def flag(self, bit):
        return bool(self.flags & bit)

    def vendor(self, bit):
        return self.cap(VENDOR) and bool(self.vendor_state & bit)

    @property
    def sold_count(self):
        return (self.vendor_state >> 5) & 7 if self.cap(VENDOR) else 0

    def mail(self, bit):
        return self.cap(MAIL) and bool(self.mail_state & bit)

    def craft(self, bit):
        return self.cap(CRAFT) and bool(self.craft_state & bit)

    def bank(self, bit):
        return self.cap(BANK) and bool(self.bank_state & bit)

    @property
    def position(self):
        return (self.x, self.y) if self.cap(POSITION) else None


def from_values(values):
    if len(values) != 18 or values[0] != NAV_MAGIC or values[1] != 1:
        raise StripError('Linha de navegação ausente ou de outra versão.')
    if crc24(values[:-1]) != values[-1]:
        raise StripError('Linha de navegação não passou na conferência.')
    (_, _, heartbeat, caps, flags, wx, wy, face, map_id, mx, my, move, extra, yseq, klass, creature, shop, _) = values
    if (caps > 2047 or flags > 255 or face > 7_000_000 or mx > 1_000_000 or my > 1_000_000 or (klass & 15) > 5
            or (creature & 15) > 3):
        raise StripError('Valores de navegação fora do intervalo.')
    return NavPacket(heartbeat=heartbeat, caps=caps, flags=flags,
                     x=(wx-OFFSET)/10 if caps & POSITION else 0.0,
                     y=(wy-OFFSET)/10 if caps & POSITION else 0.0,
                     facing=face/1e6, map_id=map_id, map_x=mx/1e6, map_y=my/1e6,
                     forward_vk=move & 255, turn_left_vk=(move >> 8) & 255, turn_right_vk=move >> 16,
                     jump_vk=extra & 255,
                     strafe_left_vk=0 if caps & BANK else (extra >> 8) & 255,
                     strafe_right_vk=0 if caps & BANK else extra >> 16,
                     bank_vk=(extra >> 8) & 255 if caps & BANK else 0,
                     bank_state=(extra >> 16) & 31 if caps & BANK else 0,
                     bank_seq=extra >> 21 if caps & BANK else 0,
                     yield_seq=yseq, classification=klass & 15, creature=creature & 15,
                     mail_state=(klass >> 4) & 15 if caps & MAIL else 0,
                     mail_vk=(klass >> 8) & 255 if caps & MAIL else 0,
                     mail_seq=klass >> 16 if caps & MAIL else 0,
                     craft_state=(creature >> 4) & 15 if caps & CRAFT else 0,
                     craft_vk=(creature >> 8) & 255 if caps & CRAFT else 0,
                     craft_seq=creature >> 16 if caps & CRAFT else 0,
                     vendor_state=shop & 255, vendor_vk=(shop >> 8) & 255, vendor_seq=shop >> 16)


def to_values(nav):
    """Inverso de from_values, usado pelo simulador e pelos testes."""
    values = [NAV_MAGIC, 1, nav.heartbeat, nav.caps, nav.flags,
              round(nav.x*10)+OFFSET, round(nav.y*10)+OFFSET, int(nav.facing*1e6) % 6_283_186,
              nav.map_id, int(nav.map_x*1e6), int(nav.map_y*1e6),
              nav.forward_vk+256*nav.turn_left_vk+65536*nav.turn_right_vk,
              (nav.jump_vk+256*nav.bank_vk+65536*(nav.bank_state+32*nav.bank_seq)) if nav.caps & BANK
              else nav.jump_vk+256*nav.strafe_left_vk+65536*nav.strafe_right_vk,
              nav.yield_seq, nav.classification+16*nav.mail_state+256*nav.mail_vk+65536*nav.mail_seq,
              nav.creature+16*nav.craft_state+256*nav.craft_vk+65536*nav.craft_seq,
              nav.vendor_state+256*nav.vendor_vk+65536*nav.vendor_seq]
    values.append(crc24(values))
    return values


def decode_nav(image, main_box):
    """Lê a linha logo abaixo da faixa principal (box de 3 linhas)."""
    left, top, right, bottom = main_box
    row = (bottom-top)/3
    if bottom+row > image.height:
        raise StripError('Sem espaço para a linha de navegação abaixo da faixa.')
    tall = (left, top, right, bottom+row)       # 4 linhas com a mesma altura
    palette = [sample(image, tall, i+4, 0, 4) for i in range(16)]

    def nibble(value, channel):
        levels = [pixel[channel] for pixel in palette]
        nearest = min(range(16), key=lambda i: abs(levels[i]-value))
        if abs(levels[nearest]-value) > 8:
            raise StripError('Cores da linha de navegação fora da paleta.')
        return nearest
    halves = []
    for column in range(36):
        color = sample(image, tall, column, 3, 4)
        halves.append((nibble(color[0], 0) << 8) | (nibble(color[1], 1) << 4) | nibble(color[2], 2))
    values = [(halves[i] << 12) | halves[i+1] for i in range(0, 36, 2)]
    return from_values(values)


def read_nav(frame, main_box):
    try:
        return decode_nav(frame.convert('RGB'), main_box)
    except (StripError, ValueError, IndexError):
        return None


def angle_diff(a, b):
    """Menor diferença a-b em (-pi, pi]."""
    d = (a-b) % (2*math.pi)
    return d-2*math.pi if d > math.pi else d
