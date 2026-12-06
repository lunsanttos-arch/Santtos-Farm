"""Atualiza a interação nativa com a mesma unidade; não prevê coordenadas."""
from .core import Decision


def in_combat(packet, visual):
    return packet.flag(32) if packet.cap(128) else visual.combat


def same_unit(packet, npc, token):
    """Mesma unidade selecionada.

    Com a identidade disponível, compara npc/token. Com ela oculta (GUID
    indisponível em combate), a seleção só é aceita porque nenhuma tecla de
    troca de alvo foi enviada desde a última confirmação; quem chama garante isso.
    """
    if packet.cap(1):
        return (packet.npc_id, packet.token) == (npc, token)
    # Só em combate confirmado; fora dele identidade ausente é anomalia.
    return packet.cap(128) and packet.flag(32) and packet.flag(1)


def can_follow(packet,npc,token):
    movement_or_combat = packet.cap(8) or (packet.cap(128) and packet.flag(32))
    return (movement_or_combat and packet.cap(2|4) and packet.flag(1) and packet.flag(2) and packet.reaction in (1,2,3,4)
            and not packet.flag(4|8|16|128|256)
            and same_unit(packet,npc,token) and not packet.casting)


class FollowTarget:
    interval=1.0
    timeout=12.0

    def __init__(self,now,npc,token):
        self.started=self.last_refresh=now
        self.npc,self.token=npc,token
        self.refreshes=0
        self.stationary_since=None

    def step(self,now,packet):
        same_enemy = (packet.cap(2|4|128) and packet.flag(1) and packet.flag(2)
                      and packet.flag(32) and not packet.flag(4|8|16|128|256)
                      and not packet.casting and same_unit(packet, self.npc, self.token))
        if same_enemy:
            return Decision('COMBATE', 'Combate confirmado com o alvo selecionado. Iniciando a macro.')
        if now-self.started>self.timeout:
            return Decision('APROXIMAR','Aproximação não concluiu em 12 s. Confira obstáculos e Click to Move.',stop=True)
        if not can_follow(packet,self.npc,self.token):
            return Decision('APROXIMAR','Aguardando confirmar o mesmo alvo e a leitura de movimento.')
        moving=packet.flag(64)
        if moving:
            self.stationary_since=None
        elif self.stationary_since is None:
            self.stationary_since=now
        if now-self.last_refresh>=self.interval and (moving or self.refreshes==0):
            self.last_refresh=now
            self.refreshes+=1
            if not moving:self.stationary_since=now
            return Decision('APROXIMAR','Atualizando o destino de Interagir com alvo para o mesmo mob.','interact')
        if not moving and self.refreshes and now-self.stationary_since>=.5:
            return Decision('FREAR','Destino atualizado e personagem parado; estabilizando antes do ataque.','back')
        return Decision('APROXIMAR','Acompanhando o alvo; destino atualizado enquanto o personagem se move.')


class LostTarget:
    def __init__(self, now):
        self.deadline = now + 8
        self.requested = False

    def step(self, now, packet, npc, token):
        from .windows import KEYS
        state = 'RECUPERAR CADÁVER'
        if packet.flag(1):
            if packet.cap(1|2):
                if (packet.npc_id, packet.token) == (npc, token) and packet.flag(4):
                    return None
                return Decision(state, 'A seleção recuperada não é o cadáver do mesmo mob.', stop=True)
        elif (now < self.deadline and packet.cap(1|128) and not packet.flag(128|256) and not packet.casting
              and (not packet.flag(32) or (packet.cap(512) and now >= self.deadline-7))):
            if not self.requested:
                if packet.last_vk in KEYS.values() and packet.last_vk not in (0x77, packet.interact_vk, packet.next_vk, packet.back_vk):
                    self.requested = True
                    return Decision(state, 'Recuperando a seleção pelo atalho Target Last Target.', 'last')
        if now >= self.deadline:
            if packet.cap(128) and not packet.flag(32):
                return Decision(state, 'Alvo sumiu sem cadáver confirmado (evade, fase ou despawn). '
                                'Nenhum corpo para coletar.', stop=True)
            return Decision(state, 'Corpo não recuperado. Selecione o cadáver e inicie o ciclo de um alvo para saquear.', stop=True)
        return Decision(state, 'Aguardando o mesmo mob ou o cadáver. Você também pode selecioná-lo no jogo.')


class Reselect:
    """Volta ao alvo anterior quando a seleção sai dele sozinha (macro /targetenemy,
    /cleartarget ou o próprio jogo). Um Target Last Target por incidente: apertar de
    novo alternaria de volta para a seleção errada."""

    def __init__(self, wait=1.2):
        self.wait = wait
        self.used = False
        self.at = None

    @staticmethod
    def available(packet):
        from .windows import KEYS
        return (packet.last_vk in KEYS.values()
                and packet.last_vk not in (0x77, packet.interact_vk, packet.next_vk, packet.back_vk))

    def ok(self):
        """Seleção certa de novo: libera um novo incidente."""
        self.used, self.at = False, None

    def step(self, now, packet, state):
        if self.at is not None and now-self.at < self.wait:
            return Decision(state, 'Aguardando a seleção voltar ao alvo anterior.')
        if self.used or not self.available(packet) or packet.flag(256) or packet.casting:
            return None
        self.used, self.at = True, now
        return Decision(state, 'A seleção saiu do alvo (macro ou jogo); voltando com Target Last Target.', 'last')
