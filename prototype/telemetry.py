"""Protocolo visual do addon. Valores indisponíveis nunca viram permissões."""
from dataclasses import dataclass, field
from PIL import Image

MAX = 0xFFFFFF
FIELDS = ('magic version heartbeat flags caps npc_id token target_level player_level free_bags '
          'loot_seq bag_seq cast_seq last_spell skin_seq skin_npc skin_token skin_rank casting '
          'range_state reaction known_skin known_rank error_kind error_seq interact_vk next_vk '
          'last_vk back_vk skill click_to_move auto_loot attack_spell session loot_open_seq checksum').split()


@dataclass(frozen=True)
class Packet:
    heartbeat: int = 0
    flags: int = 0
    caps: int = 0
    npc_id: int = 0
    token: int = 0
    target_level: int = 0
    player_level: int = 0
    free_bags: int = 0
    loot_seq: int = 0
    bag_seq: int = 0
    cast_seq: int = 0
    last_spell: int = 0
    skin_seq: int = 0
    skin_npc: int = 0
    skin_token: int = 0
    skin_rank: int = 0
    casting: int = 0
    range_state: int = 0
    reaction: int = 0
    known_skin: int = 0
    known_rank: int = 0
    error_kind: int = 0
    error_seq: int = 0
    interact_vk: int = 0
    next_vk: int = 0
    last_vk: int = 0
    back_vk: int = 0
    skill: int = 0
    click_to_move: int = 0
    auto_loot: int = 0
    attack_spell: int = 0
    session: int = 0
    loot_open_seq: int = 0

    focus_set_vk: int = 0
    focus_get_vk: int = 0
    corpse_vk: int = 0          # 0.7.20: macro STFCorpo (/targetexact no nome do corpo pendente)
    corpse_pending: int = 0     # corpos mortos pelo Druida ainda sem coleta, segundo o addon
    soft_interact: int = 0      # 0.7.24: o jogo destaca algo para a Tecla de interação (ex.: caixa de correio)
    soft_mail: int = 0          # o destaque tem nome de caixa de correio
    soft_api: int = 0           # o addon informa o destaque (0.7.24+)
    in_form: int = 0            # 0.7.27: em forma animal (só informativo)
    mana: int = 0               # 0.7.31: mana em % + 1 (0 = o addon não informou)
    corpse_near: int = 0        # reservado (o jogo bloqueia medir distância do alvo)
    corpse_scan: int = 0        # 0.7.32: o macro STFCorpo sabe procurar corpos pelo nome
    health: int = 0             # 0.7.33: vida do personagem em % + 1 (0 = o addon não informou)
    protocol: int = field(default=1, compare=False)
    strip_box: tuple = field(default=(), compare=False)

    def flag(self, bit):
        return bool(self.flags & bit)

    def cap(self, bits):
        return self.caps & bits == bits

    @property
    def health_pct(self):
        return None if not self.health else min(self.health-1, 100)/100

    @property
    def mana_pct(self):
        return None if not self.mana else min(self.mana-1, 100)/100


def _make_packet(values, box):
    fields = dict(zip(FIELDS[2:-1], values[2:-1]))
    if fields['caps'] & 512:
        bindings = fields['back_vk']
        fields.update(back_vk=bindings & 255, focus_set_vk=(bindings >> 8) & 255, focus_get_vk=bindings >> 16)
    # 0.7.20: o campo do Target Last Target também leva o atalho do macro de corpos.
    last = fields['last_vk']
    fields.update(last_vk=last & 255, corpse_vk=(last >> 8) & 255, corpse_pending=(last >> 16) & 15,
                  soft_interact=(last >> 20) & 1, soft_mail=(last >> 21) & 1, soft_api=(last >> 22) & 1, in_form=(last >> 23) & 1)
    # 0.7.31: o campo do saque automático também leva a mana (% + 1) nos bits 8 a 15.
    loot = fields['auto_loot']
    fields.update(auto_loot=loot & 255, mana=(loot >> 8) & 255, corpse_near=(loot >> 16) & 1,
                  corpse_scan=(loot >> 17) & 1)
    # 0.7.33: o campo do clique para mover também leva a vida do personagem (% + 1) nos bits 8 a 15.
    ctm = fields['click_to_move']
    fields.update(click_to_move=ctm & 255, health=(ctm >> 8) & 255)
    packet = Packet(**fields, protocol=values[1], strip_box=tuple(box))
    for name in ('heartbeat','loot_seq','bag_seq','cast_seq','skin_seq','error_seq','loot_open_seq'):
        if not 0 <= getattr(packet,name) <= 65535:
            raise ValueError('Contador inválido na faixa. Nenhum comando liberado.')
    if (packet.flags>(16383 if packet.cap(512) else 1023) or packet.caps>2047 or packet.range_state>2 or packet.reaction>8
            or packet.known_skin>1 or packet.casting>1 or packet.click_to_move>1 or packet.auto_loot>1
            or packet.mana>101 or packet.health>101 or packet.error_kind>7 or packet.corpse_pending>15 or packet.target_level>255 or packet.player_level>255):
        raise ValueError('Estado inválido na faixa. Nenhum comando liberado.')
    return packet


def read_packet(frame: Image.Image, box=None):
    from .strip import decode_v2, validate_box, StripError
    image = frame.convert('RGB')
    # Se a seleção antiga tinha uma linha, infere a altura da faixa nova.
    selected = box if box is not None else (0,0,216,18)
    validate_box(image,selected)
    left,top,right,bottom = selected
    inferred = (left,top,right,top+(right-left)/12)
    attempts = [selected]
    if inferred != tuple(selected) and inferred[3]<=image.height:
        attempts.insert(0,inferred)
    errors = []
    for candidate in attempts:
        try:
            return _make_packet(decode_v2(image,candidate),candidate)
        except ValueError as exc:
            errors.append(str(exc))
    # Compatibilidade com addon anterior, sem aprovar dados cujo checksum falhou.
    legacy_box = selected if box is not None else (0,0,216,6)
    if legacy_box[2]-legacy_box[0]>=144:
        left,top,right,bottom=legacy_box
        values=[]
        for index in range(36):
            x = min(int(right)-1,int(left+(index+.5)*(right-left)/36))
            y = int((top+bottom)/2)
            r,g,b=image.getpixel((x,y))
            values.append((r<<16)|(g<<8)|b)
        if values[:2] == [0x535446,1]:
            if sum(v*(i+1) for i,v in enumerate(values[:-1]))%MAX != values[-1]:
                raise ValueError('Faixa antiga detectada com dados alterados. Em Preparar, atualize o addon para 0.6.1 e reinicie o WoW.')
            return _make_packet(values,legacy_box)
    if any('conferência' in error or 'paleta' in error for error in errors):
        raise StripError(next(error for error in errors if 'conferência' in error or 'paleta' in error))
    raise StripError('Faixa do addon não localizada. Atualize o addon em Preparar, reinicie o WoW e confira as três linhas no canto superior esquerdo.')


class TelemetryReader:
    def __init__(self, configured_box=None):
        self.configured_box = configured_box
        self.box = None
        self.last_search = None
        self.protocol = None

    def read(self, frame, now=None):
        import time
        from .strip import locate_v2
        now = time.monotonic() if now is None else now
        boxes = [self.box,self.configured_box,None]
        seen=set()
        error=None
        for box in boxes:
            key=tuple(box) if box else None
            if key in seen: continue
            seen.add(key)
            try:
                packet=read_packet(frame,box)
                self.box, self.protocol = packet.strip_box, packet.protocol
                return packet
            except (ValueError,IndexError,TypeError) as exc:
                # Prefere a mensagem específica de uma faixa antiga encontrada.
                if error is None or 'antiga detectada' in str(exc): error=exc
        # Busca a faixa de novo a cada 0,25 s: um quadro de transição não pode travar a leitura.
        if self.last_search is None or now-self.last_search>=.25:
            self.last_search=now
            found=locate_v2(frame.convert('RGB'))
            if found:
                values,box=found
                packet=_make_packet(values,box)
                self.box,self.protocol=box,2
                return packet
        raise ValueError(str(error))


class PacketWatch:
    def __init__(self, limit=3.0):
        # 3 s: o WoW pode engasgar ao carregar terreno; 1,2 s parava sessões boas.
        self.limit = limit
        self.session = None
        self.heartbeat = None
        self.changed = None

    def stale(self, now):
        return 0.0 if self.changed is None else now-self.changed

    def check(self, packet, now):
        if self.session is not None and self.session != packet.session:
            raise ValueError('Addon recarregado durante a sessão. Reinicie o teste.')
        self.session = packet.session
        if packet.heartbeat != self.heartbeat:
            self.heartbeat, self.changed = packet.heartbeat, now
        if self.changed is not None and now-self.changed > self.limit:
            raise ValueError('A leitura do addon congelou.')


def unavailable_capabilities(packet, *, require_skin=True, require_movement=True):
    capabilities = [(32,'bolsas'),(128,'combate')]
    if require_movement: capabilities.insert(0,(8,'movimento'))
    if require_skin: capabilities.append((64,'Skinning'))
    return [name for bit,name in capabilities if not packet.cap(bit)]


def capability_errors(packet, *, require_skin=True, require_movement=True):
    tips={
        'movimento':'Movimento não confirmado pelo addon. Atualize o addon; ande um passo, pare e verifique novamente.',
        'bolsas':'Leitura das bolsas indisponível ao addon. Aguarde o inventário carregar e verifique novamente.',
        'combate':'Estado de combate indisponível ao addon. Atualize o addon e aguarde sair de combate.',
        'Skinning':'Habilidade de Skinning indisponível ao addon. Confira a profissão neste personagem.',
    }
    return [tips[name] for name in unavailable_capabilities(packet,require_skin=require_skin,require_movement=require_movement)]


def setup_errors(packet, *, require_skin=True, require_next=True, require_attack=True, require_movement=True):
    from .windows import KEYS
    valid = set(KEYS.values()) - {0x77}
    errors = []
    bindings=[('Interagir com alvo',packet.interact_vk),('Andar para trás',packet.back_vk)]
    if require_next: bindings.append(('Próximo inimigo',packet.next_vk))
    for name,value in bindings:
        if value not in valid:
            errors.append(f'Vincule {name} a uma tecla simples no WoW (F8 reservado).')
    if len({value for _,value in bindings})!=len(bindings):
        errors.append('As ações precisam de teclas diferentes.')
    if not packet.click_to_move:
        errors.append('Ative Mover ao clicar / Click to Move no WoW.')
    if not packet.auto_loot:
        errors.append('Ative Saque automático no WoW.')
    errors.extend(capability_errors(packet,require_skin=require_skin,require_movement=require_movement))
    if require_skin and packet.skill < 1:
        errors.append('Aprenda Skinning e mantenha a faca necessária na bolsa.')
    if require_attack and not packet.attack_spell:
        errors.append('Coloque uma magia ofensiva no slot 1 (ou configure /stf slot N).')
    return errors
