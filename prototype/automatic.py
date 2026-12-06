"""Ciclo limitado de couro. Sem rotas por tempo ou classificação por aparência."""
from dataclasses import dataclass
import math
from .core import Decision
from .telemetry import setup_errors
from .two_mobs import BearCollection, switched_to_aggressor
from .tracking import FollowTarget, LostTarget, Reselect, can_follow, same_unit, in_combat as combat_state


@dataclass
class AutoSettings:
    reserve: float = .25
    initial_cost: float = .30
    margin: float = .10
    pull_health: float = .85
    cast_interval: float = 3.0
    maximum_session: float = 300.0

    def validate(self):
        for name in ('reserve', 'initial_cost', 'margin', 'pull_health'):
            value = getattr(self, name)
            if not math.isfinite(value) or not 0 < value < 1:
                raise ValueError('Percentual inválido: '+name)
        if self.reserve+self.initial_cost+self.margin > 1:
            raise ValueError('Custo inicial + reserva + margem precisam caber em 100% de mana.')
        if not 1 <= self.cast_interval <= 15 or not math.isfinite(self.cast_interval):
            raise ValueError('Intervalo da magia: entre 1 e 15 segundos.')
        if not 30 <= self.maximum_session <= 1800 or not math.isfinite(self.maximum_session):
            raise ValueError('Sessão: entre 30 segundos e 30 minutos.')


def eligibility(packet, visual, allow_neutral=True, require_skin=True, level_above=0):
    if not packet.cap(1 | 2 | 4):
        return False, 'Identidade ou estado do alvo indisponível.'
    if not packet.flag(1) or packet.flag(4) or not packet.flag(2) or packet.flag(8 | 16):
        return False, 'Sem NPC inimigo vivo permitido.'
    if not packet.npc_id or not packet.token:
        return False, 'ID do NPC desconhecido.'
    tap_known = packet.cap(1024)
    if tap_known and packet.flag(8192):
        return False, 'Mob já marcado por outro jogador (nome cinza): sem saque nem couro.'
    # Addon 0.7.7+: a reação e a marcação vêm do próprio jogo; a cor na tela vira só reserva.
    if not (visual.attackable or tap_known) or (not allow_neutral and packet.reaction == 4):
        return False, 'Reação do alvo bloqueada pelo filtro visual.'
    if packet.reaction not in (1, 2, 3, 4) or (packet.reaction == 4 and not allow_neutral):
        return False, 'Reação do NPC desconhecida ou não permitida.'
    if not packet.target_level or not packet.player_level:
        return False, 'Nível desconhecido.'
    if packet.target_level > packet.player_level+max(0, int(level_above)):
        return False, f'Nível {packet.target_level} alto demais (personagem {packet.player_level}).'
    if not require_skin:
        return True, f'NPC {packet.npc_id} nível {packet.target_level}: alvo permitido na rota.'
    if packet.known_skin != 1 or packet.known_rank < 1:
        return False, f'NPC {packet.npc_id}: Skinning ainda não confirmado. Esfole um exemplar manualmente para aprender.'
    if packet.skill < packet.known_rank:
        return False, f'Skinning {packet.skill}; registro confirmado com habilidade {packet.known_rank}.'
    return True, f'NPC {packet.npc_id}: couro confirmado; Skinning {packet.skill}.'


class AutoPolicy:
    def __init__(self, settings=None, stats=None, allow_neutral=True, bear=False, defend=False, require_skin=True,
                 level_above=0):
        self.require_skin = require_skin
        self.level_above = level_above
        # defend: usado pela rota quando um NPC ataca o Druida; luta com qualquer
        # agressor confirmado (sem exigir couro conhecido) e coleta se possível.
        self.defend = defend
        self.settings = settings or AutoSettings()
        self.settings.validate()
        self.stats = stats if stats is not None else {}
        self.allow_neutral = allow_neutral
        self.bear = bear
        self.phase = 'INIT'
        self.started = None
        self.since = 0
        self.next_action = 0
        self.target = None
        self.npc = 0
        self.level = 0
        self.skipped = set()
        self.searches = 0
        self.stable = 0
        self.last_candidate = None
        self.start_mana = 1
        self.low_mana = 1
        self.progress_at = 0
        self.target_health = 1
        self.loot_base = self.loot_open_base = self.bag_base = self.skin_base = 0
        self.error_base = 0
        self.recent_error_kind = 0
        self.attempts = 0
        self.completed = 0
        self.stopped = False
        self.bindings = None
        self.corpse=None
        self.lost_target=None
        self.reselect=Reselect()
        self.vision_lost=None
        self.follow=None
        self.last_follow=0
        self.previous_packet=None

    def result(self, reason, action=None, stop=False):
        self.stopped = self.stopped or stop
        return Decision(self.phase, reason, action, stop)

    def go(self, phase, now, reason, action=None):
        self.phase, self.since, self.attempts = phase, now, 0
        self.next_action = now+.8 if action else now
        return self.result(reason, action)

    def search(self, now, reason):
        if self.target:
            self.skipped.add(self.target)
        self.target = None
        self.stable = 0
        self.searches += 1
        if self.searches > 30:
            return self.result('Nenhum novo NPC confirmado encontrado em 30 buscas. Mude de área ou ensine outros tipos.', stop=True)
        return self.go('BUSCA', now, reason, 'next')

    def learn_cost(self):
        record = self.stats.setdefault(str(self.npc), {})
        cost = max(0, self.start_mana-self.low_mana)
        record['max_cost'] = max(float(record.get('max_cost', 0)), cost)
        record['fights'] = int(record.get('fights', 0))+1

    def step(self, visual, packet):
        now = visual.timestamp
        previous=self.previous_packet or packet
        self.previous_packet=packet
        if self.stopped:
            return self.result('Sessão encerrada.', stop=True)
        if self.started is None:
            self.started = self.since = now
        if not visual.focused or not visual.geometry_ok or not visual.valid or visual.health is None or (not self.bear and visual.mana is None):
            return self.result('Foco, geometria ou leitura de vida/mana inválida.' if not self.bear else 'Foco, geometria ou vida inválidos.', stop=True)
        confirmed_dead=packet.cap(1|2) and packet.flag(4) and packet.token==self.target and packet.npc_id==self.npc
        if now-self.started >= self.settings.maximum_session and self.corpse is None and not confirmed_dead:
            return self.result('Limite da sessão atingido.', stop=True)
        if visual.health <= .25:
            return self.result('Vida crítica. Sessão interrompida.', stop=True)
        fighting_bear = self.bear and self.phase in ('APROXIMAR','FREAR','COMBATE','RECUPERAR CADÁVER','CADÁVER')
        errors = setup_errors(packet, require_attack=not self.bear,
                              require_movement=not (fighting_bear or self.corpse is not None or self.defend))
        if errors:
            return self.result(errors[0], stop=True)
        bindings = (packet.interact_vk, packet.next_vk, packet.back_vk, 0 if self.bear else packet.attack_spell)
        if self.bindings is not None and bindings != self.bindings:
            return self.result('Teclas ou magia do addon mudaram durante a sessão.', stop=True)
        self.bindings = bindings
        if not packet.free_bags and not (self.defend and self.corpse is None):
            # Em defesa, luta mesmo com a bolsa cheia; só a coleta é que para.
            return self.result('Bolsas sem espaço livre.', stop=True)
        if self.bear and self.corpse is not None:
            decision=self.corpse.step(visual,packet)
            self.phase=decision.state
            if decision.stop and self.corpse.completed and self.corpse.skin_confirmed:
                self.completed+=1;self.searches=0;self.corpse=None
                if now-self.started>=self.settings.maximum_session:
                    return self.result('Coleta concluída; limite da sessão atingido.',stop=True)
                return self.search(now,f'Ciclo {self.completed} confirmado. {decision.reason} Buscando próximo NPC esfolável.')
            return self.result(decision.reason,decision.action,decision.stop)
        in_combat = combat_state(packet,visual)
        if self.phase in ('INIT', 'BUSCA', 'AVALIAR', 'RECUPERAR') and in_combat and not self.defend:
            return self.result('Combate inesperado antes de aprovar um alvo.', stop=True)
        if self.phase == 'INIT':
            self.stable += 1
            if self.stable < (2 if self.defend else 5):
                return self.result('Conferindo cinco leituras antes de agir.')
            return self.go('AVALIAR', now, 'Consultando NPC selecionado.')
        if self.phase == 'BUSCA':
            if now-self.since < .8:
                return self.result('Aguardando a seleção nativa do próximo inimigo.')
            return self.go('AVALIAR', now, 'Conferindo o novo alvo.')
        if self.phase in ('AVALIAR', 'RECUPERAR'):
            candidate = (packet.npc_id, packet.token)
            if candidate != self.last_candidate:
                self.stable, self.last_candidate = 0, candidate
            self.stable += 1
            if self.stable < 3:
                return self.result('Confirmando identidade do NPC.')
            if self.defend:
                allowed = (packet.cap(2 | 4) and packet.flag(1) and packet.flag(2) and not packet.flag(4 | 8 | 16)
                           and (packet.flag(1024) or in_combat) and bool(packet.token))
                reason = 'Defendendo do NPC que atacou o Druida.' if allowed else 'A seleção não é um agressor.'
            else:
                allowed, reason = eligibility(packet, visual, self.allow_neutral, self.require_skin, self.level_above)
            if not allowed or packet.token in self.skipped:
                self.target = packet.token
                return self.search(now, reason if not allowed else 'Exemplar já avaliado; procurando outro.')
            self.target, self.npc, self.level = packet.token, packet.npc_id, packet.target_level
            record = self.stats.get(str(self.npc), {})
            # Nunca reduz o custo inicial com uma única luta barata; máximo observado é conservador.
            estimated = max(self.settings.initial_cost, float(record.get('max_cost', 0)))
            required = estimated+self.settings.reserve+self.settings.margin
            if not self.bear and required > 1:
                return self.search(now, 'Custo observado alto demais para manter a reserva configurada.')
            if not self.defend and ((not self.bear and visual.mana < required) or visual.health < self.settings.pull_health):
                if self.phase != 'RECUPERAR':
                    return self.go('RECUPERAR', now, f'Aguardando vida {self.settings.pull_health:.0%} para este NPC.' if self.bear else f'Aguardando vida {self.settings.pull_health:.0%} e mana {required:.0%} para este NPC.')
                if now-self.since > 90:
                    return self.result('Recuperação excedeu 90 s. Descanse ou use consumíveis manualmente.', stop=True)
                return self.result(f'NPC {self.npc} confirmado. Aguardando recuperar a vida.' if self.bear else f'NPC {self.npc} confirmado. Mana exigida {required:.0%}; reserva {self.settings.reserve:.0%}.')
            if (packet.flag(64) or packet.casting) and not self.defend:
                return self.result('Pare o personagem antes de iniciar a aproximação.', stop=True)
            self.start_mana = self.low_mana = visual.mana if not self.bear else 0
            self.error_base = packet.error_seq
            self.recent_error_kind = 0
            if self.bear:
                self.follow=FollowTarget(now,self.npc,self.target)
                self.last_follow=now
            return self.go('APROXIMAR', now, f'{reason} Aproximando com Interagir com alvo.', 'interact')
        if self.bear and self.phase == 'COMBATE' and not packet.flag(1) and packet.cap(1):
            self.lost_target = LostTarget(now)
        if (self.lost_target is not None and self.bear and packet.cap(1) and packet.flag(1)
                and not same_unit(packet, self.npc, self.target) and switched_to_aggressor(packet, visual)):
            # Macro com /targetenemy: o alvo sumiu um quadro e voltou no próximo agressor.
            self.lost_target = None
            self.learn_cost()
            self.corpse, decision = BearCollection.from_switch(packet, now, (self.npc, self.target),
                                                               self.settings.cast_interval)
            self.phase = decision.state
            return self.result(decision.reason, decision.action, decision.stop)
        if self.lost_target is not None:
            recovery = self.lost_target.step(now, packet, self.npc, self.target)
            if recovery is not None:
                self.phase = recovery.state
                if (recovery.stop and packet.cap(128) and not packet.flag(32)
                        and not packet.flag(1) and not packet.casting):
                    # Alvo sumiu sem cadáver e o combate acabou: nada a coletar.
                    # O modo contínuo segue para outro NPC em vez de parar.
                    self.lost_target = None
                    return self.search(now, recovery.reason+' Procurando outro NPC.')
                return self.result(recovery.reason, recovery.action, recovery.stop)
            self.phase = 'COMBATE'
            self.lost_target = None
        # A partir do primeiro movimento, o GUID resumido fica fixo até concluir o cadáver.
        gone_after_skin = (not packet.flag(1) and self.phase in ('SAQUE', 'ESFOLAR', 'COURO')
                           and self.skin_succeeded(packet))
        # GUID oculto em combate é desconhecido, não uma troca de alvo: nenhuma
        # tecla de seleção é enviada entre a aprovação e o cadáver.
        if (self.bear and self.phase == 'COMBATE' and packet.cap(1) and packet.flag(1)
                and not same_unit(packet, self.npc, self.target) and switched_to_aggressor(packet, visual)):
            self.learn_cost()
            self.corpse, decision = BearCollection.from_switch(packet, now, (self.npc, self.target),
                                                               self.settings.cast_interval)
            self.phase = decision.state
            return self.result(decision.reason, decision.action, decision.stop)
        if not gone_after_skin and (not packet.flag(1) or not same_unit(packet, self.npc, self.target)):
            if self.bear and packet.cap(1) and self.phase in ('APROXIMAR', 'FREAR', 'COMBATE', 'SAQUE', 'ESFOLAR', 'COURO'):
                recovery = self.reselect.step(now, packet, self.phase)
                if recovery is not None:
                    return self.result(recovery.reason, recovery.action)
            return self.result('O alvo mudou ou desapareceu durante o ciclo.', stop=True)
        self.reselect.ok()
        if packet.error_seq != self.error_base:
            self.error_base = packet.error_seq
            self.recent_error_kind = packet.error_kind
            if packet.error_kind in (3, 5, 6):
                return self.result('Erro de bolsas, alvo não esfolável ou habilidade insuficiente no jogo.', stop=True)
        if self.phase in ('APROXIMAR', 'FREAR', 'COMBATE'):
            if not self.bear:
                self.low_mana = min(self.low_mana, visual.mana)
            if packet.flag(4):
                self.learn_cost()
                if self.bear:
                    self.corpse=BearCollection(packet,now,previous,self.settings.cast_interval,first=(self.npc,self.target))
                    decision=self.corpse.step(visual,packet)
                    self.phase=decision.state
                    return self.result(decision.reason,decision.action,decision.stop)
                self.loot_base, self.loot_open_base = packet.loot_seq, packet.loot_open_seq
                self.bag_base, self.skin_base = packet.bag_seq, packet.skin_seq
                return self.go('CADAVER', now, 'Morte confirmada pelo addon; cancelando movimento.', 'back')
        if self.phase == 'APROXIMAR':
            if self.bear:
                decision=self.follow.step(now,packet)
                if decision.state == 'COMBATE':
                    self.progress_at, self.target_health = now, visual.target_health or 1
                    return self.go('COMBATE', now, decision.reason)
                if decision.action=='interact':self.last_follow=now
                if decision.action=='back':
                    return self.go('FREAR',now,decision.reason,'back')
                return self.result(decision.reason,decision.action,decision.stop)
            if now-self.since > 12:
                return self.result('Aproximação sem conclusão em 12 s. Verifique obstáculos e Click to Move.', stop=True)
            if (not self.bear and packet.range_state == 2 and packet.cap(16)) or (now-self.since > 1.2 and not packet.flag(64)):
                return self.go('FREAR', now, 'Alcance ou fim do movimento detectado; parando antes de conjurar.', 'back')
            return self.result('Aguardando aproximação nativa; limite de 12 s.')
        if self.phase == 'FREAR':
            if now-self.since > 2:
                return self.result('O personagem não confirmou a parada.', stop=True)
            if packet.flag(64) or now-self.since < .5:
                return self.result('Aguardando parar o movimento.')
            self.progress_at, self.target_health = now, visual.target_health or 1
            return self.go('COMBATE', now, 'Iniciando a magia ofensiva configurada.')
        if self.phase == 'COMBATE':
            if not packet.flag(2):
                return self.result('O alvo vivo deixou de ser permitido.', stop=True)
            if not visual.attackable:
                # A barra do alvo pode falhar por um quadro (golpe final, efeito na tela).
                # O addon é a fonte confiável: só desiste se a tela discordar por 1,5 s.
                self.vision_lost = self.vision_lost or now
                if now-self.vision_lost > 1.5 and not self.bear:
                    return self.result('O alvo vivo deixou de ser permitido.', stop=True)
            else:
                self.vision_lost = None
            if self.recent_error_kind in (1, 2) and now-self.since > 4 and not in_combat:
                return self.result('Magia não iniciou: confira alcance e orientação.', stop=True)
            if visual.target_health is not None and visual.target_health < self.target_health-.015:
                self.progress_at, self.target_health = now, visual.target_health
            if now-self.progress_at > 20 or now-self.since > 90:
                return self.result('Luta sem progresso ou longa demais.', stop=True)
            if not self.bear and visual.mana <= self.settings.reserve:
                return self.result('Reserva de mana atingida durante a luta; interrompido.', stop=True)
            if (self.bear and can_follow(packet,self.npc,self.target) and now-self.last_follow>=1
                    and (packet.flag(64) or now-self.progress_at>=2)):
                self.last_follow=now
                return self.result('Atualizando a aproximação do mesmo mob durante a luta.','interact')
            if packet.casting or now < self.next_action:
                return self.result('Aguardando conjuração/intervalo da magia.')
            self.next_action = now+self.settings.cast_interval
            return self.result('Acionando ataque/macro no NPC aprovado.' if self.bear else 'Conjurando no NPC aprovado antes da luta.', 'attack')
        if self.phase == 'CADAVER':
            if in_combat:
                if now-self.since > 10:
                    return self.result('Ainda em combate após a morte do alvo.', stop=True)
                return self.result('Aguardando sair de combate para saquear.')
            if now-self.since < .6 or packet.casting:
                return self.result('Aguardando estabilizar o cadáver.')
            return self.go('SAQUE', now, 'Interagindo com o cadáver para saque automático.', 'interact')
        if in_combat:
            return self.result('Novo combate interrompeu o saque/Skinning.', stop=True)
        if self.phase == 'SAQUE':
            if self.skin_succeeded(packet):
                return self.go('COURO', now, 'Skinning confirmado no próprio cadáver; aguardando recolher couro.')
            # LOOT_CLOSED pode piscar entre dois frames; contador preserva esse evento.
            if packet.loot_seq != self.loot_base and not packet.flag(256):
                self.skin_base = packet.skin_seq
                self.loot_base, self.bag_base = packet.loot_seq, packet.bag_seq
                return self.go('ESFOLAR', now, 'Saque fechado confirmado; iniciando Skinning.', 'interact')
            if now-self.since > 15:
                return self.result('Saque não foi confirmado em 15 s. Verifique autoloot, distância e bolsas.', stop=True)
            return self.result('Aguardando LOOT_CLOSED ou conclusão de Skinning.')
        if self.phase == 'ESFOLAR':
            if self.skin_succeeded(packet):
                return self.go('COURO', now, 'Conjuração de Skinning confirmada para este cadáver.')
            if now-self.since > 15:
                return self.result('Skinning não confirmado em 15 s. Confira saque completo, faca e habilidade.', stop=True)
            # Em falha de profissão pode haver nova tentativa; nenhuma repetição durante cast ou movimento.
            if not packet.casting and not packet.flag(64) and not packet.flag(256) and now-self.since > 4 and now >= self.next_action and self.attempts < 2:
                self.attempts += 1
                self.next_action = now+4
                return self.result('Repetindo interação de Skinning após espera.', 'interact')
            return self.result('Aguardando sucesso real da conjuração de Skinning.')
        if self.phase == 'COURO':
            # Só conta ciclo após sucesso identificado + autoloot fechado ou inventário atualizado.
            if not packet.flag(256) and (packet.loot_seq != self.loot_base or packet.bag_seq != self.bag_base):
                self.completed += 1
                self.searches = 0
                return self.search(now, f'Ciclo {self.completed} confirmado. Buscando próximo NPC esfolável.')
            if now-self.since > 8:
                return self.result('Skinning concluiu, mas recebimento/fechamento do couro não foi confirmado.', stop=True)
            return self.result('Aguardando evento de saque/inventário depois de esfolar.')
        return self.result('Estado automático inválido.', stop=True)

    def skin_succeeded(self, packet):
        return (packet.skin_seq != self.skin_base and packet.skin_npc == self.npc
                and packet.skin_token == self.target)
