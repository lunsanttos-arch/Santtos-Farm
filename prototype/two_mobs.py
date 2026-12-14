"""Coleta com um ou mais agressores.

Fluxo (v0.6.9):
1. O primeiro corpo é coletado pela rotina normal (CorpsePolicy).
2. Se o combate continua depois de uma morte, ou recomeça durante o saque/
   esfola (um mob que chegou depois), o corpo atual é guardado (foco ou
   Target Last Target) e o app procura com Tab quem está atacando o Druida.
3. Cada agressor confirmado é seguido e atacado. Quando morre e o combate
   continua, procura o próximo. Não há limite fixo de dois.
4. Fim do combate: coleta o corpo selecionado e tenta recuperar os demais por
   Target Last Target e Target Focus. Só interage com cadáver confirmado.
   0.7.20: com 3 ou mais corpos, os que sobram são procurados pelo macro
   STFCorpo do addon (/targetexact no nome de cada corpo morto pelo Druida).
   Corpos que o jogo não permite reselecionar por atalho são informados.

Nunca ataca nem interage com um NPC que não foi confirmado como agressor.
"""
from .core import Decision
from .windows import KEYS

DEATH_GRACE = 1.5      # combate residual tolerado após uma morte
ADD_GRACE = 0.5        # combate novo durante saque/esfola antes de defender
SEARCH_LIMIT = 8.0
TAB_EVERY = 1.5
RESTORE_SETTLE = 1.0
CORPSE_TRIES = 6       # tentativas do macro de corpos por rodada de recuperação
MANUAL_WAIT = 8.0
PROGRESS_LIMIT = 20.0
FIGHT_LIMIT = 90.0


def identity(packet):
    return packet.npc_id, packet.token


def known(packet):
    return packet.cap(1) and bool(packet.npc_id) and bool(packet.token)


def same_body(packet, unit):
    return (packet.cap(1 | 2) and packet.flag(1) and packet.flag(4)
            and identity(packet) == unit)


def held_body(packet, unit):
    """Corpo ainda selecionado; com GUID oculto, confia na seleção sem troca de alvo."""
    return same_body(packet, unit) or (not packet.cap(1) and packet.flag(1) and packet.flag(4))


def alive_enemy(packet):
    return (packet.cap(2 | 4) and packet.flag(1) and packet.flag(2)
            and not packet.flag(4 | 8 | 16 | 128 | 256) and not packet.casting)


def switched_to_aggressor(packet, visual):
    """Nova seleção é um NPC vivo atacando o Druida, em combate confirmado."""
    return (packet.cap(128) and packet.flag(32) and alive_enemy(packet) and packet.flag(1024)
            and packet.reaction in (1, 2, 3, 4) and bool(packet.token))


class BearCollection:
    def __init__(self, packet, now, baseline, interval, first=None):
        from .selected_cycle import CorpsePolicy
        self.first = first or identity(packet)
        self.interval = interval
        self.order = [self.first]                 # mortes, em ordem
        self.pending = {self.first: False}        # corpo -> saque já confirmado
        self.done = {}                            # corpo -> esfola confirmada
        self.unit = self.first
        self.current = CorpsePolicy(packet, now, baseline, unit=self.first)
        self.phase = 'PRIMEIRO'
        self.since = now
        self.previous = baseline
        self.bindings = None
        self.focus_unit = None
        self.anchor = None
        self.tabs = 0
        self.last_broken = False
        self.aggressor = None
        self.queue = []
        self.restore_at = None
        self.manual_since = None
        # A carência conta a partir da morte, como na versão anterior.
        self.combat_since = now if packet.flag(32) else None
        self.hidden = 0
        self.next_attack = self.next_follow = self.next_tab = now
        self.save_step = 0
        self.progress = now
        self.hp = None
        self.completed = self.skin_confirmed = False
        self.notes = []

    # ------------------------------------------------------------ apoio
    @property
    def second(self):
        return self.order[1] if len(self.order) > 1 else None

    @property
    def second_skinned(self):
        return bool(self.second and self.done.get(self.second))

    def enter(self, state, now, reason, action=None, stop=False):
        self.phase = state
        self.since = now
        return Decision(state, reason, action, stop)

    def wait(self, reason, stop=False):
        return Decision(self.phase, reason, None, stop)

    def valid_keys(self, p):
        return set(KEYS.values()) - {0x77, p.next_vk, p.interact_vk, p.back_vk}

    def remember_progress(self):
        c = self.current
        if c.skin_confirmed or c.completed:
            self.done[self.unit] = c.skin_confirmed
            self.pending.pop(self.unit, None)
        elif c.phase in ('VERIFICAR ESFOLA', 'ESFOLAR', 'COURO'):
            self.pending[self.unit] = True

    def begin_collect(self, unit, p, now, baseline=None, reason='Coletando corpo confirmado.'):
        from .selected_cycle import CorpsePolicy
        if unit not in self.pending:
            # Placeholder de morte sem identidade: o corpo selecionado o substitui.
            placeholder = next((u for u in self.pending if u[0] == '?'), None)
            looted = self.pending.pop(placeholder, False) if placeholder else False
            self.order = [unit if u == placeholder else u for u in self.order]
            self.pending[unit] = looted
        self.unit = unit
        self.current = CorpsePolicy(p, now, baseline, looted=self.pending[unit], unit=unit)
        self.combat_since = None
        self.phase = 'COLETAR'
        self.since = now
        return Decision('COLETAR', reason)

    def register_kill(self, p):
        if known(p):
            unit = identity(p)
        elif self.aggressor and self.aggressor[0] != '?':
            unit = self.aggressor
        else:
            self.hidden += 1
            unit = ('?', self.hidden)
        if unit not in self.order:
            self.order.append(unit)
        if unit not in self.done:
            self.pending.setdefault(unit, False)
        return unit

    # ------------------------------------------------------------ passo
    def step(self, v, p):
        now = v.timestamp
        previous, self.previous = self.previous, p
        elapsed = now - self.since
        if not v.valid or not v.geometry_ok or not v.focused or v.health is None or v.health <= .25:
            return self.wait('Leitura inválida, perda de foco ou vida crítica.', stop=True)
        if not p.cap(128):
            return self.wait('Estado de combate indisponível.', stop=True)
        bindings = (p.next_vk, p.last_vk, p.focus_set_vk, p.focus_get_vk)
        if self.bindings is not None and self.bindings != bindings:
            return self.wait('Os atalhos de seleção mudaram durante a coleta com vários alvos.', stop=True)
        combat = p.flag(32)

        if self.phase in ('PRIMEIRO', 'COLETAR'):
            if combat:
                if self.combat_since is None:
                    self.combat_since = now
                grace = DEATH_GRACE if self.current.phase == 'CADÁVER' else ADD_GRACE
                if now - self.combat_since >= grace:
                    return self.defend(now, p)
                if self.current.phase != 'CADÁVER':
                    return self.wait('Combate detectado durante a coleta; confirmando antes de defender.')
            else:
                self.combat_since = None
            return self.collect(v, p, previous)

        if self.phase == 'GUARDAR CORPO':
            if held_body(p, self.unit) and p.flag(2048):
                self.focus_unit = self.unit
                self.anchor = 'focus'
                return self.start_search(now, 'Corpo guardado no foco.')
            if not combat and same_body(p, self.unit):
                return self.begin_collect(self.unit, p, now, reason='Combate terminou antes de procurar agressor; retomando a coleta.')
            if elapsed > 1.5:
                self.anchor = 'last' if p.last_vk in self.valid_keys(p) else None
                return self.start_search(now, 'O foco não confirmou; defendendo assim mesmo.')
            return self.wait('Aguardando confirmar o corpo no foco.')

        if self.phase == 'PROCURAR AGRESSOR':
            if not combat:
                return self.after_combat(now, p, 'Combate terminou.')
            if elapsed > SEARCH_LIMIT:
                return self.wait('Agressor não identificado pelo jogo em 8 s. Assuma o controle.', stop=True)
            if (alive_enemy(p) and p.flag(1024)
                    and (not known(p) or identity(p) not in self.order)):
                self.aggressor = identity(p) if known(p) else ('?', 'vivo')
                self.next_attack = now + .4
                self.next_follow = now + 2
                self.progress = now
                self.hp = v.target_health
                return self.enter('AGRESSOR EM COMBATE', now,
                                  f'Agressor nº {len(self.order)+1} confirmado atacando o Druida. Aproximando.', 'interact')
            if now >= self.next_tab:
                self.next_tab = now + TAB_EVERY
                self.tabs += 1
                if self.anchor == 'last' and self.tabs > 1 and not self.last_broken:
                    self.last_broken = True
                    self.notes.append('Sem foco livre: novas buscas com Tab podem impedir a volta ao corpo pelo último alvo.')
                    return Decision(self.phase, 'Tab não achou o agressor; nova busca. Prioridade: defender. '
                                    'O retorno pelo último alvo pode se perder.', 'next')
                return Decision(self.phase, 'Procurando quem está atacando o Druida.', 'next')
            return self.wait('Aguardando identificar o agressor selecionado.')

        if self.phase == 'GUARDAR PRIMEIRO':
            if not combat and not (p.flag(1) and p.flag(2)):
                return self.after_combat(now, p, 'Combate terminou.')
            return self.save_first(v, p, now, elapsed)

        if self.phase == 'AGRESSOR EM COMBATE':
            return self.fight(v, p, now, elapsed, combat, previous)

        if self.phase == 'MORTE EM COMBATE':
            if not combat:
                if p.flag(1) and p.flag(4):
                    unit = identity(p) if known(p) else self.order[-1]
                    return self.begin_collect(unit, p, now, baseline=previous,
                                              reason='Combate terminou. Coletando o último corpo.')
                return self.after_combat(now, p, 'Combate terminou.')
            if elapsed >= DEATH_GRACE:
                return self.defend(now, p, saving=False)
            return self.wait('Agressor morto; conferindo se o combate continua.')

        if self.phase in ('RECUPERAR CORPO', 'VOLTAR AO CORPO'):
            return self.restore(v, p, now, combat)

        return self.wait('Estado de coleta inválido.', stop=True)

    # ------------------------------------------------------------ fases
    def defend(self, now, p, saving=True):
        """Guarda o corpo atual (se houver) e procura o agressor."""
        if not p.cap(512):
            return self.wait('Atalhos de seleção indisponíveis no addon; atualize o addon.', stop=True)
        if saving:
            if self.current.skin_success(p):
                # A esfola terminou no mesmo quadro em que o combate começou.
                self.current.skin_confirmed = True
            selected = held_body(p, self.unit)
            if not selected and known(p) and p.flag(1):
                return self.wait('O corpo em coleta perdeu a identificação.', stop=True)
            self.remember_progress()
            saving = selected and self.unit in self.pending
        self.bindings = (p.next_vk, p.last_vk, p.focus_set_vk, p.focus_get_vk)
        if p.next_vk not in KEYS.values() or p.next_vk == 0x77:
            return self.wait('Configure Target Nearest Enemy para procurar o agressor.', stop=True)
        valid = self.valid_keys(p)
        focus_ok = (p.focus_set_vk in valid and p.focus_get_vk in valid
                    and p.focus_set_vk != p.focus_get_vk)
        self.tabs = 0
        if alive_enemy(p) and p.flag(1024) and (not known(p) or identity(p) not in self.order):
            # O jogo (ou o jogador) já selecionou quem está atacando.
            return self.engage(p, now, None, 'O agressor já está selecionado.')
        if saving and focus_ok and self.focus_unit is None and not p.flag(4096):
            return self.enter('GUARDAR CORPO', now, 'Marcando o corpo atual como foco antes de defender.', 'set_focus')
        if p.last_vk in valid:
            self.anchor = 'last'
            return self.start_search(now, 'Corpo será recuperado pelo último alvo.')
        # Sem atalhos de volta: defender vem antes de guardar o corpo. Depois do
        # combate o app espera 8 s para você selecionar o corpo no jogo.
        self.anchor = None
        if saving:
            self.notes.append('Sem Target Last Target/foco: o corpo anterior depende de seleção manual.')
        return self.start_search(now, 'Sem atalho de volta ao corpo (associe Target Last Target). Defendendo primeiro.')

    def engage(self, p, now, v, detail):
        self.aggressor = identity(p) if known(p) else ('?', 'vivo')
        self.next_attack = now + .4
        self.next_follow = now + 2
        self.progress = now
        self.hp = v.target_health if v is not None else None
        return self.enter('AGRESSOR EM COMBATE', now,
                          f'{detail} Agressor nº {len(self.order)+1}; aproximando.', 'interact')

    @classmethod
    def from_switch(cls, packet, now, first, interval):
        """O alvo trocou sozinho para quem está atacando: o primeiro mob fica
        pendente (provável cadáver) e a luta continua com o novo agressor.

        Com atalhos de foco, antes de lutar guarda o primeiro corpo no foco
        (G volta ao corpo, H marca o foco, G volta ao agressor). Assim, depois do
        combate, o último alvo devolve o segundo corpo e o foco devolve o primeiro."""
        obj = cls(packet, now, packet, interval, first=first)
        obj.anchor = 'last'
        obj.aggressor = identity(packet) if known(packet) else ('?', 'vivo')
        valid = obj.valid_keys(packet)
        if (packet.last_vk in valid and packet.focus_set_vk in valid and packet.focus_get_vk in valid
                and packet.focus_set_vk != packet.focus_get_vk and not packet.flag(4096)):
            obj.bindings = (packet.next_vk, packet.last_vk, packet.focus_set_vk, packet.focus_get_vk)
            obj.save_step = 1
            obj.phase, obj.since = 'GUARDAR PRIMEIRO', now
            return obj, Decision('GUARDAR PRIMEIRO', 'O jogo selecionou o segundo NPC. Voltando ao primeiro corpo para guardá-lo no foco.', 'last')
        decision = obj.engage(packet, now, None, 'O jogo selecionou o segundo NPC.')
        return obj, decision

    def save_first(self, v, p, now, elapsed):
        first = self.first
        if self.save_step == 1:
            if p.flag(1) and p.flag(4) and (not known(p) or identity(p) == first):
                self.save_step = 2
                return Decision(self.phase, 'Primeiro corpo selecionado; marcando como foco.', 'set_focus')
        elif self.save_step == 2:
            if p.flag(2048) and p.flag(4):
                self.focus_unit = first
                self.save_step = 3
                return Decision(self.phase, 'Primeiro corpo guardado no foco. Voltando ao agressor.', 'last')
        elif self.save_step == 3:
            if alive_enemy(p) and (not known(p) or identity(p) == self.aggressor or self.aggressor[0] == '?'):
                return self.engage(p, now, v, 'Agressor de volta na seleção.')
        if elapsed > 2.5:
            # Não deu para guardar: defender vem primeiro. O Tab acha o agressor.
            self.anchor = 'last' if self.focus_unit is None else 'focus'
            return self.start_search(now, 'Não consegui guardar o primeiro corpo a tempo; defendendo.')
        return self.wait('Guardando o primeiro corpo antes de lutar.')

    def start_search(self, now, detail):
        self.next_tab = now + TAB_EVERY
        self.tabs = 1
        return self.enter('PROCURAR AGRESSOR', now, detail+' Selecionando o agressor.', 'next')

    def fight(self, v, p, now, elapsed, combat, previous):
        dead = p.flag(1) and p.flag(4) and (not known(p) or identity(p) == self.aggressor
                                             or self.aggressor[0] == '?')
        if dead:
            unit = self.register_kill(p)
            if combat:
                return self.enter('MORTE EM COMBATE', now,
                                  f'Agressor morto ({len(self.order)} corpos). Conferindo se há outro atacando.')
            return self.begin_collect(unit, p, now, baseline=previous,
                                      reason=f'{len(self.order)} corpos identificados. Combate terminou; coletando.')
        if not p.flag(1) and p.cap(1):
            # O WoW limpa a seleção quando o alvo morre: conta como provável morte.
            # Se estiver vivo, a volta pelo último alvo mostra e ele não é coletado.
            if self.aggressor and self.aggressor[0] != '?':
                self.register_kill(p)
            if not combat:
                return self.after_combat(now, p, 'Seleção do agressor perdida após o combate.')
            return self.enter('MORTE EM COMBATE', now, 'Seleção do agressor sumiu (provável morte); conferindo se o combate continua.')
        if elapsed > FIGHT_LIMIT or now - self.progress > PROGRESS_LIMIT:
            return self.wait('Agressor sem progresso ou fora de alcance.', stop=True)
        if known(p) and identity(p) != self.aggressor and self.aggressor[0] != '?':
            if combat and p.flag(1) and p.flag(4) and now - getattr(self, 'drift_at', -9) > 1.5:
                # 01/12: a seleção pulou para um cadáver (Tecla de interação) enquanto o agressor batia.
                self.drift_at = now
                self.no_follow = True     # daqui em diante só a macro: o F voltaria para o cadáver
                return Decision(self.phase, 'A seleção pulou para um cadáver no meio da luta; voltando ao agressor.',
                                'last' if p.last_vk else 'next')
            return self.wait('Aguardando identificar o mesmo agressor.')
        if not combat or not alive_enemy(p):
            return self.wait('Aguardando confirmar combate e alvo.')
        if v.target_health is not None and (self.hp is None or v.target_health < self.hp - .015):
            self.progress, self.hp = now, v.target_health
        if not getattr(self, 'no_follow', False) and now >= self.next_follow and (p.flag(64) or now - self.progress >= 2):
            self.next_follow = now + 2
            return Decision(self.phase, 'Acompanhando o agressor.', 'interact')
        if now >= self.next_attack:
            self.next_attack = now + self.interval
            return Decision(self.phase, 'Acionando a macro contra o agressor.', 'attack')
        return self.wait('Aguardando o intervalo da macro.')

    def after_combat(self, now, p, detail):
        """Monta a fila de recuperação dos corpos pendentes."""
        for unit in list(self.pending):
            if same_body(p, unit):
                return self.begin_collect(unit, p, now, reason=detail+' Corpo selecionado; coletando.')
        if not self.pending:
            return self.finish(now)
        valid = self.valid_keys(p)
        self.queue = []
        if p.last_vk in valid:
            self.queue.append('last')
        if self.focus_unit in self.pending and p.focus_get_vk in valid:
            self.queue.append('get_focus')
        self.corpse_macro = self.corpse_key_ok(p)
        if self.corpse_macro:
            # 3+ corpos: o último alvo e o foco só alcançam dois. O macro do addon
            # seleciona pelo nome cada corpo que ele viu o Druida matar.
            self.queue += ['corpse'] * min(CORPSE_TRIES, len(self.pending)+1)
        self.manual_since = None
        return self.next_restore(now, detail)

    def corpse_key_ok(self, p):
        key = getattr(p, 'corpse_vk', 0)
        return (key in self.valid_keys(p) and getattr(p, 'corpse_pending', 0) > 0
                and key not in (p.last_vk, p.focus_set_vk, p.focus_get_vk))

    def next_restore(self, now, detail=''):
        if self.queue:
            action = self.queue.pop(0)
            self.restore_at = now
            label = {'last': 'Target Last Target', 'get_focus': 'Target Focus',
                     'corpse': 'macro de corpos (STFCorpo)'}[action]
            return self.enter('RECUPERAR CORPO', now, (detail+' ').lstrip()+f'Recuperando corpo por {label}.', action)
        self.manual_since = now
        return self.enter('VOLTAR AO CORPO', now,
                          f'{len(self.pending)} corpo(s) sem atalho de retorno. Selecione no jogo em até 8 s ou o ciclo segue.')

    def restore(self, v, p, now, combat):
        if combat:
            return self.defend(now, p, saving=False)
        if p.flag(1) and p.flag(4) and known(p):
            unit = identity(p)
            if unit in self.pending or (unit not in self.done and any(u[0] == '?' for u in self.pending)):
                return self.begin_collect(unit, p, now, reason='Corpo pendente confirmado; coletando.')
        if self.phase == 'RECUPERAR CORPO':
            if self.queue and self.queue[0] == 'corpse' and not self.corpse_key_ok(p):
                # O addon não vê mais corpo pendente: as próximas tentativas não acham nada.
                self.queue = [a for a in self.queue if a != 'corpse']
            if now - self.restore_at < RESTORE_SETTLE:
                return self.wait('Aguardando a seleção do jogo.')
            return self.next_restore(now, 'A seleção não é um corpo pendente.')
        if now - self.manual_since >= MANUAL_WAIT:
            return self.finish(now)
        return self.wait('Aguardando seleção manual de um corpo pendente.')

    def collect(self, v, p, previous):
        result = self.current.step(v, p)
        if not result.stop or not self.current.completed:
            return result
        self.done[self.unit] = self.current.skin_confirmed
        self.pending.pop(self.unit, None)
        if len(self.order) == 1 and not self.pending:
            self.completed = True
            self.skin_confirmed = self.current.skin_confirmed
            return result
        if self.pending:
            return self.after_combat(v.timestamp, p, 'Corpo coletado.')
        return self.finish(v.timestamp)

    def finish(self, now):
        self.completed = True
        skins = sum(1 for value in self.done.values() if value)
        self.skin_confirmed = skins > 0
        total, collected = len(self.order), len(self.done)
        if total == 2 and collected == 2:
            reason = f'Dois corpos saqueados. Esfolas confirmadas: {skins}.'
        else:
            reason = f'{collected} de {total} corpos saqueados. Esfolas confirmadas: {skins}.'
        if self.pending:
            reason += f' {len(self.pending)} corpo(s) não puderam ser reselecionados por atalho.'
            if not getattr(self, 'corpse_macro', False):
                self.notes.append('Corpo sem retorno: atualize o addon (aba 🧩 Addon) para ativar o macro de corpos STFCorpo.')
        return self.enter('CONCLUÍDO', now, reason, stop=True)
