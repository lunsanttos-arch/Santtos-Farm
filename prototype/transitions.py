"""Registro de transições de estado para diagnóstico.

Uma entrada é gravada quando o estado muda, quando a política envia uma ação
ou quando ela para. Cada entrada traz o estado anterior, quanto tempo ficou
nele, o motivo e um retrato decodificado do pacote do addon naquele quadro.
"""
from collections import deque

FLAG_NAMES = ((1, 'alvo'), (2, 'atacavel'), (4, 'morto'), (8, 'jogador'), (16, 'pet'),
              (32, 'combate'), (64, 'movendo'), (128, 'conjurando'), (256, 'loot_aberto'),
              (512, 'esfolavel'), (1024, 'me_ataca'), (2048, 'alvo_e_foco'), (4096, 'foco_vivo'),
              (8192, 'marcado_por_outro'))
CAP_NAMES = ((1, 'identidade'), (2, 'morte'), (4, 'reacao'), (8, 'movimento'), (16, 'alcance'),
             (32, 'bolsas'), (64, 'skinning'), (128, 'combate'), (256, 'tooltip_esfola'),
             (512, 'atalhos_v2'), (1024, 'marcacao'))


def names(value, table):
    return [name for bit, name in table if value & bit]


def packet_context(p, v=None):
    context = {
        'npc': p.npc_id, 'token': p.token, 'flags': names(p.flags, FLAG_NAMES),
        'sem_capacidade': [name for bit, name in CAP_NAMES if not p.caps & bit],
        'seq': {'loot': p.loot_seq, 'loot_open': p.loot_open_seq, 'bag': p.bag_seq,
                'skin': p.skin_seq, 'erro': p.error_seq},
        'erro_tipo': p.error_kind, 'skin_alvo': [p.skin_npc, p.skin_token],
        'nivel': p.player_level, 'nivel_alvo': p.target_level, 'reacao': p.reaction,
        'couro_conhecido': p.known_skin, 'bolsas_livres': p.free_bags,
    }
    if v is not None:
        context['vida'] = None if v.health is None else round(v.health, 3)
        context['vida_alvo'] = None if v.target_health is None else round(v.target_health, 3)
        context['reacao_visual'] = getattr(v, 'target_reaction', None)
    return context


class TransitionRecorder:
    """Guarda as últimas transições; opcionalmente as envia a um callback (log)."""

    def __init__(self, sink=None, keep=400):
        self.sink = sink
        self.transitions = deque(maxlen=keep)
        self.state = None
        self.reason = None
        self.since = None

    def record(self, decision, packet, visual=None):
        now = visual.timestamp if visual is not None else None
        changed = decision.state != self.state
        if not (changed or decision.action or decision.stop or getattr(decision, 'log', False)):
            self.reason = decision.reason
            return None
        entry = {
            't': None if now is None else round(now, 3),
            'de': self.state, 'para': decision.state,
            'tempo_no_anterior': None if (now is None or self.since is None or not changed) else round(now-self.since, 3),
            'motivo': decision.reason, 'acao': decision.action, 'parada': decision.stop,
            'contexto': packet_context(packet, visual),
        }
        if changed:
            self.since = now
        self.state, self.reason = decision.state, decision.reason
        self.transitions.append(entry)
        if self.sink is not None:
            self.sink(entry)
        return entry

    def tail(self, count=40):
        return list(self.transitions)[-count:]
