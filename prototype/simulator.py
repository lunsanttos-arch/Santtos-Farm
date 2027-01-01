"""Simulador local e determinístico do mundo visto pelo addon.

Gera os mesmos Packet/Observation que o app lê da faixa e reage às ações
('interact', 'attack', 'next', 'last', 'set_focus', 'get_focus', 'back') como
o cliente reagiria às teclas. Não usa Windows, tela nem o cliente do jogo.

Modelo simplificado (unidades em jardas e segundos):
- Interagir com alvo vivo: Click to Move persegue a posição ATUAL do mob e
  inicia autoataque ao chegar ao alcance corpo a corpo.
- Interagir com cadáver: anda até ele; sem saque abre/fecha o loot automático;
  já saqueado e esfolável inicia Skinning (conjuração).
- Mobs podem patrulhar, fugir com vida baixa, puxar vizinhos (social) e
  perseguir o jogador quando em combate.
- O fim do combate pode atrasar (como PLAYER_REGEN_ENABLED).
"""
from dataclasses import dataclass, field, replace
import json
import math

from .core import Observation
from .telemetry import Packet

MELEE = 5.0
INTERACT = 5.0
TAB_RANGE = 40.0


@dataclass
class Mob:
    token: int
    npc_id: int = 3124
    pos: tuple = (10.0, 0.0)
    hp: float = 3.0
    max_hp: float = 3.0
    level: int = 3
    reaction: int = 2
    speed: float = 2.5
    chase_speed: float = 6.0
    patrol: tuple = ()           # waypoints; percorridos em loop quando sem aggro
    flee_below: float = 0.0      # fração de vida que dispara fuga (0 = nunca)
    flee_time: float = 3.0
    social: tuple = ()           # tokens puxados junto quando este entra em combate
    skinnable: bool = True
    aggro: bool = False
    looted: bool = False
    skinned: bool = False
    despawned: bool = False
    fled_until: float = -1.0
    patrol_index: int = 0
    damage_per_s: float = 0.01
    classification: int = 0      # 1 = elite
    creature: int = 1            # 1 fera, 2 humanoide, 3 outro
    aggro_at: float = -1.0       # entra em combate sozinho nesse instante (add tardio)
    evade_at: float = -1.0       # some do alcance/seleção nesse instante (evade/fase)
    tapped: bool = False         # marcado por outro jogador (nome cinza)
    visual_blocked: bool = False # a leitura de cor na tela falha para este mob
    friendly: bool = False       # NPC amigável (vendedor/banqueiro): sem Tab, sem ataque
    service: str = 'vendor'      # 'vendor' ou 'bank' quando friendly

    @property
    def alive(self):
        return self.hp > 0


@dataclass
class SimConfig:
    combat_end_delay: float = 0.4
    secret_movement_in_combat: bool = True
    known_npcs: tuple = (3124,)
    tap_api: bool = False        # addon 0.7.7+: informa mob marcado por outro jogador
    tab_order: tuple = ()        # força a ordem de Tab (tokens); vazio = mais próximo
    focus_keys: bool = True
    last_key: bool = True
    corpse_key: bool = False     # addon 0.7.20: macro STFCorpo (/targetexact nome do corpo pendente)
    mana: float = None            # addon 0.7.31: mana do Druida (0 a 1); None = não informada
    hide_health: bool = False     # a barra de vida na tela fica ilegível (brilho de combate, algo por cima)
    addon_health: bool = False    # addon 0.7.33: informa a vida do personagem na faixa
    face_check: bool = False      # 01/01: ataque só acerta quem está na frente (senão "facing" erro 2)
    interact_faces: bool = True   # Interagir vira para o alvo (False: tecla presa no destaque de um cadáver)
    walls: tuple = ()             # 31/12: paredes ((x1, y1), (x2, y2)): andar com W não atravessa (caverna)
    soft_corpse: bool = False     # addon 0.7.36: Tecla de interação destaca corpo morto a até ~5 m
    name_scan: bool = True        # /targetexact pelo nome acha o corpo (False: sempre acha um vivo antes)
    corpse_scan: bool = False     # addon 0.7.32: STFCorpo procura corpos pelo nome (com /cleartarget [nodead])
    auto_attack_dps: float = 0.4
    macro_damage: float = 1.0
    player_speed: float = 7.0
    skin_cast: float = 1.5
    loot_window: float = 0.25
    free_bags: int = 10
    secret_identity_in_combat: bool = False
    # ---- rota (0.7.0)
    tab_cone: float = None        # radianos; Tab só pega alvos à frente (None = qualquer direção)
    raw_axis_mode: int = 0        # como o "cliente" informa a posição (testa a calibração)
    turn_rate: float = math.pi
    natural_regen: float = 0.01   # vida/s fora de combate
    food_regen: float = 0.10      # vida/s comendo
    potion_heal: float = 0.35
    heal_amount: float = 0.5
    heal_cast: float = 2.5
    map_id: int = 1411
    has_food: bool = True
    # ---- vendedor (0.7.8)
    vendor_api: bool = False      # addon informa janela do vendedor e tecla do macro
    vendor_key: bool = True       # /stf vendedor já criou o atalho
    auto_sell: bool = True
    sell_blocked: bool = False    # o WoW bloqueia a venda pelo addon
    junk_per_loot: int = 0        # espaços ocupados por lixo a cada saque
    leather_per_skin: int = 0     # espaços ocupados por couro a cada esfola
    sell_time: float = 1.0
    bank_full: bool = False
    sells_nothing: bool = False   # o addon não consegue vender (cliente sem a API)
    craft_api: bool = False       # addon 0.7.12 com Couraria e /stf couro feito
    form_api: bool = False        # addon 0.7.30: sai da forma animal para fabricar e volta a ela
    mail_api: bool = False        # addon 0.7.13 com /stf correio Nome feito
    mail_error: bool = False      # nome errado: o envio falha
    soft_api: bool = False        # addon 0.7.24: informa o destaque da Tecla de interação
    mail_close_between: bool = False  # addon 0.7.26: fecha e reabre a caixa a cada lote
    scraps: int = 0               # espaços ocupados por Ruined Leather Scraps (3 viram 1)


class World:
    def __init__(self, mobs, config=None, target=None):
        self.mobs = {m.token: m for m in mobs}
        self.cfg = config or SimConfig()
        self.now = 0.0
        self.pos = (0.0, 0.0)
        self.hp = 1.0
        self.target = target if target is not None else (mobs[0].token if mobs else 0)
        self.last_target = 0
        self.focus = 0
        self.corpse_turn = 0         # rodízio de nomes do macro STFCorpo
        self.follow = 0              # token perseguido pelo Click to Move
        self.auto_attack = False
        self.moving = False
        self.combat = False
        self.combat_cleared_at = None
        self.casting_until = None
        self.loot_open_until = None
        self.pending_loot_kind = None
        self.heartbeat = 0
        self.loot_seq = self.loot_open_seq = self.bag_seq = 0
        self.skin_seq = self.skin_npc = self.skin_token = 0
        self.error_seq = self.error_kind = 0
        self.known = set(self.cfg.known_npcs)
        self.events = []
        self.facing = 0.0
        self.forward = False
        self.dead = False
        self.eating = False
        self.heal_at = None
        self.potions = 0
        self.distance_walked = 0.0
        self.bags = self.cfg.free_bags
        self.junk = 0
        self.merchant_open = False
        self.sell_done_at = None
        self.sold = False
        self.vendor_seq = 0
        self.sales = 0
        self.sold_items = 0
        self.leather = 0
        self.bank_open = False
        self.scraps = self.cfg.scraps
        self.craft_open = False
        self.in_form = True
        self.craft_at = None
        self.crafted = False
        self.craft_seq = 0
        self.mail_open = False
        self.soft_on = False          # SoftTargetInteract = 3 (ligado pelo macro do correio)
        self.mail_send_at = None
        self.mail_done = False
        self.mail_failed = False
        self.mail_seq = 0
        self.mailed = 0
        self.deposit_at = None
        self.deposited = False
        self.bank_seq = 0
        self.deposits = 0

    # ----------------------------------------------------------- utilidades
    def log(self, kind, **data):
        self.events.append({'t': round(self.now, 2), 'event': kind, **data})

    def mob(self, token):
        m = self.mobs.get(token)
        return None if m is None or m.despawned else m

    def facing_ok(self, t):
        if not self.cfg.face_check:
            return True
        bearing = math.atan2(t.pos[1]-self.pos[1], t.pos[0]-self.pos[0])
        return abs((bearing-self.facing+math.pi) % (2*math.pi)-math.pi) <= math.pi/2

    @staticmethod
    def crosses(a, b, wall):
        (x1, y1), (x2, y2) = wall
        def side(px, py, qx, qy, rx, ry):
            return (qx-px)*(ry-py)-(qy-py)*(rx-px)
        d1 = side(x1, y1, x2, y2, *a); d2 = side(x1, y1, x2, y2, *b)
        d3 = side(a[0], a[1], b[0], b[1], x1, y1); d4 = side(a[0], a[1], b[0], b[1], x2, y2)
        return d1*d2 < 0 and d3*d4 < 0

    def dist(self, a, b):
        return math.hypot(a[0]-b[0], a[1]-b[1])

    def step_towards(self, src, dst, speed, dt, stop_at=0.0):
        d = self.dist(src, dst)
        if d <= stop_at:
            return src, False
        travel = min(speed*dt, d-stop_at)
        return (src[0]+(dst[0]-src[0])*travel/d, src[1]+(dst[1]-src[1])*travel/d), travel > 1e-6

    def error(self, kind):
        self.error_seq = (self.error_seq+1) % 65536
        self.error_kind = kind

    def set_target(self, token):
        if token != self.target:
            self.last_target = self.target
            self.target = token
            self.auto_attack = False

    def aggro(self, m):
        if not m.alive or m.aggro:
            return
        m.aggro = True
        self.log('aggro', token=m.token)
        for other in m.social:
            o = self.mob(other)
            if o:
                self.aggro(o)

    # ------------------------------------------------------------ teclas
    def apply(self, action):
        if not action:
            return
        self.log('action', action=action, target=self.target)
        if self.dead:
            return
        if action == 'fwd_down':
            self.forward, self.follow, self.eating = True, 0, False
            if self.casting_until is not None and self.heal_at is None:
                self.casting_until = None
            return
        if action == 'fwd_up':
            self.forward = False
            return
        if action.startswith('turn_left:') or action.startswith('turn_right:'):
            seconds = float(action.split(':')[1])
            sign = 1 if action.startswith('turn_left') else -1
            self.facing = (self.facing+sign*self.cfg.turn_rate*seconds) % (2*math.pi)
            self.eating = False
            return
        if action == 'jump':
            return
        if action == 'potion':
            self.potions += 1
            self.hp = min(1.0, self.hp+self.cfg.potion_heal)
            return
        if action == 'heal':
            if not self.combat and self.casting_until is None:
                self.casting_until = self.now+self.cfg.heal_cast
                self.heal_at = self.casting_until
            return
        if action == 'food':
            if not self.combat and self.cfg.has_food:
                self.eating = True
            return
        t = self.mob(self.target)
        if action == 'interact':
            if self.casting_until is not None or self.loot_open_until is not None:
                return
            if t is None:
                # Tecla de interação sem alvo: abre a caixa de correio na frente, se houver
                box = self.soft_box()
                if self.cfg.mail_api and box:
                    self.mail_open, self.mail_done, self.mail_failed = True, False, False
                    self.log('mail_open')
                    return
                self.error(7)
                return
            if not t.alive and t.tapped and not t.looted:
                self.error(4)             # "Você não tem permissão para saquear esse corpo."
                return
            self.follow = t.token
            if t.alive and not t.friendly:
                self.auto_attack = True
        elif action == 'mail' and self.cfg.mail_api:
            if not self.mail_open:
                self.target = 0           # macro fechado: liga a Tecla de interação e /cleartarget
                self.soft_on = True
            elif self.mail_send_at is None and not self.mail_done:
                if self.cfg.mail_error:
                    self.mail_failed = True
                    self.mail_seq = (self.mail_seq+1) % 256
                else:
                    self.mail_send_at = self.now+.5
        elif action == 'craft' and self.cfg.craft_api:
            if self.cfg.form_api and not self.in_form and self.crafted:
                self.in_form = True               # macro "/cast Forma de Felino"
            elif not self.craft_open:
                self.craft_open, self.crafted = True, False
            elif self.craft_at is None:
                if self.cfg.form_api:
                    self.in_form = False          # "/cancelform" antes de fabricar
                self.craft_at = self.now+1.0+.5*(self.scraps//3)
        elif action in ('vendor', 'bank'):
            near = [m for m in self.mobs.values() if m.friendly and m.service == action and not m.despawned
                    and self.dist(self.pos, m.pos) <= TAB_RANGE]
            if self.cfg.vendor_key and near:
                self.set_target(min(near, key=lambda m: self.dist(self.pos, m.pos)).token)
        elif action == 'attack':
            if t is None or not t.alive or t.friendly:
                return
            if self.dist(self.pos, t.pos) > MELEE:
                self.error(1)
                return
            if not self.facing_ok(t):
                self.error(2)                 # "Você está de costas para o alvo"
                return
            self.auto_attack = True
            self.aggro(t)
            self.damage(t, self.cfg.macro_damage)
        elif action == 'back':
            self.follow = 0
            self.moving = False
        elif action == 'next':
            self.tab()
        elif action == 'last':
            if self.cfg.last_key:
                self.set_target(self.last_target if self.mob(self.last_target) else 0)
        elif action == 'set_focus':
            if self.cfg.focus_keys:
                self.focus = self.target
        elif action == 'get_focus':
            if self.cfg.focus_keys and self.mob(self.focus):
                self.set_target(self.focus)
        elif action == 'corpse' and self.cfg.corpse_key:
            self.corpse_macro()

    def soft_box(self, cone=None):
        # Caixa de correio que a Tecla de interação alcança (perto e à frente).
        if self.cfg.soft_api and not self.soft_on:
            return []
        limit = cone if cone is not None else self.cfg.tab_cone
        out = []
        for m in self.mobs.values():
            if not (m.friendly and m.service == 'mail' and self.dist(self.pos, m.pos) <= 10):
                continue
            if limit is not None:
                bearing = math.atan2(m.pos[1]-self.pos[1], m.pos[0]-self.pos[0])
                if abs((bearing-self.facing+math.pi) % (2*math.pi)-math.pi) > limit:
                    continue
            out.append(m)
        return out

    def pending_corpses(self):
        # O addon lista quem o Druida matou e ainda não foi esfolado (corpo esfolado some).
        return [m for m in self.mobs.values() if not m.alive and not m.despawned and not m.friendly
                and not (m.looted and (m.skinned or not m.skinnable))]

    SOFT_RANGE = 5.0

    def soft_corpse(self):
        """Corpo morto que a Tecla de interação destaca (perto); ela fica ligada só na patrulha:
        fora de combate e sem alvo vivo selecionado."""
        t = self.mob(self.target)
        if not (self.cfg.soft_corpse and self.cfg.corpse_scan) or (t and t.alive) or self.combat or not self.moving:
            return None
        near = [m for m in self.pending_corpses() if self.dist(self.pos, m.pos) <= self.SOFT_RANGE]
        return min(near, key=lambda m: self.dist(self.pos, m.pos)) if near else None

    def corpse_macro(self):
        soft = self.soft_corpse()
        if soft:                          # /target [@softinteract,dead] softinteract
            self.set_target(soft.token)
            return
        if self.cfg.corpse_scan and not self.cfg.name_scan:
            return
        names = sorted({m.npc_id for m in self.pending_corpses()})
        if not names:
            return
        name = names[self.corpse_turn % len(names)]
        # /targetexact: a unidade mais próxima com esse nome, viva ou morta.
        same = [m for m in self.mobs.values() if m.npc_id == name and not m.despawned
                and self.dist(self.pos, m.pos) <= TAB_RANGE]
        if same:
            self.set_target(min(same, key=lambda m: (self.dist(self.pos, m.pos), m.token)).token)
        t = self.mob(self.target)
        if self.cfg.corpse_scan and t and t.alive:
            self.target = 0               # /cleartarget [nodead]
        if not (t and t in self.pending_corpses()):
            self.corpse_turn += 1         # /run SanTTosFarm_Corpse(): tenta o próximo nome

    def in_front(self, m):
        if self.cfg.tab_cone is None:
            return True
        bearing = math.atan2(m.pos[1]-self.pos[1], m.pos[0]-self.pos[0])
        d = (bearing-self.facing+math.pi) % (2*math.pi)-math.pi
        return abs(d) <= self.cfg.tab_cone

    def tab(self):
        alive = [m for m in self.mobs.values() if not m.despawned and m.alive and not m.friendly
                 and self.dist(self.pos, m.pos) <= TAB_RANGE and self.in_front(m)]
        if self.cfg.tab_order:
            order = [self.mobs[k] for k in self.cfg.tab_order if self.mob(k) and self.mobs[k] in alive]
        else:
            order = sorted(alive, key=lambda m: (self.dist(self.pos, m.pos), m.token))
        if not order:
            return
        tokens = [m.token for m in order]
        index = (tokens.index(self.target)+1) % len(tokens) if self.target in tokens else 0
        self.set_target(tokens[index])

    def damage(self, m, amount):
        if not m.alive:
            return
        m.hp = max(0.0, m.hp-amount)
        if m.flee_below and m.alive and m.hp/m.max_hp <= m.flee_below and m.fled_until < 0:
            m.fled_until = self.now+m.flee_time
            self.log('flee', token=m.token)
        if not m.alive:
            m.aggro = False
            self.auto_attack = False if self.target == m.token else self.auto_attack
            self.log('death', token=m.token)

    # ------------------------------------------------------------- tempo
    def tick(self, dt):
        self.now += dt
        self.heartbeat = (self.heartbeat+1) % 65536
        # Mobs
        for m in self.mobs.values():
            if m.despawned or not m.alive:
                continue
            if 0 <= m.aggro_at <= self.now and not m.aggro:
                m.aggro_at = -1.0
                self.aggro(m)
            if 0 <= m.evade_at <= self.now:
                m.evade_at = -1.0
                m.despawned = True
                m.aggro = False
                if self.target == m.token:
                    self.target = 0
                self.log('evade', token=m.token)
                continue
            if m.fled_until >= 0 and self.now < m.fled_until:
                away = (m.pos[0]+(m.pos[0]-self.pos[0]), m.pos[1]+(m.pos[1]-self.pos[1]))
                m.pos, _ = self.step_towards(m.pos, away, 4.0, dt)
            elif m.aggro:
                if self.dist(m.pos, self.pos) > 45:
                    m.aggro = False          # desiste da perseguição (leash)
                    self.log('leash', token=m.token)
                    continue
                m.pos, _ = self.step_towards(m.pos, self.pos, m.chase_speed, dt, stop_at=MELEE*0.6)
                if self.dist(m.pos, self.pos) <= MELEE:
                    self.hp = max(0.0, self.hp-m.damage_per_s*dt)
            elif m.patrol:
                goal = m.patrol[m.patrol_index % len(m.patrol)]
                m.pos, moved = self.step_towards(m.pos, goal, m.speed, dt)
                if not moved:
                    m.patrol_index += 1
        if self.dead:
            return
        # Jogador: W segurado anda na direção atual
        self.moving = False
        if self.forward and self.casting_until is None:
            step = self.cfg.player_speed*dt
            new = (self.pos[0]+math.cos(self.facing)*step, self.pos[1]+math.sin(self.facing)*step)
            if any(self.crosses(self.pos, new, w) for w in self.cfg.walls):
                self.wall_hits = getattr(self, 'wall_hits', 0)+1     # bateu na parede: fica parado
            else:
                self.pos = new
                self.moving = True
                self.distance_walked += step
        # Click to Move segue a posição atual do alvo seguido
        f = self.mob(self.follow)
        if f is not None and self.casting_until is None:
            reach = MELEE*0.8 if f.alive else INTERACT*0.8
            before = self.pos
            self.pos, self.moving = self.step_towards(self.pos, f.pos, self.cfg.player_speed, dt, stop_at=reach)
            if self.moving:
                self.facing = math.atan2(self.pos[1]-before[1], self.pos[0]-before[0]) % (2*math.pi)
            if not self.moving:
                if self.cfg.interact_faces and f.alive:
                    self.facing = math.atan2(f.pos[1]-self.pos[1], f.pos[0]-self.pos[0]) % (2*math.pi)
                self.follow = 0
                if f.friendly and f.service == 'bank':
                    self.bank_open, self.deposited = True, False
                    self.deposit_at = self.now+self.cfg.sell_time
                    self.log('bank_open')
                elif f.friendly:
                    self.merchant_open, self.sold, self.sold_items = True, False, 0
                    if self.cfg.auto_sell and not self.cfg.sell_blocked:
                        self.sell_done_at = self.now+self.cfg.sell_time
                    self.log('merchant_open')
                elif f.alive:
                    self.aggro(f)
                else:
                    self.corpse_interact(f)
        if self.mail_open:
            box = [m for m in self.mobs.values() if m.friendly and m.service == 'mail' and self.dist(self.pos, m.pos) <= 12]
            if not box:
                self.mail_open, self.mail_send_at = False, None
            elif self.mail_send_at is not None and self.now >= self.mail_send_at:
                batch = min(12, self.leather)
                self.leather -= batch
                self.bags += batch
                self.mailed += batch
                self.mail_send_at = None
                self.mail_seq = (self.mail_seq+1) % 256
                if self.leather == 0:
                    self.mail_done, self.mail_open = True, False
                    self.log('mailed', items=self.mailed)
                elif self.cfg.mail_close_between:
                    self.mail_open = False      # addon 0.7.26: fecha a caixa entre um lote e outro
                    self.soft_on = False
                    self.log('mail_batch', items=batch)
        if self.craft_at is not None and self.now >= self.craft_at:
            freed = self.scraps-self.scraps//3
            self.bags += freed
            self.scraps = 0
            self.craft_at, self.crafted, self.craft_open = None, True, False
            self.craft_seq = (self.craft_seq+1) % 256
            self.log('crafted', freed=freed)
        # Banco: guarda o couro; afastar-se fecha
        if self.bank_open:
            banker = self.mob(self.target)
            if banker is None or not banker.friendly or self.dist(self.pos, banker.pos) > 8:
                self.bank_open, self.deposit_at = False, None
            elif self.deposit_at is not None and self.now >= self.deposit_at:
                if not self.cfg.bank_full:
                    self.bags += self.leather
                    self.leather = 0
                self.deposit_at = None
                self.deposited = True
                self.deposits += 1
                self.bank_seq = (self.bank_seq+1) % 8
                self.log('deposited')
        # Vendedor: vende o lixo; afastar-se fecha a janela
        if self.merchant_open:
            shop = self.mob(self.target) if self.mob(self.target) and self.mob(self.target).friendly else None
            if shop is None or self.dist(self.pos, shop.pos) > 8:
                self.merchant_open, self.sell_done_at = False, None
            elif self.sell_done_at is not None and self.now >= self.sell_done_at:
                self.sold_items = 0 if self.cfg.sells_nothing else self.junk
                if not self.cfg.sells_nothing:
                    self.bags += self.junk
                    self.junk = 0
                self.sell_done_at = None
                self.sold = True
                self.sales += 1
                self.vendor_seq = (self.vendor_seq+1) % 256
                self.bag_seq = (self.bag_seq+1) % 65536
                self.log('sold')
        # Autoataque
        t = self.mob(self.target)
        if (self.auto_attack and t is not None and t.alive and self.dist(self.pos, t.pos) <= MELEE
                and self.facing_ok(t)):
            self.aggro(t)
            self.damage(t, self.cfg.auto_attack_dps*dt)
        # Cura (conjuração)
        if self.heal_at is not None and self.now >= self.heal_at:
            self.heal_at = None
            self.casting_until = None
            self.hp = min(1.0, self.hp+self.cfg.heal_amount)
        # Regeneração e comida
        if not self.combat:
            regen = self.cfg.food_regen if self.eating and not self.moving else self.cfg.natural_regen
            self.hp = min(1.0, self.hp+regen*dt)
            if self.hp >= 1.0:
                self.eating = False
        else:
            self.eating = False
        if self.hp <= 0:
            self.dead = True
            self.forward = False
            self.log('player_death')
            return
        # Conjuração de Skinning
        if self.casting_until is not None and self.heal_at is None and self.now >= self.casting_until:
            self.casting_until = None
            c = self.mob(self.pending_skin)
            if c is not None:
                c.skinned = True
                self.skin_seq = (self.skin_seq+1) % 65536
                self.skin_npc, self.skin_token = c.npc_id, c.token
                self.known.add(c.npc_id)
                self.log('skinned', token=c.token)
                self.open_loot('skin', c)
        # Janela de saque automático
        if self.loot_open_until is not None and self.now >= self.loot_open_until:
            self.loot_open_until = None
            self.loot_seq = (self.loot_seq+1) % 65536
            self.bag_seq = (self.bag_seq+1) % 65536
            c = self.mob(self.loot_corpse)
            if self.pending_loot_kind == 'body' and c is not None:
                c.looted = True
                use = min(self.bags, self.cfg.junk_per_loot)
                self.bags -= use
                self.junk += use
                self.log('looted', token=c.token)
            elif self.pending_loot_kind == 'skin' and c is not None:
                use = min(self.bags, self.cfg.leather_per_skin)
                self.bags -= use
                self.leather += use
                c.despawned = True       # corpo esfolado some
                if self.target == c.token:
                    self.target = 0
                if self.focus == c.token:
                    self.focus = 0
            self.pending_loot_kind = None
        # Combate
        aggro = any(m.aggro and m.alive and not m.despawned for m in self.mobs.values())
        if aggro:
            self.combat, self.combat_cleared_at = True, None
        elif self.combat:
            if self.combat_cleared_at is None:
                self.combat_cleared_at = self.now
            if self.now-self.combat_cleared_at >= self.cfg.combat_end_delay:
                self.combat = False
                self.log('combat_end')

    def corpse_interact(self, c):
        if self.dist(self.pos, c.pos) > INTERACT:
            self.error(1)
            return
        if not c.looted:
            self.open_loot('body', c)
        elif c.skinnable and not c.skinned:
            self.casting_until = self.now+self.cfg.skin_cast
            self.pending_skin = c.token
        elif not c.skinnable:
            self.error(5)

    def open_loot(self, kind, c):
        self.loot_open_until = self.now+self.cfg.loot_window
        self.loot_open_seq = (self.loot_open_seq+1) % 65536
        self.pending_loot_kind = kind
        self.loot_corpse = c.token

    # --------------------------------------------------------- leituras
    def packet(self):
        t = self.mob(self.target)
        flags, caps = 0, 1 | 2 | 4 | 32 | 64 | 128 | 512
        if t is not None:
            flags |= 1
            if t.alive:
                flags |= 0 if t.friendly else 2
            else:
                flags |= 4
        if self.combat:
            flags |= 32
        movement_known = not (self.combat and self.cfg.secret_movement_in_combat)
        if movement_known:
            caps |= 8
            if self.moving:
                flags |= 64
        if self.casting_until is not None:
            flags |= 128
        if self.loot_open_until is not None:
            flags |= 256
        if t is not None and not t.alive and not self.combat:
            caps |= 256
            if t.skinnable and not t.skinned:
                flags |= 512
        if self.combat and t is not None and t.alive and t.aggro:
            flags |= 1024
        if self.focus and self.focus == self.target:
            flags |= 2048
        f = self.mob(self.focus)
        if f is not None and f.alive:
            flags |= 4096
        if self.cfg.tap_api and t is not None:
            caps |= 1024
            if t.tapped:
                flags |= 8192
        known = t is not None and t.npc_id in self.known
        hide = self.combat and self.cfg.secret_identity_in_combat and t is not None
        if hide:
            caps &= ~1
        return Packet(
            heartbeat=self.heartbeat, flags=flags, caps=caps,
            npc_id=t.npc_id if t and not hide else 0, token=t.token if t and not hide else 0,
            target_level=t.level if t else 0, player_level=5, free_bags=self.bags,
            loot_seq=self.loot_seq, bag_seq=self.bag_seq, skin_seq=self.skin_seq,
            skin_npc=self.skin_npc, skin_token=self.skin_token, skin_rank=1 if self.skin_seq else 0,
            casting=1 if self.casting_until is not None else 0,
            reaction=t.reaction if t else 0, known_skin=int(known), known_rank=1 if known else 0,
            error_kind=self.error_kind, error_seq=self.error_seq,
            interact_vk=70, next_vk=9, last_vk=71 if self.cfg.last_key else 0, back_vk=83,
            corpse_vk=75 if self.cfg.corpse_key else 0,
            soft_interact=int(bool(self.cfg.soft_api and self.soft_box())),
            soft_mail=int(bool(self.cfg.soft_api and self.soft_box())), soft_api=int(self.cfg.soft_api),
            in_form=int(self.in_form),
            corpse_pending=min(15, len(self.pending_corpses())) if self.cfg.corpse_key else 0,
            focus_set_vk=72 if self.cfg.focus_keys else 0, focus_get_vk=74 if self.cfg.focus_keys else 0,
            skill=1, click_to_move=1, auto_loot=1, attack_spell=0, session=1,
            mana=0 if self.cfg.mana is None else int(round(self.cfg.mana*100))+1,
            corpse_scan=int(self.cfg.corpse_scan),
            health=int(round(max(0.0, self.hp)*100))+1 if self.cfg.addon_health else 0,
            corpse_near=int(self.soft_corpse() is not None),
            loot_open_seq=self.loot_open_seq)

    def nav_packet(self):
        from .nav_strip import NavPacket
        from .navigation import TRANSFORMS
        # Converte a posição real para a convenção "do cliente" (inverso do modo).
        swap, sx, sy = TRANSFORMS[self.cfg.raw_axis_mode]
        x, y = self.pos[0]*sx, self.pos[1]*sy
        if swap:
            x, y = y, x
        t = self.mob(self.target)
        flags = (1 if self.dead else 0) | (16 if self.eating else 0)
        if t is not None:
            d = self.dist(self.pos, t.pos)
            flags |= (4 if d <= 28 else 0) | (8 if d <= 10 else 0)
        shop = 0
        if self.cfg.vendor_api:
            shop = ((1 if self.merchant_open else 0) | (2 if self.sell_done_at is not None else 0)
                    | (4 if self.sold else 0) | (8 if self.cfg.sell_blocked and self.merchant_open else 0)
                    | (16 if self.cfg.auto_sell else 0) | (32*min(self.sold_items, 7)))
        post = 0
        if self.cfg.mail_api:
            post = ((1 if self.mail_open else 0) | (2 if self.mail_send_at is not None else 0)
                    | (4 if self.mail_done else 0) | (8 if self.mail_failed else 0))
        workshop = 0
        if self.cfg.craft_api:
            workshop = ((1 if self.craft_open else 0) | (2 if self.craft_at is not None else 0)
                        | (4 if self.crafted else 0) | (8 if self.scraps < 3 and self.craft_at is None else 0))
        vault = 0
        if self.cfg.vendor_api:
            vault = ((1 if self.bank_open else 0) | (2 if self.deposit_at is not None else 0)
                     | (4 if self.deposited else 0) | (8 if self.cfg.bank_full and self.deposited else 0))
        return NavPacket(heartbeat=self.heartbeat,
                         caps=1 | 2 | 4 | 8 | 16 | 32 | 64 | (128 | 256 if self.cfg.vendor_api else 0)
                         | (512 if self.cfg.craft_api else 0) | (1024 if self.cfg.mail_api else 0),
                         mail_state=post, mail_seq=self.mail_seq, mail_vk=122 if self.cfg.mail_api else 0,
                         craft_state=workshop, craft_seq=self.craft_seq,
                         craft_vk=121 if self.cfg.craft_api else 0,
                         flags=flags, vendor_state=shop, vendor_seq=self.vendor_seq,
                         bank_state=vault, bank_seq=self.bank_seq,
                         bank_vk=120 if self.cfg.vendor_api and self.cfg.vendor_key else 0,
                         vendor_vk=118 if self.cfg.vendor_api and self.cfg.vendor_key else 0,
                         x=round(x, 1), y=round(y, 1), facing=round(self.facing, 6), map_id=self.cfg.map_id,
                         forward_vk=87, turn_left_vk=65, turn_right_vk=68, jump_vk=32,
                         classification=getattr(t, 'classification', 0) if t else 0,
                         creature=getattr(t, 'creature', 0) if t else 0)

    def observation(self):
        t = self.mob(self.target)
        alive = t is not None and t.alive
        visible = alive and not t.tapped and not t.visual_blocked and not t.friendly
        if self.cfg.hide_health:
            return Observation(self.now, None, 0.0, (t.hp/t.max_hp) if alive else None,
                               visible, False, self.combat, valid=False, errors=('Vida não reconhecida.',),
                               target_reaction='red' if alive else 'unknown')
        return Observation(self.now, self.hp, 0.0, (t.hp/t.max_hp) if alive else None,
                           visible, False, self.combat, target_reaction='red' if alive else 'unknown')

    def summary(self):
        return {token: {'alive': m.alive, 'looted': m.looted, 'skinned': m.skinned,
                        'despawned': m.despawned} for token, m in self.mobs.items()}


@dataclass
class SimResult:
    final: object
    transitions: list
    actions: list
    world: World
    elapsed: float

    @property
    def looted(self):
        return {t for t, m in self.world.mobs.items() if m.looted}

    @property
    def skinned(self):
        return {t for t, m in self.world.mobs.items() if m.skinned}

    def report(self):
        return json.dumps({'final': {'state': self.final.state, 'reason': self.final.reason,
                                     'stop': self.final.stop},
                           'elapsed': round(self.elapsed, 2), 'world': self.world.summary(),
                           'transitions': self.transitions}, ensure_ascii=False, indent=1)


def run(policy, world, *, dt=0.15, limit=180.0, stop_on_next_after=None, recorder=None):
    """Executa a política contra o mundo até parar ou atingir o limite.

    stop_on_next_after: encerra quando a política pedir 'next' depois de N ciclos
    concluídos (útil para o modo contínuo, que não para sozinho).
    """
    from .transitions import TransitionRecorder
    recorder = recorder or TransitionRecorder()
    actions = []
    decision = None
    completed_next = 0
    while world.now < limit:
        p, v = world.packet(), world.observation()
        decision = policy.step(v, p, world.nav_packet()) if hasattr(policy, 'route') else policy.step(v, p)
        recorder.record(decision, p, v)
        if decision.action:
            actions.append((round(world.now, 2), decision.action, world.target))
        if decision.stop:
            break
        if decision.action == 'next' and stop_on_next_after is not None and not world.combat:
            completed_next += 1
            if completed_next > stop_on_next_after:
                break
        world.apply(decision.action)
        world.tick(dt)
    return SimResult(decision, list(recorder.transitions), actions, world, world.now)
