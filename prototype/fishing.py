"""Pesca automática: lança, acha a boia, espera a fisgada, clica e repete.

Política determinística (sem tela nem teclado), no mesmo estilo do farm de couro:
recebe uma observação por quadro e devolve uma Decision. Quem tira foto, aperta
tecla e clica é o executor em fishui.py.

Leituras usadas do addon (a mesma faixa colorida do farm, sem mudar o addon):
  conjurando (canal da Pesca), janela de saque aberta, contador de saques,
  combate, espaços livres nas bolsas e erros do jogo.
A boia vem da imagem (fish_vision.py).
"""
from dataclasses import dataclass, field
import math
import random
import time
from typing import Optional

from .core import Decision

# Bits da faixa principal (Telemetry.lua).
FLAG_COMBAT, FLAG_CASTING, FLAG_LOOT_OPEN = 32, 128, 256
CAP_BAGS, CAP_COMBAT = 32, 128
ERROR_INVENTORY_FULL = 3


@dataclass
class FishSettings:
    max_hours: float = 0.0            # 0 = sem limite: pesca até você parar (F8 ou Parar)
    sensitivity: float = 1.0
    stop_free_slots: int = 1          # para quando sobrarem estes espaços (ou menos)
    stop_on_combat: bool = True       # em combate: para de lançar e espera a luta acabar
    bobber_timeout: float = 5.0       # tempo para achar a boia depois que a pesca começa
    channel_max: float = 32.0         # a pesca dura ~20-30 s; passou disso, relança
    cast_timeout: float = 2.5         # tempo para a pesca começar depois da tecla
    loot_wait: float = 3.0            # depois do clique, tempo para o saque abrir
    react_min: float = 0.0            # espera entre ver a fisgada e clicar (puxar na hora)
    react_max: float = 0.0
    rest_min: float = 0.6             # pausa entre um lançamento e outro
    rest_max: float = 1.6
    max_misses_in_row: int = 6        # só sem ajuste automático: pescas seguidas sem perceber fisgada
    max_false_in_row: int = 5         # só sem ajuste automático: cliques seguidos sem peixe
    auto_tune: bool = True            # em vez de parar, ajusta a sensibilidade sozinho
    sens_min: float = 0.4
    sens_max: float = 2.0
    step_down: float = 0.88           # clicou e não veio peixe: menos sensível
    step_up: float = 1.12             # a pesca acabou sem perceber a fisgada: mais sensível
    confirm_after: int = 3            # erros seguidos para passar a exigir 2 quadros de fisgada
    max_cast_fails: int = 3           # recusas seguidas antes de dar um tempo maior (não para mais)
    long_rest: float = 20.0           # s: tempo maior quando algo dá errado várias vezes seguidas
    stale_grace: float = 15.0         # s tolerados sem leitura nova do jogo
    dry_run: bool = False             # ensaio: não clica; para na primeira fisgada

    def validate(self):
        if not math.isfinite(self.max_hours) or not 0 <= self.max_hours <= 48:
            raise ValueError('Sessão de pesca: use 0 (sem limite) ou até 48 horas.')
        if not math.isfinite(self.sensitivity) or not 0.3 <= self.sensitivity <= 3:
            raise ValueError('A sensibilidade precisa ficar entre 0,3 e 3 (padrão 1).')
        if not 0 <= int(self.stop_free_slots) <= 20:
            raise ValueError('Espaços livres para parar: use de 0 a 20.')
        if self.react_min > self.react_max or self.rest_min > self.rest_max:
            raise ValueError('Confira os tempos de espera.')


@dataclass(frozen=True)
class FishObservation:
    timestamp: float
    casting: bool
    loot_open: bool
    loot_open_seq: int
    combat: Optional[bool] = None
    free_bags: Optional[int] = None
    error_seq: int = 0
    error_kind: int = 0
    dead: bool = False
    bobber: bool = False              # boia localizada na tela
    bite: bool = False                # fisgada percebida neste quadro
    valid: bool = True
    focused: bool = True


def observation_from(packet, now, *, bobber=False, bite=False, dead=False, focused=True):
    """Converte o pacote do addon (telemetry.Packet) numa observação da pesca."""
    return FishObservation(
        timestamp=now, casting=packet.flag(FLAG_CASTING), loot_open=packet.flag(FLAG_LOOT_OPEN),
        loot_open_seq=packet.loot_open_seq,
        combat=packet.flag(FLAG_COMBAT) if packet.cap(CAP_COMBAT) else None,
        free_bags=packet.free_bags if packet.cap(CAP_BAGS) else None,
        error_seq=packet.error_seq, error_kind=packet.error_kind, dead=dead,
        bobber=bobber, bite=bite, focused=focused)


def setup_errors(packet, fish_key):
    """O que falta configurar antes de pescar (lista vazia = tudo certo)."""
    from .windows import parse_key
    errors = []
    try:
        parse_key(fish_key or '')
    except ValueError as exc:
        errors.append('Tecla da Pesca: ' + str(exc))
    if not packet.auto_loot:
        errors.append('Ative Saque automático no WoW (Interface > Controles > Saque automático).')
    if packet.cap(CAP_COMBAT) and packet.flag(FLAG_COMBAT):
        errors.append('Saia do combate antes de pescar.')
    if packet.flag(FLAG_CASTING):
        errors.append('Espere terminar a conjuração atual.')
    return errors


@dataclass
class FishStats:
    casts: int = 0
    catches: int = 0
    misses: int = 0          # pesca acabou sem fisgada percebida
    false_bites: int = 0     # clicou e não veio peixe
    not_found: int = 0       # não achou a boia
    started: float = 0.0
    reaction: list = field(default_factory=list)

    def summary(self, now):
        hours = max(1e-6, (now-self.started)/3600)
        return {'lancamentos': self.casts, 'peixes': self.catches, 'sem_fisgada': self.misses,
                'cliques_sem_peixe': self.false_bites, 'boia_nao_achada': self.not_found,
                'minutos': round((now-self.started)/60, 1),
                'peixes_por_hora': round(self.catches/hours) if now-self.started > 60 else None}


class FishingPolicy:
    def __init__(self, settings=None, rng=None):
        self.settings = settings or FishSettings()
        self.settings.validate()
        self.rng = rng or random.Random()
        self.reset()

    def reset(self, now=None):
        now = time.monotonic() if now is None else now
        self.started = now
        self.stats = FishStats(started=now)
        self.stopped = False
        self.phase = 'pronto'
        self.since = now
        self.until = now
        self.loot_mark = None
        self.error_mark = None
        self.last_error = None
        self.cast_fails = self.locate_fails = self.misses_row = self.false_row = 0
        self.search_level = 0          # 08/12: nível de busca da boia (sobe quando não acha)
        self.clear_avoid = False       # pede ao executor para esquecer os lugares evitados
        self.skipped = 0               # fisgadas sem clique (o jogo não confirmou a boia embaixo do mouse)
        self.stale_since = None
        self.combat_since = None
        self.sensitivity = self.settings.sensitivity   # ajustada durante a sessão (auto_tune)
        self.confirm_frames = 1                        # quadros seguidos de fisgada para puxar
        self.adjustments = 0
        self.loot_open_since = None

    # ------------------------------------------------------------ ajudantes
    def go(self, phase, now):
        self.phase, self.since = phase, now

    def halt(self, reason, state='PESCA · PARADA'):
        self.stopped = True
        return Decision(state, reason, stop=True, log=True)

    def rest(self, now, state, reason):
        s = self.settings
        self.go('pausa', now)
        self.until = now + self.rng.uniform(s.rest_min, s.rest_max)
        return Decision(state, reason, log=True)

    def recast(self, now, state, reason):
        """Relança direto (lançar de novo interrompe a pesca atual)."""
        self.go('foto', now)
        return Decision(state, reason, 'photo', log=True)

    def summary(self, now=None):
        data = self.stats.summary(time.monotonic() if now is None else now)
        data.update(sensibilidade=round(self.sensitivity, 2), quadros_para_puxar=self.confirm_frames,
                    ajustes=self.adjustments, cliques_evitados=self.skipped, nivel_busca=self.search_level)
        return data

    def tune(self, factor, why):
        """Ajuste automático: muda a sensibilidade dentro dos limites e devolve o texto para o status."""
        s = self.settings
        old = self.sensitivity
        self.sensitivity = min(s.sens_max, max(s.sens_min, self.sensitivity*factor))
        if self.false_row + self.misses_row >= s.confirm_after and factor < 1:
            self.confirm_frames = 2
        if abs(self.sensitivity-old) > 1e-9:
            self.adjustments += 1
        extra = ' Passou a exigir 2 quadros seguidos de fisgada.' if self.confirm_frames == 2 and factor < 1 else ''
        return f'{why} Ajustando a sensibilidade: {old:.2f} → {self.sensitivity:.2f}.{extra}'

    # ------------------------------------------------------------ passo
    def step(self, o: FishObservation, now=None):
        now = time.monotonic() if now is None else now
        s = self.settings
        if self.stopped:
            return Decision('PESCA · PARADA', 'Sessão encerrada; inicie de novo.', stop=True)
        age = now - o.timestamp
        if not o.focused or not o.valid or not math.isfinite(age) or age < -0.1 or age > 1.5:
            # 08/12: como o farm de couro, espera a leitura voltar em vez de parar na hora.
            if self.stale_since is None:
                self.stale_since = now
            if now - self.stale_since > s.stale_grace:
                return self.halt(f'Sem leitura do jogo há mais de {s.stale_grace:.0f} s. Confira o addon.')
            return Decision('PESCA · AGUARDANDO', 'Leitura do jogo falhou por um instante; aguardando.')
        self.stale_since = None
        if o.dead:
            return self.halt('O personagem morreu.')
        if o.combat and s.stop_on_combat:
            if self.combat_since is None:
                self.combat_since = now
                self.go('pronto', now)
                return Decision('PESCA · COMBATE', 'Em combate: parou de lançar e espera a luta acabar.', log=True)
            return Decision('PESCA · COMBATE', f'Em combate há {now-self.combat_since:.0f} s; '
                            'volta a pescar quando acabar.')
        if self.combat_since is not None:
            self.combat_since = None
            self.go('pausa', now)
            self.until = now + 2.0
            return Decision('PESCA · COMBATE ACABOU', 'Luta acabou; voltando a pescar.', log=True)
        if self.error_mark is None:
            self.error_mark = o.error_seq
        if o.error_seq != self.last_error:
            if self.last_error is not None and o.error_kind == ERROR_INVENTORY_FULL:
                return self.halt('Bolsas cheias: o peixe não coube.', 'PESCA · BOLSAS CHEIAS')
            self.last_error = o.error_seq

        # Janela de saque aberta por muito tempo: Saque automático desligado ou bolsa cheia.
        if o.loot_open:
            self.loot_open_since = self.loot_open_since or now
            if now - self.loot_open_since > 6:
                return self.halt('A janela de saque não fecha. Ligue o Saque automático e confira as bolsas.')
        else:
            self.loot_open_since = None

        handler = getattr(self, '_' + self.phase)
        return handler(o, now)

    # ------------------------------------------------------------ fases
    def _pronto(self, o, now):
        s = self.settings
        if s.max_hours and now - self.started >= s.max_hours*3600:
            return self.halt(f'Fim da sessão de {s.max_hours:g} h. {self.stats.catches} peixes.', 'CONCLUÍDO')
        if o.free_bags is not None and o.free_bags <= s.stop_free_slots:
            return self.halt(f'Bolsas quase cheias ({o.free_bags} espaços livres). '
                             f'{self.stats.catches} peixes nesta sessão.', 'PESCA · BOLSAS CHEIAS')
        if o.loot_open:
            return Decision('PESCA · SAQUE ABERTO', 'Esperando a janela de saque fechar.')
        if o.casting:
            return Decision('PESCA · AGUARDANDO', 'Esperando terminar a conjuração atual.')
        self.go('foto', now)
        return Decision('PESCA · PREPARANDO', 'Foto da água sem boia (o mouse vai para o alto da tela).',
                        'photo', log=True)

    def _foto(self, o, now):
        # O executor tirou a foto ao executar 'photo'. Agora lança.
        self.go('lancando', now)
        self.loot_mark = o.loot_open_seq
        self.error_mark = o.error_seq
        self.stats.casts += 1
        return Decision('PESCA · LANÇANDO', 'Apertando a tecla da Pesca.', 'cast', log=True)

    def _lancando(self, o, now):
        s = self.settings
        if o.casting:
            self.cast_fails = 0
            self.go('procurando', now)
            return Decision('PESCA · PROCURANDO A BOIA', 'Linha na água; procurando a pena vermelha.', log=True)
        refused = o.error_seq != self.error_mark
        if refused or now - self.since > s.cast_timeout:
            self.cast_fails += 1
            reason = ('O WoW recusou o lançamento (água fora de alcance ou não pescável?).' if refused
                      else 'A Pesca não começou depois da tecla.')
            if self.cast_fails % s.max_cast_fails == 0:
                # 08/12: não para mais. Dá um tempo maior e tenta de novo (alguém na frente, lag...).
                self.go('pausa', now)
                self.until = now + s.long_rest
                return Decision('PESCA · NÃO LANÇOU', f'{reason} {self.cast_fails} vezes seguidas: tentando de novo '
                                f'em {s.long_rest:.0f} s. Confira vara, tecla e se está de frente para a água.', log=True)
            return self.rest(now, 'PESCA · TENTANDO DE NOVO', reason)
        return Decision('PESCA · LANÇANDO', 'Esperando a linha cair na água.')

    def _procurando(self, o, now):
        s = self.settings
        if not o.casting:
            self.stats.misses += 1
            return self.rest(now, 'PESCA · LINHA RECOLHIDA', 'A pesca acabou antes de achar a boia.')
        if o.bobber:
            self.locate_fails = 0
            self.clear_avoid = False
            self.go('observando', now)
            return Decision('PESCA · OBSERVANDO', 'Boia encontrada. Esperando a fisgada.', log=True)
        if now - self.since > s.bobber_timeout:
            self.locate_fails += 1
            self.stats.not_found += 1
            # 08/12: não para mais. Escada de recuperação: olha uma área maior, esquece os lugares
            # evitados e, se continuar errando, dá um tempo (a água pode estar lotada de boias).
            self.search_level = 2 if self.locate_fails >= 4 else 1 if self.locate_fails >= 2 else self.search_level
            if self.locate_fails % 6 == 0:
                self.clear_avoid = True
                self.go('pausa', now)
                self.until = now + s.long_rest
                return Decision('PESCA · BOIA NÃO ACHADA', f'Não achou a boia em {self.locate_fails} lançamentos '
                                f'seguidos. Dando {s.long_rest:.0f} s e tentando de novo com a busca maior.', log=True)
            if self.locate_fails >= 3:
                self.clear_avoid = True
            extra = ' Olhando uma área maior.' if self.search_level else ''
            return self.recast(now, 'PESCA · RELANÇANDO', 'Boia não encontrada; lançando de novo.' + extra)
        return Decision('PESCA · PROCURANDO A BOIA', 'Procurando a pena vermelha na água.')

    def _observando(self, o, now):
        s = self.settings
        if not o.casting:
            self.stats.misses += 1
            self.misses_row += 1
            if s.dry_run:
                return self.halt('Ensaio: a pesca acabou sem o app perceber a fisgada. Aumente a sensibilidade '
                                 '(ex.: 1,4) e veja data/pesca-boia.png.', 'ENSAIO · SEM FISGADA')
            if s.auto_tune:
                return self.rest(now, 'PESCA · AJUSTANDO', self.tune(s.step_up, 'A pesca acabou sem perceber a fisgada.'))
            if self.misses_row >= s.max_misses_in_row:
                return self.halt(f'{self.misses_row} pescas seguidas sem perceber a fisgada. Aumente a '
                                 'sensibilidade e use a câmera em primeira pessoa.', 'PESCA · SEM FISGADA')
            return self.rest(now, 'PESCA · SEM FISGADA', 'A pesca acabou sem fisgada percebida.')
        if o.bite:
            self.stats.reaction.append(now - self.since)
            if s.dry_run:
                return self.halt(f'Ensaio OK: boia achada e fisgada percebida após {now-self.since:.1f} s. '
                                 'Pode iniciar a pesca de verdade.', 'CONCLUÍDO')
            self.until = now + self.rng.uniform(s.react_min, s.react_max)
            if self.until <= now:
                # Puxa no mesmo quadro em que viu a fisgada.
                self.go('coletando', now)
                self.loot_mark = o.loot_open_seq
                return Decision('PESCA · FISGOU!', 'Fisgada! Puxando.', 'click', log=True)
            self.go('reagindo', now)
            return Decision('PESCA · FISGOU!', 'Fisgada! Clicando na boia.', log=True)
        if now - self.since > s.channel_max:
            return self.recast(now, 'PESCA · RELANÇANDO', 'A pesca passou do tempo normal; lançando de novo.')
        return Decision('PESCA · OBSERVANDO', 'Esperando a fisgada.')

    def _reagindo(self, o, now):
        if not o.casting:
            self.stats.false_bites += 1
            return self.rest(now, 'PESCA · ESCAPOU', 'A linha foi recolhida antes do clique.')
        if now < self.until:
            return Decision('PESCA · FISGOU!', 'Clicando na boia.')
        self.go('coletando', now)
        self.loot_mark = o.loot_open_seq
        return Decision('PESCA · PUXANDO', 'Clique direito na boia.', 'click', log=True)

    def _coletando(self, o, now):
        s = self.settings
        if o.loot_open_seq != self.loot_mark:
            self.stats.catches += 1
            self.misses_row = self.false_row = 0
            return self.rest(now, 'PESCA · PEIXE!', f'Peixe no saque ({self.stats.catches} na sessão).')
        if not o.casting and not o.loot_open and now - self.since > 1.0:
            return self._false(now, 'Clicou e não veio peixe (fisgada falsa ou o peixe escapou).', recast=False)
        if now - self.since > s.loot_wait:
            # Ainda pescando: o clique não pegou a boia.
            return self._false(now, 'O clique não pegou a boia.', recast=o.casting)
        return Decision('PESCA · PUXANDO', 'Esperando o saque abrir.')

    def _false(self, now, reason, recast):
        s = self.settings
        self.stats.false_bites += 1
        self.false_row += 1
        if s.auto_tune:
            reason = self.tune(s.step_down, reason)
            if recast:
                return self.recast(now, 'PESCA · AJUSTANDO', reason)
            return self.rest(now, 'PESCA · AJUSTANDO', reason)
        if self.false_row >= s.max_false_in_row:
            return self.halt(f'{self.false_row} cliques seguidos sem peixe. Diminua a sensibilidade (ex.: 0,8).',
                             'PESCA · FISGADAS FALSAS')
        if recast:
            return self.recast(now, 'PESCA · RELANÇANDO', reason)
        return self.rest(now, 'PESCA · SEM PEIXE', reason)

    def skipped_click(self, now):
        """O executor não clicou: o jogo não confirmou a boia embaixo do mouse (jogador atrás dela).
        A fisgada era de verdade, então NÃO baixa a sensibilidade; só lança de novo."""
        self.skipped += 1
        self.false_row = 0
        return self.recast(now, 'PESCA · RELANÇANDO', 'Fisgada, mas não deu para clicar com segurança na boia '
                           '(alguém atrás dela). Lançando de novo.')

    def _pausa(self, o, now):
        if now < self.until or o.loot_open:
            return Decision('PESCA · PAUSA', 'Pausa curta antes de lançar de novo.')
        self.go('pronto', now)
        return self._pronto(o, now)
