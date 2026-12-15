"""Leilão automático: compra no leilão, vai ao correio, pega os itens e desencanta. Em loop até o F8.

O addon SanTTos Leilão desenha a linha 5 da faixa (logo abaixo da linha de navegação) com o
estado do leilão, do correio e do desencanto, e mantém três macros:
  STFLeilao     um passo por aperto: procurar, conferir, comprar, pegar do correio, desencantar
  STFLeilaoEss  escolhe o modo Magic Essence (armas) e seleciona o leiloeiro
  STFLeilaoPo   escolhe o modo Strange Dust (roupas) e seleciona o leiloeiro
O app só anda (caminho gravado do leiloeiro até a caixa de correio) e aperta esses atalhos.
"""
from dataclasses import dataclass, field, asdict
import json
import math
from pathlib import Path

from .core import Decision
from .strip import sample, crc24, StripError
from .navigation import Navigator, AxisCalibration, transform, distance, SPACING
from .nav_strip import angle_diff, POSITION

MAGIC = 0x534C4C
(AH, MAIL, PROCURANDO, CONFERINDO, ARMADO, RODADA_FIM, CORREIO_FIM, CHEIO, SEM_AUCTIONATOR, SEM_PRECO, LIMITE,
 CONJURANDO, MACROS, SEM_LEILOEIRO, COMBATE, SEM_OURO) = (1 << i for i in range(16))
MODES = {1: 'essencia', 2: 'po', 3: 'valor'}
MODE_LABEL = {'essencia': 'Magic Essence (armas)', 'po': 'Strange Dust (roupas)'}
NEAR = 6.0               # jardas: perto o bastante do leiloeiro para abrir
PRESS_GAP = 1.0          # entre dois passos no leilão
MAIL_GAP = 1.2           # entre dois itens tirados do correio
CAST_GAP = 3.8           # desencantar leva 3 s + saque
OPEN_GAP = 2.5           # entre tentativas de abrir leilão ou correio
OPEN_TRIES = 6
DE_TRIES = 3             # apertos sem o item sumir: segue em frente


# ------------------------------------------------------------------ linha 5
@dataclass(frozen=True)
class LeilaoPacket:
    heartbeat: int = 0
    state: int = 0
    passo_vk: int = 0
    ess_vk: int = 0
    po_vk: int = 0
    pendentes: int = 0       # itens comprados na bolsa esperando desencanto
    ofertas: int = 0
    comprados: int = 0       # contador da sessão do jogo
    seq: int = 0
    livres: int = 0          # espaços livres nas bolsas
    modo: int = 0
    gasto_prata: int = 0
    macro_de: int = 0        # 1 = o STFLeilao está desencantando (não é um passo)
    no_correio: int = 0      # comprados que ainda não chegaram na bolsa

    def has(self, bit):
        return bool(self.state & bit)

    @property
    def mode(self):
        return MODES.get(self.modo)


def from_values(values):
    if len(values) != 18 or values[0] != MAGIC or values[1] != 1:
        raise StripError('Linha do Leilão ausente ou de outra versão.')
    if crc24(values[:-1]) != values[-1]:
        raise StripError('Linha do Leilão não passou na conferência.')
    (_, _, beat, state, passo, ess, po, pend, offers, bought, seq, free, mode, spent, macro, mail, _, _) = values
    if state >= 1 << 16 or mode > 3 or macro > 1 or max(passo, ess, po) > 255:
        raise StripError('Linha do Leilão com valores fora do intervalo.')
    return LeilaoPacket(beat, state, passo, ess, po, pend, offers, bought, seq, free, mode, spent, macro, mail)


def to_values(p):
    values = [MAGIC, 1, p.heartbeat, p.state, p.passo_vk, p.ess_vk, p.po_vk, p.pendentes, p.ofertas, p.comprados,
              p.seq, p.livres, p.modo, p.gasto_prata, p.macro_de, p.no_correio, 0]
    return values+[crc24(values)]


def decode_leilao(image, main_box):
    """Lê a linha 5: a faixa principal tem 3 linhas, a de navegação é a 4ª."""
    left, top, right, bottom = main_box
    row = (bottom-top)/3
    if bottom+2*row > image.height:
        raise StripError('Sem espaço para a linha do Leilão abaixo da faixa.')
    tall = (left, top, right, bottom+2*row)
    palette = [sample(image, tall, i+4, 0, 5) for i in range(16)]

    def nibble(value, channel):
        levels = [pixel[channel] for pixel in palette]
        nearest = min(range(16), key=lambda i: abs(levels[i]-value))
        if abs(levels[nearest]-value) > 8:
            raise StripError('Cores da linha do Leilão fora da paleta.')
        return nearest
    halves = []
    for column in range(36):
        color = sample(image, tall, column, 4, 5)
        halves.append((nibble(color[0], 0) << 8) | (nibble(color[1], 1) << 4) | nibble(color[2], 2))
    return from_values([(halves[i] << 12) | halves[i+1] for i in range(0, 36, 2)])


def read_leilao(frame, main_box):
    try:
        return decode_leilao(frame.convert('RGB'), main_box)
    except (StripError, ValueError, IndexError, TypeError):
        return None


# ------------------------------------------------------------------ caminho leiloeiro -> correio
ROUTE_FILE = 'leilao-caminho.json'


@dataclass
class LeilaoRoute:
    map_id: int = 0
    leiloeiro: tuple = None
    correio: tuple = None
    correio_facing: float = None
    caminho: list = field(default_factory=list)   # pontos entre o leiloeiro e o correio
    axis: int = None

    def points(self):
        return [self.leiloeiro]+list(self.caminho)+[self.correio]

    def length(self):
        pts = self.points()
        return sum(distance(a, b) for a, b in zip(pts, pts[1:]))

    def validate(self):
        if self.leiloeiro is None or self.correio is None:
            raise ValueError('Grave o caminho do leiloeiro até a caixa de correio primeiro.')
        pts = self.points()
        for a, b in zip(pts, pts[1:]):
            if distance(a, b) > 80:
                raise ValueError('O caminho tem um salto de mais de 80 jardas; grave de novo andando.')

    def save(self, directory):
        path = Path(directory)/ROUTE_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(path)
        return path

    @classmethod
    def load(cls, directory):
        path = Path(directory)/ROUTE_FILE
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
        route = cls(map_id=int(data.get('map_id') or 0), axis=data.get('axis'),
                    correio_facing=data.get('correio_facing'))
        route.leiloeiro = tuple(map(float, data['leiloeiro'])) if data.get('leiloeiro') else None
        route.correio = tuple(map(float, data['correio'])) if data.get('correio') else None
        route.caminho = [tuple(map(float, p)) for p in data.get('caminho') or []]
        return route


class LeilaoRecorder:
    """Grava andando do leiloeiro até a caixa de correio (mesma leitura da gravação de rota)."""

    def __init__(self, spacing=SPACING/2):
        self.route = LeilaoRoute()
        self.spacing = spacing

    def add(self, position, map_id=0):
        point = (round(position[0], 1), round(position[1], 1))
        if self.route.leiloeiro is None:
            self.route.leiloeiro, self.route.map_id = point, map_id
            return True
        last = self.route.caminho[-1] if self.route.caminho else self.route.leiloeiro
        if distance(point, last) >= self.spacing:
            self.route.caminho.append(point)
            return True
        return False

    def finish(self, position, facing):
        if self.route.leiloeiro is None:
            raise ValueError('Nada gravado: comece no leiloeiro e ande até a caixa de correio.')
        point = (round(position[0], 1), round(position[1], 1))
        if self.route.caminho and distance(point, self.route.caminho[-1]) < 2:
            self.route.caminho.pop()
        self.route.correio, self.route.correio_facing = point, round(float(facing), 3)
        if distance(point, self.route.leiloeiro) < 2:
            raise ValueError('Você não saiu do lugar: ande do leiloeiro até a caixa de correio.')
        self.route.validate()
        return self.route


def known_axis(data_dir):
    """Os eixos são do cliente do jogo, iguais em todo mapa: aproveita os de uma rota já calibrada."""
    for path in sorted((Path(data_dir)/'rotas').glob('*.json')):
        try:
            axis = json.loads(path.read_text(encoding='utf-8')).get('axis')
        except (OSError, ValueError):
            continue
        if isinstance(axis, int) and 0 <= axis < 8:
            return axis
    return None


# ------------------------------------------------------------------ condução
@dataclass
class LeilaoSettings:
    mode: str = 'essencia'          # 'essencia' (armas) ou 'po' (roupas)
    wait_minutes: float = 5.0       # entre uma rodada e outra

    def validate(self):
        if self.mode not in MODE_LABEL:
            raise ValueError('Escolha Magic Essence ou Strange Dust.')
        if not 0.5 <= self.wait_minutes <= 120:
            raise ValueError('Espera entre rodadas: entre 0,5 e 120 minutos.')


class LeilaoPolicy:
    def __init__(self, route, settings=None):
        self.route = route
        self.s = settings or LeilaoSettings()
        self.s.validate()
        self.nav = Navigator()
        self.axis = route.axis
        self.phase, self.since = 'PREPARAR', 0.0
        self.started = None
        self.path = []
        self.after_path = None
        self.last_press = -99.0
        self.tries = 0
        self.interact_at = None
        self.turned = False
        self.wait_until = 0.0
        self.round_start = None
        self.full = False
        self.de_count = None
        self.de_presses = 0
        self.notice = ''
        self.stats = {'rodadas': 0, 'comprados': 0, 'desencantados': 0}

    # ---------------------------------------------------------- apoio
    def decision(self, reason, action=None, stop=False):
        return Decision(f'LEILÃO · {self.phase}', reason, action, stop)

    def go(self, phase, now, reason, action=None, stop=False):
        self.phase, self.since, self.tries, self.interact_at, self.turned = phase, now, 0, None, False
        return self.decision(reason, action, stop)

    def point(self, raw):
        return transform(raw, self.axis)

    def press(self, now, action, reason):
        self.last_press = now
        return self.decision(reason, action)

    def summary(self):
        return dict(self.stats)

    def halt_movement(self, reason):
        drive = self.nav.stop()
        return self.decision(reason, drive.action)

    def route_to(self, target, nav, now, phase, after, reason):
        """Caminho gravado até o correio (ida) ou até o leiloeiro (volta), a partir do ponto mais perto."""
        pts = self.route.points()
        here = (nav.x, nav.y)
        i = min(range(len(pts)), key=lambda k: distance(here, pts[k]))
        self.path = pts[i:] if target == 'correio' else list(reversed(pts[:i+1]))
        self.after_path = after
        self.nav.keep_moving = False
        return self.go(phase, now, reason)

    def follow(self, now, nav):
        position = self.point((nav.x, nav.y))
        while self.path:
            self.nav.set_goal(self.point(self.path[0]), now)
            drive = self.nav.step(now, position, nav.facing)
            if drive.status == 'arrived':
                self.path.pop(0)
                continue
            if drive.status == 'stuck':
                self.path.pop(0)
            return self.decision(drive.reason, drive.action)
        drive = self.nav.stop()
        if drive.action:
            return self.decision('Chegando.', drive.action)
        return None

    def wait_round(self, now, minutes, reason):
        self.wait_until = now+minutes*60
        return self.go('ESPERAR', now, reason)

    def mode_action(self):
        return 'ess' if self.s.mode == 'essencia' else 'po'

    # ---------------------------------------------------------- passo
    def step(self, now, packet, nav, lp):
        if self.started is None:
            self.started, self.since = now, now
        if nav is None or not nav.cap(POSITION):
            return self.halt_movement('Linha de navegação não lida; esperando.')
        if lp is None:
            if self.phase == 'PREPARAR' and now-self.since > 3:
                return self.decision('Linha do Leilão não encontrada. Atualize o addon na aba Addon, ligue o '
                                     '"SanTTos Leilão" na lista de addons e digite /reload no WoW.', stop=True)
            return self.halt_movement('Lendo o addon do Leilão.')
        if self.phase == 'PREPARAR':
            return self.prepare(now, packet, nav, lp)
        if self.phase == 'CALIBRAR EIXOS':
            return self.calibrate(now, nav)
        if lp.has(COMBATE):
            return self.halt_movement('Em combate; esperando acabar.')
        handler = {'IR AO LEILOEIRO': self.walk, 'IR AO CORREIO': self.walk, 'ABRIR LEILÃO': self.open_ah,
                   'COMPRAR': self.buy, 'ABRIR CORREIO': self.open_mail, 'PEGAR DO CORREIO': self.take,
                   'DESENCANTAR': self.disenchant, 'ESPERAR': self.wait}[self.phase]
        return handler(now, packet, nav, lp)

    def prepare(self, now, packet, nav, lp):
        problems = []
        if lp.has(SEM_LEILOEIRO) or not lp.has(MACROS):
            problems.append('No WoW, selecione o leiloeiro e digite /leilao leiloeiro.')
        elif not lp.passo_vk or not (lp.ess_vk if self.s.mode == 'essencia' else lp.po_vk):
            problems.append('Os macros STFLeilao ficaram sem atalho: libere F6, F7, F9–F12 ou o teclado numérico e '
                            'digite /leilao leiloeiro de novo.')
        if not getattr(packet, 'interact_vk', 0):
            problems.append('Associe uma tecla a "Interagir com alvo" no WoW.')
        if not (nav.forward_vk and nav.turn_left_vk and nav.turn_right_vk):
            problems.append('Associe teclas a Andar para frente, Virar à esquerda e Virar à direita no WoW.')
        if self.route.map_id and nav.map_id and nav.map_id != self.route.map_id:
            problems.append('Você está em outro mapa: vá para a cidade onde gravou o caminho do leilão.')
        if problems:
            return self.decision(' '.join(problems), stop=True)
        if self.axis is None:
            self.calibration, self.calib_step = AxisCalibration(), 0
            self.nav.forward = True
            return self.go('CALIBRAR EIXOS', now, 'Andando um pouco para conferir a direção do mapa (uns 4 s).', 'fwd_down')
        return self.begin(now, nav, lp)

    def begin(self, now, nav, lp, reason=''):
        if lp.pendentes > 0:
            return self.go('DESENCANTAR', now, (reason+' Há itens comprados na bolsa: desencantando primeiro.').strip())
        if distance((nav.x, nav.y), self.route.leiloeiro) <= NEAR:
            return self.go('ABRIR LEILÃO', now, (reason+' Abrindo o leilão.').strip())
        return self.route_to('leiloeiro', nav, now, 'IR AO LEILOEIRO', 'ABRIR LEILÃO',
                             (reason+' Indo ao leiloeiro.').strip())

    def calibrate(self, now, nav):
        elapsed = now-self.since
        self.calibration.add((nav.x, nav.y), nav.facing, self.nav.forward)
        if self.calib_step == 0 and elapsed >= 1.3:
            self.calib_step, self.nav.forward = 1, False
            return self.decision('Calibrando: virando.', 'fwd_up')
        if self.calib_step == 1:
            self.calib_step = 2
            return self.decision('Calibrando: virando.', 'turn_left:0.50')
        if self.calib_step == 2 and elapsed >= 2.0:
            self.calib_step, self.nav.forward, self.calib_resume = 3, True, now
            return self.decision('Calibrando: andando na nova direção.', 'fwd_down')
        if self.calib_step == 3 and now-self.calib_resume >= 1.3:
            mode, _ = self.calibration.result()
            self.nav.forward = False
            if mode is None:
                return self.decision('Não deu para conferir a direção do mapa. Comece num lugar mais aberto.',
                                     'fwd_up', stop=True)
            self.axis = self.route.axis = mode
            self.phase = 'PREPARAR'
            return self.decision(f'Direção do mapa conferida (modo {mode}).', 'fwd_up')
        return self.decision('Calibrando a direção do movimento.')

    # ---------------------------------------------------------- fases
    def walk(self, now, packet, nav, lp):
        moving = self.follow(now, nav)
        if moving is not None:
            return moving
        nxt = self.after_path
        if nxt == 'ESPERAR':
            return self.wait_round(now, self.s.wait_minutes, f'No leiloeiro. Próxima rodada em '
                                   f'{self.s.wait_minutes:g} min.')
        return self.go(nxt, now, 'Cheguei.')

    def open_ah(self, now, packet, nav, lp):
        if lp.has(AH):
            self.round_start = lp.comprados
            self.stats['rodadas'] += 1
            return self.go('COMPRAR', now, f'Leilão aberto. Procurando {MODE_LABEL[self.s.mode]}.')
        if self.interact_at is not None and now >= self.interact_at:
            self.interact_at = None
            return self.press(now, 'interact', 'Abrindo o leilão.')
        if now-self.last_press >= OPEN_GAP:
            if self.tries >= OPEN_TRIES:
                return self.wait_round(now, .5, 'Não consegui abrir o leilão. Tento de novo em 30 s '
                                       '(confira se o caminho começa perto do leiloeiro).')
            self.tries += 1
            self.interact_at = now+.4
            return self.press(now, self.mode_action(), f'Selecionando o leiloeiro ({self.tries}/{OPEN_TRIES}).')
        return self.decision('Esperando o leilão abrir.')

    def buy(self, now, packet, nav, lp):
        if lp.has(SEM_AUCTIONATOR):
            return self.wait_round(now, 2, 'Auctionator não encontrado. Ligue o Auctionator; tento de novo em 2 min.')
        if lp.has(SEM_PRECO):
            return self.wait_round(now, 2, 'O Auctionator não tem o preço do material. Faça um scan completo nele; '
                                   'tento de novo em 2 min.')
        done = lp.has(RODADA_FIM)
        if not lp.has(AH):
            if not done:
                return self.go('ABRIR LEILÃO', now, 'O leilão fechou no meio; abrindo de novo.')
            start = lp.comprados if self.round_start is None else self.round_start
            bought = (lp.comprados-start) % (1 << 24)
            self.round_start = None
            self.stats['comprados'] += bought
            limit = ' Limite de gasto atingido.' if lp.has(LIMITE) else ' Ouro acabou.' if lp.has(SEM_OURO) else ''
            if bought or lp.pendentes or lp.no_correio:
                return self.route_to('correio', nav, now, 'IR AO CORREIO', 'ABRIR CORREIO',
                                     f'Comprei {bought} item(ns).{limit} Indo ao correio.')
            return self.wait_round(now, self.s.wait_minutes, f'Nada barato agora.{limit} Próxima rodada em '
                                   f'{self.s.wait_minutes:g} min.')
        busy = lp.has(PROCURANDO) or lp.has(CONFERINDO)
        if busy and now-self.last_press < 8:
            return self.decision('Procurando no leilão.' if lp.has(PROCURANDO) else 'Conferindo o preço.')
        if now-self.last_press >= PRESS_GAP:
            what = ('Comprando.' if lp.has(ARMADO) else 'Fechando o leilão: rodada terminada.' if done
                    else f'Conferindo a próxima oferta ({lp.ofertas} na lista).' if lp.ofertas else 'Procurando.')
            return self.press(now, 'passo', what)
        return self.decision('Comprando no leilão.')

    def open_mail(self, now, packet, nav, lp):
        if lp.has(MAIL):
            return self.go('PEGAR DO CORREIO', now, 'Correio aberto; pegando os itens.')
        if lp.macro_de:
            # Item comprado na bolsa: o atalho está desencantando, não abre o correio. Desencanta antes.
            self.full = True
            return self.go('DESENCANTAR', now, 'Desencantando o que já está na bolsa antes de abrir o correio.')
        facing = self.route.correio_facing
        if facing is not None and not self.turned:
            self.turned = True
            delta = angle_diff(facing, nav.facing)
            if abs(delta) > .3:
                seconds = min(abs(delta)/self.nav.turn_rate, .6)
                self.last_press = now
                return self.decision('Virando para a caixa de correio.',
                                     f"{'turn_left' if delta > 0 else 'turn_right'}:{seconds:.2f}")
        if self.interact_at is not None and now >= self.interact_at:
            self.interact_at = None
            return self.press(now, 'interact', 'Abrindo a caixa de correio.')
        if now-self.last_press >= OPEN_GAP:
            if self.tries >= OPEN_TRIES:
                if lp.pendentes:
                    return self.go('DESENCANTAR', now, 'Não consegui abrir a caixa de correio; desencantando o que tenho.')
                return self.route_to('leiloeiro', nav, now, 'IR AO LEILOEIRO', 'ESPERAR',
                                     'Não consegui abrir a caixa de correio (grave o caminho de novo terminando '
                                     'de frente para ela). Voltando ao leiloeiro.')
            self.tries += 1
            sweep = {4: 'turn_left:0.15', 5: 'turn_right:0.30', 6: 'turn_left:0.15'}.get(self.tries)
            if sweep:
                self.interact_at = now+.9
                self.last_press = now
                return self.decision(f'Procurando a caixa de correio ({self.tries}/{OPEN_TRIES}).', sweep)
            self.interact_at = now+.4
            return self.press(now, 'passo', f'Preparando para abrir a caixa de correio ({self.tries}/{OPEN_TRIES}).')
        return self.decision('Esperando a caixa de correio abrir.')

    def take(self, now, packet, nav, lp):
        if not lp.has(MAIL):
            if lp.has(CORREIO_FIM) or lp.has(CHEIO):
                self.full = lp.has(CHEIO)
                return self.go('DESENCANTAR', now, 'Bolsa cheia; desencantando e volto ao correio.' if self.full
                               else 'Peguei tudo do correio. Desencantando.')
            return self.go('ABRIR CORREIO', now, 'O correio fechou no meio; abrindo de novo.')
        if now-self.last_press >= MAIL_GAP:
            return self.press(now, 'passo', 'Pegando um item do correio.')
        return self.decision('Pegando os itens do correio.')

    def disenchant(self, now, packet, nav, lp):
        if lp.pendentes == 0:
            if self.de_count:
                self.stats['desencantados'] += self.de_count
            self.de_count, self.de_presses = None, 0
            if self.full:
                self.full = False
                return self.go('ABRIR CORREIO', now, 'Bolsa com espaço; pegando o resto do correio.')
            after = 'ESPERAR' if self.stats['rodadas'] else 'ABRIR LEILÃO'
            return self.route_to('leiloeiro', nav, now, 'IR AO LEILOEIRO', after, 'Tudo desencantado. Voltando ao leiloeiro.')
        if lp.has(CONJURANDO):
            return self.decision(f'Desencantando ({lp.pendentes} na bolsa).')
        if self.de_count is not None and lp.pendentes < self.de_count:
            self.stats['desencantados'] += self.de_count-lp.pendentes
            self.de_presses = 0
        self.de_count = lp.pendentes
        if not lp.macro_de:
            if (lp.has(MAIL) or lp.has(AH)) and now-self.last_press >= MAIL_GAP:
                return self.press(now, 'passo', 'Fechando a janela aberta antes de desencantar.')
            return self.decision('Esperando o atalho ficar pronto para desencantar.')
        if self.de_presses >= DE_TRIES:
            self.de_presses = 0
            self.full = False
            return self.route_to('leiloeiro', nav, now, 'IR AO LEILOEIRO', 'ESPERAR',
                                 'Não consegui desencantar (perícia baixa?). Sigo e tento na próxima rodada.')
        if now-self.last_press >= CAST_GAP:
            self.de_presses += 1
            return self.press(now, 'passo', f'Desencantando ({lp.pendentes} na bolsa).')
        return self.decision(f'Desencantando ({lp.pendentes} na bolsa).')

    def wait(self, now, packet, nav, lp):
        if lp.pendentes and not lp.has(MAIL) and not lp.has(AH):
            return self.go('DESENCANTAR', now, 'Há itens comprados na bolsa: desencantando.')
        if now < self.wait_until:
            left = math.ceil((self.wait_until-now)/60)
            return self.decision(f'Próxima rodada em {left} min. (F8 para parar.)')
        return self.begin(now, nav, lp, 'Nova rodada.')
