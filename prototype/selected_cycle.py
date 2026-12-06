"""Um alvo selecionado: combate visual já funcional seguido de saque e esfola."""
from .core import Decision, DruidStarterPolicy, DruidBearPolicy, WarlockSettings
from .telemetry import setup_errors, capability_errors
from .two_mobs import BearCollection, switched_to_aggressor
from .tracking import FollowTarget, LostTarget, Reselect, can_follow, in_combat, same_unit
from dataclasses import replace


def selected_eligible(packet, visual, allow_neutral=True):
    if not packet.cap(1|2) or not packet.flag(1) or not packet.npc_id or not packet.token:
        return False,'Selecione um NPC e aguarde a identificação pelo addon.'
    if packet.flag(8|16):
        return False,'Jogadores e pets não são alvos deste ciclo.'
    if packet.flag(4):
        return True,'Cadáver selecionado; pode começar pelo saque.'
    if not packet.cap(4) or not packet.flag(2) or not visual.attackable or packet.reaction not in (1,2,3,4):
        return False,'Selecione um NPC inimigo permitido.'
    if packet.reaction==4 and not allow_neutral:
        return False,'O filtro de alvos amarelos está desligado.'
    if not packet.target_level or not packet.player_level or packet.target_level>packet.player_level:
        return False,'Nível desconhecido ou acima do personagem.'
    return True,'Alvo selecionado. Após a morte, o ciclo faz saque e confere Skinning.'


class CorpsePolicy:
    def __init__(self, packet, now, baseline=None, looted=False, unit=None):
        baseline=baseline or packet
        # unit permite retomar um corpo conhecido quando o addon ainda não
        # devolveu a identidade (ex.: GUID indisponível no último quadro de combate).
        self.npc,self.target=unit if unit else (packet.npc_id,packet.token)
        # Retomada após interrupção: o saque já foi confirmado antes.
        self.phase='VERIFICAR ESFOLA' if looted else 'CADÁVER'
        self.braked=looted
        self.since=now
        self.started=now
        self.loot_base=baseline.loot_seq
        self.bag_base=baseline.bag_seq
        self.skin_base=baseline.skin_seq
        self.error_base=packet.error_seq
        self.next_action=now
        self.attempts=0
        self.stopped=False
        self.skin_confirmed=False
        self.completed=False
        self.reselect=Reselect()

    def result(self, reason, action=None, stop=False):
        self.stopped=self.stopped or stop
        return Decision(self.phase,reason,action,stop)

    def finish(self, reason):
        self.completed=True
        self.phase='CONCLUÍDO'
        return self.result(reason,stop=True)

    def skin_success(self,p):
        return p.skin_seq!=self.skin_base and p.skin_npc==self.npc and p.skin_token==self.target

    def step(self,v,p):
        now=v.timestamp
        if self.stopped: return self.result('Ciclo encerrado.',stop=True)
        if not v.valid or not v.focused or not v.geometry_ok or v.health is None or v.health<=.25:
            return self.result('Leitura/foco inválidos ou vida crítica durante a coleta.',stop=True)
        if in_combat(p,v):
            if self.phase=='CADÁVER' and now-self.since<10:
                return self.result('Aguardando sair de combate para saquear.')
            return self.result('Combate interrompeu a coleta.',stop=True)
        wait_movement = self.phase == 'CADÁVER' and not p.cap(8) and now-self.started < 15
        errors=setup_errors(p,require_skin=False,require_next=False,require_attack=False,
                            require_movement=not wait_movement)
        if errors: return self.result(errors[0],stop=True)
        if not p.free_bags: return self.result('Bolsas cheias. Libere espaço para o saque.',stop=True)
        gone_after_skin=not p.flag(1) and self.skin_success(p)
        if not gone_after_skin and (not p.cap(1|2) or p.token!=self.target or p.npc_id!=self.npc or not p.flag(4)):
            # Macro ou jogo tirou a seleção do corpo (comum logo após o saque).
            recovery=self.reselect.step(now,p,self.phase) if p.cap(1|2) else None
            if recovery is not None:
                return recovery
            return self.result('Cadáver selecionado mudou ou não pôde ser confirmado. Coleta interrompida.',stop=True)
        self.reselect.ok()
        if wait_movement:
            return self.result('Aguardando a leitura de movimento voltar após o combate para saquear.')
        if p.error_seq!=self.error_base:
            self.error_base=p.error_seq
            if p.error_kind==3:
                return self.result('O jogo informou bolsas cheias.',stop=True)
            if self.phase in ('SAQUE','ESFOLAR') and p.error_kind in (5,6):
                prefix='Saque concluído, mas' if self.phase=='ESFOLAR' else 'Coleta não confirmada:'
                return self.result(prefix+' o jogo recusou a esfola/interação por alvo, habilidade ou ferramenta.',stop=True)
            if self.phase=='ESFOLAR' and p.error_kind==4:
                self.phase='SAQUE';self.since=now;self.attempts=0;self.next_action=now+.8
                self.loot_base,self.bag_base=p.loot_seq,p.bag_seq
                return self.result('O jogo informou itens restantes no cadáver. Retomando o saque antes da esfola.')
        if now-self.started>45:
            return self.result('Tempo máximo de coleta atingido.',stop=True)
        if self.phase=='CADÁVER':
            if self.skin_success(p):
                self.skin_confirmed=True;self.phase='COURO';self.since=now
                return self.result('Esfola já confirmada no mesmo cadáver; aguardando os materiais.')
            if not self.braked:
                self.braked=True;self.since=now
                return self.result('Morte confirmada; parando antes de interagir.','back')
            if now-self.since<.5 or p.casting or p.flag(128):
                return self.result('Aguardando estabilizar o personagem.')
            self.phase='SAQUE';self.since=now
            self.next_action=now+1.25;self.attempts=0
            if p.loot_seq!=self.loot_base and not p.flag(256):
                self.phase='VERIFICAR ESFOLA'
                self.loot_base,self.bag_base=p.loot_seq,p.bag_seq
                return self.result('Saque confirmado durante a transição da morte. Conferindo a esfola.')
            return self.result('Aproximando do cadáver e abrindo o saque automático.','interact')
        if self.phase=='SAQUE':
            if self.skin_success(p):
                self.skin_confirmed=True;self.phase='COURO';self.since=now
                return self.result('Skinning confirmado; aguardando os materiais nas bolsas.')
            if p.loot_seq!=self.loot_base and not p.flag(256):
                self.loot_base,self.bag_base=p.loot_seq,p.bag_seq
                self.phase='VERIFICAR ESFOLA';self.since=now
                return self.result('Saque fechado confirmado. Conferindo profissão e cadáver.')
            if now-self.since>15:
                return self.result('Saque não confirmado. Confira Interagir com alvo, Click to Move, Saque automático e distância.',stop=True)
            if not p.flag(64|128|256) and not p.casting and now>=self.next_action and self.attempts<4:
                self.attempts+=1;self.next_action=now+1.25
                return self.result('Personagem parou junto ao cadáver; repetindo a interação para abrir o saque.','interact')
            return self.result('Aguardando aproximação e fechamento do saque.')
        if self.phase=='VERIFICAR ESFOLA':
            if self.skin_success(p):
                self.skin_confirmed=True;self.phase='COURO';self.since=now
                return self.result('Esfola confirmada durante a coleta; aguardando os materiais.')
            if p.skill<1 or not p.cap(64):
                return self.finish('Saque concluído. Skinning não está reconhecido neste Druida; a esfola foi pulada.')
            if p.known_skin==1 and p.known_rank>p.skill:
                return self.finish('Saque concluído. A habilidade atual é menor que a registrada para esse tipo; esfola pulada.')
            if p.flag(256): return self.result('Aguardando a janela de saque fechar.')
            if p.casting or p.flag(64|128):
                return self.result('Aguardando parar e terminar a conjuração antes de esfolar.')
            if now-self.since<.8: return self.result('Aguardando atualizar a informação do cadáver.')
            if p.cap(256):
                can_skin=p.flag(512)
                if not can_skin:
                    return self.finish('Saque concluído. O cadáver não está identificado como esfolável; esfola pulada.')
            elif p.known_skin==1 and 0<p.known_rank<=p.skill:
                can_skin=True
            elif now-self.since<3:
                return self.result('Aguardando a identificação Esfolável pelo addon.')
            else:
                return self.finish('Saque concluído. Esfola não identificada; atualize o addon ou confirme esse tipo com uma esfola manual.')
            self.phase='ESFOLAR';self.since=now;self.next_action=now+4
            self.skin_base=p.skin_seq
            self.loot_base,self.bag_base=p.loot_seq,p.bag_seq
            return self.result('Cadáver esfolável e Skinning reconhecidos. Iniciando a esfola.','interact')
        if self.phase=='ESFOLAR':
            if self.skin_success(p):
                self.skin_confirmed=True;self.phase='COURO';self.since=now
                return self.result('Esfola confirmada para este cadáver; aguardando os materiais.')
            if now-self.since>15:
                return self.result('Saque concluído, mas a esfola não confirmou. Confira faca, habilidade e saque completo.',stop=True)
            if not p.casting and not p.flag(64|256) and now>=self.next_action and self.attempts<2:
                self.attempts+=1;self.next_action=now+4
                return self.result('Repetindo interação após a tentativa de esfola.','interact')
            return self.result('Aguardando a conjuração de Skinning concluir.')
        if self.phase=='COURO':
            if not p.flag(256) and (p.loot_seq!=self.loot_base or p.bag_seq!=self.bag_base):
                return self.finish('Combate, saque e esfola concluídos. Materiais confirmados no evento de saque/inventário.')
            if now-self.since>8:
                return self.result('Esfola concluiu, mas o recebimento dos materiais não foi confirmado.',stop=True)
            return self.result('Aguardando recolher os materiais da esfola.')
        return self.result('Estado de coleta inválido.',stop=True)


class SelectedCyclePolicy:
    def __init__(self, settings=None, stats=None, allow_neutral=True, minimum_mana=.15, bear=False):
        from .automatic import AutoSettings
        self.settings=settings or AutoSettings()
        self.bear=bear
        self.stats=stats if stats is not None else {}
        self.allow_neutral=allow_neutral
        combat_policy = DruidBearPolicy if bear else DruidStarterPolicy
        self.caster=combat_policy(WarlockSettings(cast_interval=self.settings.cast_interval,
            minimum_mana=minimum_mana,maximum_session=self.settings.maximum_session))
        self.started=None
        self.phase='IDENTIFICAR ALVO'
        self.stable=0
        self.candidate=None
        self.target=self.npc=None
        self.corpse=None
        self.confirm_since=None
        self.bindings=None
        self.stopped=False
        self.start_mana=1
        self.low_mana=1
        self.previous_packet=None
        self.lost_target=None
        self.reselect=Reselect()
        self.follow=None
        self.last_follow=0

    def result(self,reason,action=None,stop=False):
        self.stopped=self.stopped or stop
        return Decision(self.phase,reason,action,stop)

    def step(self,v,p):
        now=v.timestamp
        previous=self.previous_packet or p
        self.previous_packet=p
        v=replace(v,combat=in_combat(p,v))
        if self.stopped: return self.result('Ciclo encerrado.',stop=True)
        if self.started is None: self.started=now
        if not v.focused or not v.geometry_ok or not v.valid or v.health is None or (not self.bear and v.mana is None):
            return self.result('Foco, geometria ou vida/mana inválidos.' if not self.bear else 'Foco, geometria ou vida inválidos.',stop=True)
        if v.health<=.25: return self.result('Vida crítica.',stop=True)
        # Identidade oculta em combate não troca o alvo: o ciclo de um alvo não
        # envia teclas de seleção antes do cadáver, então a seleção é a mesma.
        confirmed_corpse=p.cap(2) and p.flag(1) and p.flag(4) and self.target is not None and same_unit(p,self.npc,self.target)
        pending_death=self.caster.engaged and v.target_health is None
        if now-self.started>=self.settings.maximum_session and self.corpse is None and not confirmed_corpse and not pending_death:
            return self.result('Limite da sessão atingido.',stop=True)
        bindings=(p.interact_vk,p.back_vk,0 if self.bear else p.attack_spell)
        if self.bindings is not None and bindings!=self.bindings:
            return self.result('Atalhos ou magia mudaram durante o ciclo.',stop=True)
        if self.phase=='IDENTIFICAR ALVO':
            errors=setup_errors(p,require_skin=False,require_next=False,require_attack=not self.bear and not p.flag(4))
            if errors:
                # Uma transicao da API nao deve encerrar a sessao no primeiro
                # quadro, nem liberar teclas enquanto a capacidade falta.
                if errors==capability_errors(p,require_skin=False) and now-self.started<15:
                    self.stable=0
                    return Decision('AGUARDANDO ADDON',errors[0])
                self.phase='VERIFICAÇÃO BLOQUEADA'
                return self.result(errors[0],stop=True)
            if not p.free_bags: return self.result('Bolsas cheias. Libere espaço antes da luta.',stop=True)
            allowed,reason=selected_eligible(p,v,self.allow_neutral)
            if not allowed:
                self.stable=0
                return self.result(reason,stop=now-self.started>15)
            if self.candidate!=(p.npc_id,p.token):
                self.candidate=(p.npc_id,p.token);self.stable=0
            self.stable+=1
            if self.stable<5: return self.result('Confirmando alvo e leitura antes de agir.')
            self.target,self.npc=p.token,p.npc_id
            self.bindings=bindings
            self.start_mana=self.low_mana=v.mana if not self.bear else 0
            self.caster.reset(now)
            self.phase='COMBATE'
            if self.bear and not p.flag(4|32) and not v.combat:
                self.phase='APROXIMAR'
                self.follow=FollowTarget(now,self.npc,self.target)
                self.last_follow=now
                return self.result('Aproximando do alvo com Interagir com alvo.','interact')
        if self.corpse:
            decision=self.corpse.step(v,p)
            self.phase=decision.state
            self.stopped=decision.stop
            return decision
        if self.bear and self.caster.engaged and not p.flag(1) and p.cap(1) and self.lost_target is None:
            self.lost_target = LostTarget(now)
        if (self.lost_target is not None and p.cap(1) and p.flag(1)
                and not same_unit(p, self.npc, self.target) and switched_to_aggressor(p, v)):
            # Macro com /targetenemy: o alvo sumiu um quadro e voltou no próximo agressor.
            self.lost_target = None
            self.corpse, decision = BearCollection.from_switch(p, now, (self.npc, self.target), self.settings.cast_interval)
            self.phase = decision.state
            return decision
        if self.lost_target is not None:
            recovery = self.lost_target.step(now, p, self.npc, self.target)
            if recovery is not None:
                self.phase = recovery.state
                return self.result(recovery.reason, recovery.action, recovery.stop)
            self.lost_target = None
        # GUIDs indisponíveis em combate não são inspecionados/contornados. A luta
        # usa as barras; a coleta só começa quando o mesmo cadáver for confirmado.
        if p.cap(1) and p.flag(1) and (p.token!=self.target or p.npc_id!=self.npc):
            if self.bear and self.caster.engaged and switched_to_aggressor(p,v):
                self.corpse,decision=BearCollection.from_switch(p,now,(self.npc,self.target),self.settings.cast_interval)
                self.phase=decision.state
                return decision
            if self.bear:
                recovery=self.reselect.step(now,p,self.phase)
                if recovery is not None:
                    return recovery
            return self.result('O alvo selecionado mudou.',stop=True)
        if p.cap(1) and p.flag(1):
            self.reselect.ok()
        if not self.bear:
            self.low_mana=min(self.low_mana,v.mana)
        # Recalcula: no primeiro quadro o alvo acabou de ser registrado acima.
        if p.cap(2) and p.flag(1) and p.flag(4) and same_unit(p,self.npc,self.target):
            record=self.stats.setdefault(str(self.npc),{})
            record['max_cost']=max(float(record.get('max_cost',0)),max(0,self.start_mana-self.low_mana))
            record['fights']=int(record.get('fights',0))+1
            self.corpse=(BearCollection(p,now,previous,self.settings.cast_interval,first=(self.npc,self.target)) if self.bear
                         else CorpsePolicy(p,now,baseline=previous))
            decision=self.corpse.step(v,p)
            self.phase=decision.state
            return decision
        if self.phase=='APROXIMAR':
            decision=self.follow.step(now,p)
            if decision.state == 'COMBATE':
                self.phase = 'COMBATE'
                self.caster.reset(now)
            if decision.action=='interact':self.last_follow=now
            if decision.action=='back':
                self.phase='FREAR'
                self.brake_at=now
            return self.result(decision.reason,decision.action,decision.stop)
        if self.phase=='FREAR':
            if now-self.brake_at>2:
                return self.result('Não foi possível confirmar a parada antes do ataque.',stop=True)
            if p.flag(64) or now-self.brake_at<.5:
                return self.result('Aguardando parar antes de atacar.')
            self.phase='COMBATE'
            self.caster.reset(now)
        if self.caster.engaged and v.target_health is None:
            if self.confirm_since is None: self.confirm_since=now
            self.phase='CONFIRMAR MORTE'
            return self.result('Aguardando confirmar o mesmo cadáver pelo addon.',stop=now-self.confirm_since>5)
        decision=self.caster.step(v,now)
        if not decision.stop and (p.casting or p.flag(128)):
            return self.result('Aguardando a conjuração terminar antes de enviar outra tecla.')
        if (self.bear and not decision.stop and decision.state=='COMBATE'
                and can_follow(p,self.npc,self.target) and now-self.last_follow>=1
                and (p.flag(64) or now-self.caster.progress_at>=2)):
            self.last_follow=now
            if decision.action=='attack':self.caster.next_cast=now
            return self.result('Reajustando a aproximação do mesmo mob durante o combate.','interact')
        self.phase=decision.state
        self.stopped=decision.stop
        return decision
