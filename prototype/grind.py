"""Rota completa: patrulha, procura alvo, luta, saqueia, esfola e segue.

Prioridades a cada leitura:
1. Morte, F8, leitura inválida -> para.
2. Vida baixa em combate -> poção; abaixo do limite de fuga -> corre ao ponto seguro.
3. Fora de combate com vida baixa -> descansa (cura e/ou comida).
4. Atacado durante a patrulha -> defende (luta com o agressor e coleta).
5. Patrulha pelos pontos da rota, apertando Tab para achar alvos próximos.
6. Alvo permitido -> a mesma rotina de luta e coleta do farm contínuo (AutoPolicy).

7. Bolsas cheias -> vai ao vendedor (vende o lixo, conserta) e ao banco (guarda couro), se gravados, e volta.

Ações extras para o executor: 'fwd_down', 'fwd_up', 'turn_left:S', 'turn_right:S',
'jump', 'potion', 'mana_potion', 'heal', 'food', 'vendor' e 'bank' (macros que selecionam o vendedor e o banqueiro).
"""
from dataclasses import dataclass, field
import math

from .core import Decision
from .automatic import AutoPolicy, AutoSettings, eligibility
from .navigation import Navigator, AxisCalibration, transform, distance
from .survival import SurvivalSettings, Rest, PotionTimer
from . import nav_strip as ns

ELITE = (1, 3, 4)
SERVICES = {
    'vendor': {'name': 'vendedor', 'go': 'IR AO VENDEDOR', 'act': 'VENDER', 'cmd': '/stf vendedor', 'action': 'vendor',
               'cap': ns.VENDOR, 'vk': 'vendor_vk', 'addon': '0.7.8', 'doing': 'vendendo o lixo', 'done': 'Vendido'},
    'bank': {'name': 'banco', 'go': 'IR AO BANCO', 'act': 'GUARDAR NO BANCO', 'cmd': '/stf banco', 'action': 'bank',
             'cap': ns.BANK, 'vk': 'bank_vk', 'addon': '0.7.9', 'doing': 'guardando couro e tecido',
             'done': 'Guardado no banco'},
}
SERVICES['craft'] = {'name': 'vendedor', 'cmd': '/stf couro', 'action': 'craft'}
SERVICES['mail'] = {'name': 'correio', 'go': 'IR AO CORREIO', 'act': 'CORREIO', 'cmd': '/stf correio Nome Sobrenome',
                    'action': 'mail', 'cap': ns.MAIL, 'vk': 'mail_vk', 'addon': '0.7.13'}
UNREADABLE_GRACE = 4.0   # segundos tolerados com a barra de vida ilegível
WAY_BACK_NEAR = 15.0   # a até 15 m do caminho de um serviço...
WAY_BACK_FAR = 25.0    # ...e a mais de 25 m da rota: volta pelo caminho gravado
MAIL_NEXT_BATCH = 2.5  # pausa entre um envio e outro (o servidor ignora envio colado no anterior)
SCAN_YARDS = 8.0       # 31/12: a cada 8 jardas andadas na patrulha (antes 15), procura corpo esfolável de outros jogadores
FOUND_MAX = 25.0       # metros que ele aceita se afastar para esfolar um corpo achado
TRIP_PHASES = ('IR AO VENDEDOR', 'IR AO BANCO', 'IR AO CORREIO', 'VOLTAR PARA A ROTA')
SERVICE_PHASES = ('VENDER', 'GUARDAR NO BANCO', 'FABRICAR', 'CORREIO')


@dataclass
class GrindSettings:
    max_hours: float = 2.0
    idle_minutes: float = 15.0          # sem matar nada -> volta ao ponto seguro e para
    tab_every: float = 1.5
    engage_limit: float = 150.0
    require_known_skin: bool = False    # True: só ataca tipos com couro já aprendido
    allow_neutral: bool = True          # mobs amarelos (neutros) entram na rota
    level_above: int = 2                # aceita mobs até N níveis acima do personagem
    skip_elites: bool = True
    cast_interval: float = 1.0
    use_vendor: bool = True             # bolsas cheias -> vender no vendedor gravado na rota
    use_bank: bool = True               # ... e guardar couro/tecido no banco gravado na rota
    use_craft: bool = True              # no vendedor: Ruined Leather Scraps -> Light Leather (Couraria)
    skin_found: bool = True       # 27/12: esfolar corpos que outros jogadores deixaram
    use_mail: bool = True               # mandar couro/tecido pelo correio (/stf correio Nome)
    sell_below: int = 4                 # vai vender quando sobrarem só N espaços livres
    sell_at_end: bool = True            # fim da sessão: passa no vendedor antes de parar
    survival: SurvivalSettings = field(default_factory=SurvivalSettings)

    def validate(self):
        if not 0.05 <= self.max_hours <= 8:
            raise ValueError('Sessão da rota: entre 3 minutos e 8 horas.')
        if not 1 <= self.idle_minutes <= 120:
            raise ValueError('Tempo sem alvo: entre 1 e 120 minutos.')
        if not 1 <= self.sell_below <= 30:
            raise ValueError('Vender com: entre 1 e 30 espaços livres.')
        if not 0 <= self.level_above <= 5:
            raise ValueError('Níveis acima: entre 0 e 5.')
        self.survival.validate()


class GrindPolicy:
    def __init__(self, route, settings=None, stats=None, errand=None):
        self.route = route
        # 03/12: botões "Ir ao ponto seguro / vendedor / correio / banco": vai, faz o serviço e para lá.
        self.errand = errand
        self.unreadable_since = None   # 06/12: leitura ruim por um instante não para mais a rota
        self.s = settings or GrindSettings()
        self.s.validate()
        self.stats = stats if stats is not None else {}
        self.nav = Navigator()
        self.potion = PotionTimer()
        self.phase = 'PREPARAR'
        self.since = None
        self.started = None
        self.stable = 0
        self.axis = route.axis
        self.calibration = None
        self.index = None
        self.direction = 1
        self.next_tab = 0.0
        self.tabbed_at = None
        self.candidate = None
        self.candidate_frames = 0
        self.skipped = {}
        self.rejected = {}
        self.engagement = None
        self.engaged_at = None
        self.flee_path = []
        self.rest = None
        self.last_kill = None
        self.kills = 0
        self.skins = 0
        self.flees = 0
        self.stopped = False
        self.after_safe = None
        self.candidate_unknown_beast = False
        self.trip = []
        self.sell = None
        self.sales = 0
        self.deposits = 0
        self.crafts = 0
        self.mails = 0
        self.queue = []
        self.vendor_failed = None
        self.ending = False

    # ------------------------------------------------------------ apoio
    def result(self, reason, action=None, stop=False):
        self.stopped = self.stopped or stop
        return Decision(self.phase, reason, action, stop)

    def go(self, phase, now, reason, action=None, stop=False):
        self.phase, self.since = phase, now
        return self.result(reason, action, stop)

    def point(self, raw):
        return transform(raw, self.axis)

    def position(self, nav):
        return self.point((nav.x, nav.y))

    def network(self):
        """Mapa dos caminhos gravados (rota + serviços): as viagens seguem por ele, não em linha reta."""
        from .navigation import PathNetwork
        if getattr(self, '_network', None) is None:
            self._network = PathNetwork(self.route, self.point)
        return self._network

    def release(self, now, phase, reason):
        """Solta o W antes de mudar para uma fase que não anda."""
        self.nav.keep_moving = False
        drive = self.nav.stop()
        return self.go(phase, now, reason, drive.action)

    def summary(self):
        text = f'{self.kills} abates, {self.skins} esfolas, {self.flees} fugas'
        return text+(f', {self.sales} vendas' if self.sales else '')+(f', {self.deposits} idas ao banco' if self.deposits else '')+(f', {self.crafts} fabricações de couro' if self.crafts else '')+(f', {self.mails} envios pelo correio' if self.mails else '')

    @staticmethod
    def addon_health(v, p):
        """27/12: a vida que o addon informa (0.7.33+) vale mais que a barra lida na tela, que some
        com brilho de combate ou algo por cima. Sem o addon novo, fica a barra da tela."""
        pct = getattr(p, 'health_pct', None) if p is not None else None
        if pct is None:
            return v
        from dataclasses import replace
        errors = tuple(e for e in v.errors if not e.startswith('Vida'))
        return replace(v, health=pct, errors=errors, valid=not errors)

    # ------------------------------------------------------------ passo
    def step(self, v, p, nav):
        now = v.timestamp
        if self.stopped:
            return self.result('Rota encerrada.', stop=True)
        if self.started is None:
            self.started = self.since = self.last_kill = now
        if nav is None or not nav.cap(ns.POSITION | ns.FACING):
            return self.result('Posição/direção indisponíveis. Atualize o addon para 0.7.0 e reinicie o WoW.', stop=True)
        if nav.cap(ns.DEATH) and nav.flag(ns.DEAD):
            return self.go('MORTO', now, 'O personagem morreu. A rota parou; recupere o corpo manualmente.', stop=True)
        if not v.focused or not v.geometry_ok:
            return self.result('O WoW perdeu o foco ou a janela mudou de tamanho.', stop=True)
        v = self.addon_health(v, p)
        if not v.valid or v.health is None:
            # Algo passou por cima da barra de vida (brilho, texto, cursor) por um instante.
            # Espera a barra voltar sem apertar nada; só para se o problema continuar.
            if self.unreadable_since is None:
                self.unreadable_since = now
            if now-self.unreadable_since < UNREADABLE_GRACE:
                return self.result('Barra de vida ilegível por um instante; aguardando ela voltar.')
            return self.result(f'Barra de vida ilegível há mais de {UNREADABLE_GRACE:.0f} s. '
                               'Confira se algo cobre a barra ou ajuste-a em Preparar.', stop=True)
        self.unreadable_since = None
        if not (nav.forward_vk and nav.turn_left_vk and nav.turn_right_vk):
            return self.result('Associe teclas a Andar para frente, Virar à esquerda e Virar à direita no WoW.', stop=True)
        if (self.route.map_id and nav.map_id and nav.map_id != self.route.map_id
                and self.phase not in TRIP_PHASES+SERVICE_PHASES):
            return self.result('Você está em outro mapa. A rota foi gravada em outro lugar.', stop=True)
        self.track_trail(nav)
        combat = p.flag(32) if p.cap(128) else v.combat
        s = self.s.survival

        if (now-self.started > self.s.max_hours*3600 and not self.ending
                and self.phase not in ('FUGIR', 'VOLTAR AO PONTO SEGURO')+TRIP_PHASES[:3]+SERVICE_PHASES):
            if self.s.sell_at_end and not combat and self.vendor_problem(nav) is None:
                self.ending = True
                return self.to_vendor(now, nav, 'Tempo máximo da sessão atingido: vendendo antes de parar.')
            return self.to_safe(now, nav, 'Tempo máximo da sessão atingido.', stop_after=True)

        if self.phase == 'PREPARAR':
            self.stable += 1
            if self.stable < 3:
                return self.result('Conferindo posição, direção e atalhos de movimento.')
            if self.axis is None:
                self.calibration = AxisCalibration()
                self.calib_step = 0
                self.nav.forward = True
                return self.go('CALIBRAR EIXOS', now, 'Andando em duas direções para conferir os eixos do mapa (uns 4 s).', 'fwd_down')
            return self.start_patrol(now, nav, 'Rota pronta.')

        if self.phase == 'CALIBRAR EIXOS':
            # Roteiro: anda 1,3 s, vira ~90° à esquerda, anda mais 1,3 s.
            elapsed = now-self.since
            self.calibration.add((nav.x, nav.y), nav.facing, self.nav.forward)
            if combat:
                return self.release(now, 'PREPARAR', 'Combate durante a calibração; parando.')
            if self.calib_step == 0 and elapsed >= 1.3:
                self.calib_step = 1
                self.nav.forward = False
                return self.result('Calibrando: virando 90°.', 'fwd_up')
            if self.calib_step == 1:
                self.calib_step = 2
                return self.result('Calibrando: virando 90°.', 'turn_left:0.50')
            if self.calib_step == 2 and elapsed >= 2.0:
                self.calib_step = 3
                self.nav.forward = True
                self.calib_resume = now
                return self.result('Calibrando: andando na nova direção.', 'fwd_down')
            if self.calib_step == 3 and now-self.calib_resume >= 1.3:
                mode, error = self.calibration.result()
                self.nav.forward = False
                if mode is None:
                    return self.go('CALIBRAR EIXOS', now, 'Não deu para confirmar os eixos. Ande em campo aberto, sem obstáculos, e tente de novo.',
                                   'fwd_up', stop=True)
                self.axis = self.route.axis = mode
                self.nav.forward = True
                return self.start_patrol(now, nav, f'Eixos confirmados (modo {mode}).', release=True)
            return self.result('Calibrando a direção do movimento.')

        # ---- sobrevivência
        if combat and self.phase not in ('FUGIR',) and s.flee_enabled and v.health < s.flee_below:
            self.flees += 1
            return self.flee(now, nav, f'Vida {v.health:.0%}: fugindo para o ponto seguro.')
        if self.potion.want(s, now, v.health, combat):
            return self.result(f'Vida {v.health:.0%} em combate: usando a poção.', 'potion')
        mana = getattr(p, 'mana_pct', None)
        if self.potion.want_mana(s, now, mana, combat):
            return self.result(f'Mana {mana:.0%} em combate: usando a poção de mana.', 'mana_potion')

        if self.phase == 'FUGIR':
            return self.flee_step(now, v, nav, combat)
        if self.phase == 'VOLTAR AO PONTO SEGURO':
            return self.safe_step(now, v, nav, combat)
        if self.phase in TRIP_PHASES:
            return self.trip_step(now, v, p, nav, combat)
        if self.phase == 'FABRICAR':
            return self.craft_step(now, v, p, nav, combat)
        if self.phase == 'CORREIO':
            return self.mail_step(now, v, p, nav, combat)
        if self.phase in SERVICE_PHASES[:2]:
            return self.sell_step(now, v, p, nav, combat)
        if self.phase == 'DESCANSAR':
            if combat:
                return self.defend(now, 'Atacado durante o descanso; defendendo.')
            state, action, reason = self.rest.step(now, v.health, nav.cap(ns.EATING) and nav.flag(ns.IS_EATING), p.flag(64))
            if action == 'stop':
                return self.result(reason, self.nav.stop().action or 'fwd_up')
            if state == 'done':
                return self.start_patrol(now, nav, reason)
            return self.result(reason, action)

        if self.phase in ('LUTAR', 'DEFENDER'):
            return self.engage_step(now, v, p, nav, combat)
        if self.phase == 'ESFOLAR ACHADO':
            return self.found_step(now, v, p, nav, combat)

        # ---- patrulha
        if self.phase == 'PATRULHA':
            if combat:
                return self.defend(now, 'Atacado durante a patrulha; defendendo.')
            if not p.free_bags:
                return self.bags_full(now, nav)
            if p.free_bags <= self.s.sell_below and self.vendor_problem(nav) is None:
                # Vai vender com folga: a próxima esfola não se perde por falta de lugar.
                return self.to_vendor(now, nav, f'Só {p.free_bags} espaço(s) livre(s) na bolsa.')
            if v.health < s.rest_below:
                self.rest = Rest(s, now)
                return self.release(now, 'DESCANSAR', f'Vida {v.health:.0%}: parando para descansar.')
            if now-self.last_kill > self.s.idle_minutes*60:
                return self.to_safe(now, nav, f'Nenhum alvo em {self.s.idle_minutes:g} min.', stop_after=True)
            found = self.check_found(now, v, p, nav) or self.check_candidate(now, v, p, nav)
            if found:
                return found
            return self.patrol_step(now, nav, p)

        return self.result('Estado da rota inválido.', stop=True)

    # ------------------------------------------------------------ patrulha
    def run_errand(self, now, nav, reason):
        kind = self.errand
        if kind == 'safe':
            return self.to_safe(now, nav, f'{reason} Indo ao ponto seguro.', stop_after=True)
        info = SERVICES[kind]
        if self.route.service(kind)[0] is None:
            return self.result(f'A rota não tem {info["name"]} gravado.', stop=True)
        if not nav.cap(info['cap']):
            return self.result(f'Atualize o addon ({info["addon"]}) para usar o {info["name"]}.', stop=True)
        if not getattr(nav, info['vk']):
            return self.result(f'{info["name"].capitalize()} sem atalho: no WoW, selecione-o e digite {info["cmd"]}.',
                               stop=True)
        self.ending = True
        return self.to_vendor(now, nav, reason, queue=[kind])

    def service_way_back(self, pos):
        """Perto do caminho de um serviço (parado no correio, por exemplo): o caminho gravado
        de volta, ao contrário, até o ponto seguro. Em linha reta ele prenderia nas paredes."""
        best = None
        for kind in ('mail', 'vendor', 'bank'):
            point, path = getattr(self.route, kind, None), getattr(self.route, kind+'_path', None) or []
            if point is None:
                continue
            pts = [self.point(q) for q in path]+[self.point(point)]
            for i, q in enumerate(pts):
                d = distance(pos, q)
                if d <= WAY_BACK_NEAR and (best is None or d < best[0]):
                    best = (d, kind, i, pts)
        if best is None:
            return None, None
        _, kind, i, pts = best
        return kind, pts[i::-1]+[self.point(self.route.safe)]

    # ------------------------------------------------------------ trilha (31/12)
    # Na caverna, o ponto da rota mais perto em linha reta ficava do outro lado da parede: depois de
    # uma luta (ou da calibração) ele ia reto até lá e ficava preso. Agora ele guarda por onde andou
    # desde que saiu da rota e volta pelo mesmo caminho até o ponto onde saiu.
    TRAIL_STEP = 2.0

    def track_trail(self, nav):
        raw = (float(nav.x), float(nav.y))
        if self.phase in TRIP_PHASES[:3]+SERVICE_PHASES:
            self.trail, self.trail_anchor, self.return_left = [], None, []   # viagem de serviço: caminho próprio
            return
        if self.phase == 'VOLTAR PARA A ROTA':
            if getattr(self, 'resume_index', None) is not None:
                self.return_left = list(self.trip)
            return
        if self.phase == 'PATRULHA':
            self.trail_anchor, self.trail, self.return_left = (raw, self.index), [], []
            return
        if getattr(self, 'trail_anchor', None) is None:
            if getattr(self, 'trail', None):
                return
            self.trail_anchor = (raw, None)      # ponto da rota escolhido na volta (eixos já calibrados)
            self.trail = []
        trail = self.trail
        if not trail or distance(trail[-1], raw) >= self.TRAIL_STEP:
            trail.append(raw)
            del trail[:-400]

    def way_back(self, pos):
        """Caminho de volta: a trilha ao contrário (já testada: ele acabou de andar por ali)."""
        anchor = getattr(self, 'trail_anchor', None)
        if not anchor:
            return None, None
        raws = list(reversed(getattr(self, 'trail', None) or []))
        path = [self.point(r) for r in raws]+list(getattr(self, 'return_left', None) or [])+[self.point(anchor[0])]
        index = anchor[1]
        if index is None:
            # Começo da sessão: só vale se ele começou perto da rota (longe dela, segue os caminhos gravados).
            points = [self.point(w) for w in self.route.waypoints]
            index = min(range(len(points)), key=lambda i: distance(path[-1], points[i]))
            if distance(path[-1], points[index]) > WAY_BACK_FAR:
                return None, None
        out = []
        for q in path:
            if distance(q, pos) < 3.0 and not out:
                continue                     # pontos colados no personagem
            if out and distance(q, out[-1]) < 3.0 and q != path[-1]:
                continue
            out.append(q)
        return out, index

    def start_patrol(self, now, nav, reason, release=False):
        if self.errand:
            return self.run_errand(now, nav, reason)
        self.nav.keep_moving = False
        pos = self.position(nav)
        points = [self.point(w) for w in self.route.waypoints]
        resume = getattr(self, 'resume_index', None)
        if resume is not None and 0 <= resume < len(points):
            self.resume_index = None
            return self.patrol_from(now, resume, reason, release)
        back, index = self.way_back(pos)
        self.trail, self.trail_anchor, self.return_left = [], None, []
        if back is not None:
            if back and distance(pos, back[-1]) > 4.0:
                self.trip, self.resume_index = back, index
                self.nav.set_goal(self.trip[0], now)
                action = self.nav.stop().action if release and self.nav.forward else None
                return self.go('VOLTAR PARA A ROTA', now, f'{reason} Voltando pelo mesmo caminho até a rota.', action)
            return self.patrol_from(now, index, reason, release)
        nearest = min(range(len(points)), key=lambda i: distance(pos, points[i]))
        if distance(pos, points[nearest]) > WAY_BACK_FAR:
            back = self.network().plan(pos, points[nearest])
            if len(back) > 1:
                self.trip = back
                self.nav.set_goal(self.trip[0], now)
                action = self.nav.stop().action if release and self.nav.forward else None
                return self.go('VOLTAR PARA A ROTA', now,
                               f'{reason} Longe da rota; voltando pelos caminhos gravados.', action)
        return self.patrol_from(now, nearest, reason, release)

    def patrol_from(self, now, index, reason, release=False):
        self.index = index
        self.nav.set_goal(self.point(self.route.waypoints[index]), now)
        self.next_tab = now+self.s.tab_every
        action = None
        if release and self.nav.forward:
            action = self.nav.stop().action
        return self.go('PATRULHA', now, f'{reason} Patrulhando a partir do ponto {index+1}.', action)

    def backtrack(self, now):
        """31/12: preso a caminho de um ponto: volta ao ponto de onde veio (ele passou por lá) e tenta de
        novo; só pula o ponto se ficar preso nele de novo logo em seguida."""
        hits = self.__dict__.setdefault('stuck_hits', {})
        last = hits.get(self.index)
        hits[self.index] = now
        if last is not None and now-last < 90:
            return False
        n = len(self.route.waypoints)
        if self.route.loop:
            prev = (self.index-1) % n
        else:
            prev = self.index-self.direction
            if not 0 <= prev < n:
                return False
        self.index = prev
        self.nav.set_goal(self.point(self.route.waypoints[prev]), now)
        return True

    def advance_waypoint(self, now):
        n = len(self.route.waypoints)
        if self.route.loop:
            self.index = (self.index+1) % n
        else:
            if not 0 <= self.index+self.direction < n:
                self.direction *= -1
            self.index += self.direction
        self.nav.set_goal(self.point(self.route.waypoints[self.index]), now)

    def patrol_step(self, now, nav, p=None):
        pos = self.position(nav)
        last = getattr(self, 'scan_pos', None)
        walked = None if last is None else ((pos[0]-last[0])**2+(pos[1]-last[1])**2)**.5
        # 31/12: corpo morto destacado pela Tecla de interação (ao lado do personagem): procura na hora.
        near = p is not None and getattr(p, 'corpse_near', 0)
        if (p is not None and self.scan_ready(p) and (near or walked is None or walked >= SCAN_YARDS)
                and now >= getattr(self, 'next_scan', 0)):
            # Macro STFCorpo em modo de procura: seleciona pelo nome o corpo mais próximo de um bicho
            # já esfolado e tira a seleção se ele estiver vivo. Uma procura a cada 15 jardas andadas.
            self.scan_pos, self.next_scan, self.scanned_at, self.scan_near = pos, now+1.5, now, bool(near)
            self.found_frames = 0
            return self.result('Procurando corpos esfoláveis por perto.', 'corpse')
        drive = self.nav.step(now, self.position(nav), nav.facing)
        if drive.status == 'stuck' and self.backtrack(now):
            return self.result('Preso neste trecho; voltando ao ponto anterior para tentar de novo.', drive.action)
        if drive.status in ('arrived', 'stuck'):
            self.advance_waypoint(now)
            if drive.action:
                return self.result(drive.reason, drive.action)
            drive = self.nav.step(now, self.position(nav), nav.facing)
        if drive.action:
            return self.result(drive.reason, drive.action)
        if now >= self.next_tab:
            self.next_tab = now+self.s.tab_every
            self.tabbed_at = now
            return self.result(f'Procurando alvo (ponto {self.index+1}/{len(self.route.waypoints)}).', 'next')
        return self.result(drive.reason)

    def allowed_target(self, v, p, nav, now):
        if p.flag(32):
            return False, 'combate'
        ok, reason = eligibility(p, v, self.s.allow_neutral, self.s.require_known_skin, self.s.level_above)
        self.candidate_unknown_beast = False
        if not ok and self.s.require_known_skin and p.known_skin != 1 and nav.creature == 1:
            # Fera ainda não aprendida: testa uma vez; a primeira esfola ensina o tipo.
            ok, reason = eligibility(p, v, self.s.allow_neutral, False, self.s.level_above)
            if ok:
                self.candidate_unknown_beast = True
                reason = f'NPC {p.npc_id}: fera ainda não aprendida; lutando para testar a esfola.'
        if not ok:
            return False, reason
        if self.skipped.get(p.token, -1e9) > now-600:
            return False, 'Alvo já descartado.'
        if self.s.skip_elites and nav.cap(ns.CLASSIFICATION) and nav.classification in ELITE:
            return False, 'Elite ou chefe: ignorado.'
        # (A distância do addon foi removida; desde a 0.7.16 esses bits dizem o que está sob o mouse.)
        return True, reason

    def scan_ready(self, p):
        from .windows import KEYS
        return (self.s.skin_found and getattr(p, 'corpse_scan', 0) and p.corpse_vk in set(KEYS.values())
                and p.free_bags > 1)

    def check_found(self, now, v, p, nav):
        """Logo depois da procura: corpo esfolável perto, de outro jogador ou esquecido → vai esfolar."""
        if getattr(self, 'scanned_at', None) is None or now-self.scanned_at > 1.5:
            return None
        if not (p.cap(1 | 2) and p.flag(1) and p.flag(4) and p.token) or p.flag(8 | 16):
            return None
        # 31/12: corpo achado pelo nome e largado por estar longe ganha outra chance quando o
        # personagem passa do lado dele (destaque da Tecla de interação).
        near = getattr(self, 'scan_near', False)
        skips = self.__dict__.setdefault('found_skips', {})
        last = skips.get(p.token)
        if last and last[0] > now-600 and (last[1] or not near):
            return None
        if not (p.cap(256) and p.flag(512)):
            skips[p.token] = (now, True)         # não esfolável: não insiste
            self.scanned_at = None
            return None
        self.found_frames = getattr(self, 'found_frames', 0)+1
        if self.found_frames < 2:
            return self.result('Conferindo o corpo encontrado.')
        from .selected_cycle import CorpsePolicy
        self.scanned_at = None
        self.found = CorpsePolicy(p, now, p)
        self.found_token = p.token
        self.found_from = self.position(nav)
        self.found_error, self.found_errors, self.found_moved = p.error_seq, 0, False
        skips[p.token] = (now, near)             # uma tentativa por corpo (e outra se passar do lado)
        drive = self.nav.stop()
        return self.go('ESFOLAR ACHADO', now, f'Corpo esfolável do NPC {p.npc_id} achado; indo esfolar.',
                       drive.action)

    def found_step(self, now, v, p, nav, combat):
        if combat:
            self.found = None
            return self.defend(now, 'Atacado indo esfolar um corpo; defendendo.')
        if p.flag(64) and now-self.since < .6:
            return self.result('Parando antes de ir ao corpo.')
        # O jogo não diz a distância do corpo; quem limita é o caminho andado: longe da rota, desiste.
        x, y = self.position(nav); fx, fy = getattr(self, 'found_from', (x, y))
        if ((x-fx)**2+(y-fy)**2)**.5 > FOUND_MAX or now-self.since > 30:
            self.found = None
            return self.start_patrol(now, nav, 'Corpo achado longe demais; voltando à rota.', release=True)
        # 27/12: corpo de outro jogador que ainda tem o saque dele: o jogo recusa ("sem permissão para
        # saquear") e ninguém além dele pode esfolar. Desiste na hora, sem ficar 15 s apertando.
        # 31/12: outras mensagens do jogo ("Not enough energy" etc.) não têm a ver com o corpo e
        # faziam ele desistir de corpos bons; só desiste pelas que falam do corpo.
        if p.error_seq != self.found_error:
            self.found_error = p.error_seq
            if p.error_kind in (1, 4, 5, 6):
                self.found = None
                why = {1: 'longe demais', 4: 'ainda tem o saque de quem matou', 5: 'não é esfolável',
                       6: 'Skinning baixo demais'}[p.error_kind]
                return self.start_patrol(now, nav, f'Corpo achado: {why}; seguindo.', release=True)
        if p.flag(64) or p.casting or p.flag(256):
            self.found_moved = True
        if not self.found_moved and now-self.since > 8:
            self.found = None
            return self.start_patrol(now, nav, 'Corpo achado: o personagem não chegou até ele; seguindo.', release=True)
        d = self.found.step(v, p)
        if not d.stop:
            return self.result(f'Corpo achado: {d.reason}', d.action)
        skinned = self.found.skin_confirmed
        if skinned:
            self.skins += 1
            self.found_skins = getattr(self, 'found_skins', 0)+1
        self.found = None
        note = 'Corpo achado esfolado.' if skinned else f'Corpo achado não deu para esfolar ({d.reason})'
        return self.start_patrol(now, nav, note, release=True)

    def check_candidate(self, now, v, p, nav):
        if self.tabbed_at is None or now-self.tabbed_at > 1.2:
            return None
        ok, reason = self.allowed_target(v, p, nav, now)
        if not ok:
            self.candidate, self.candidate_frames = None, 0
            if p.token and reason != 'combate' and self.rejected.get(p.token) != reason:
                # Registra uma vez por mob o motivo de não atacar (aparece no log de transições).
                self.rejected[p.token] = reason
                if len(self.rejected) > 300:
                    self.rejected.clear()
                return Decision(self.phase, f'Ignorando NPC {p.npc_id}: {reason}', log=True)
            return None
        if self.candidate != p.token:
            self.candidate, self.candidate_frames = p.token, 0
        self.candidate_frames += 1
        if self.candidate_frames < 2:
            return self.result('Conferindo o alvo encontrado.')
        self.tabbed_at = None
        return self.engage(now, reason, defend=False, require_skin=not self.candidate_unknown_beast)

    # ------------------------------------------------------------ luta
    def new_engagement(self, defend, require_skin=None):
        settings = AutoSettings(cast_interval=self.s.cast_interval, maximum_session=300,
                                pull_health=max(.3, min(.95, self.s.survival.rest_below)))
        if require_skin is None:
            require_skin = self.s.require_known_skin
        return AutoPolicy(settings, self.stats, self.s.allow_neutral, bear=True, defend=defend,
                          require_skin=require_skin and self.s.require_known_skin, level_above=self.s.level_above)

    def engage(self, now, reason, defend, require_skin=None):
        self.nav.keep_moving = False
        self.engagement = self.new_engagement(defend, require_skin)
        self.last_corpse = None
        self.engaged_at = now
        drive = self.nav.stop()
        return self.go('DEFENDER' if defend else 'LUTAR', now, reason+(' Parando para lutar.' if drive.action else ''),
                       drive.action)

    def defend(self, now, reason):
        return self.engage(now, reason, defend=True)

    def facing_fix(self, now, p, combat, d):
        """01/01: morria para o 2º bicho: apertava o ataque de costas para ele ("Você está de costas
        para o alvo") por quase um minuto, sem dano, até a vida acabar. Com erro de direção repetido,
        vira meia-volta (e depois um quarto de volta, se ainda não acertou)."""
        seq = p.error_seq
        last = getattr(self, 'face_seq', None)
        self.face_seq = seq
        if last is None or seq == last or p.error_kind != 2 or not combat:
            return None
        hits = [t for t in getattr(self, 'face_errors', []) if now-t < 4.0]+[now]
        self.face_errors = hits
        if len(hits) < 2 or now-getattr(self, 'face_turned', -1e9) < 2.5:
            return None
        self.face_turned, self.face_errors = now, []
        self.face_turns = getattr(self, 'face_turns', 0)+1
        half = self.face_turns % 2 == 1
        action = 'turn_left:1.00' if half else 'turn_left:0.50'
        return Decision(self.phase, 'De costas para o bicho (o jogo recusou o ataque); virando '
                        + ('meia-volta.' if half else 'um quarto de volta.'), action)

    def engage_step(self, now, v, p, nav, combat):
        eng = self.engagement
        if p.flag(64) and now-self.engaged_at < .6 and not combat:
            return self.result('Aguardando parar antes de lutar.')
        d = eng.step(v, p)
        turn = self.facing_fix(now, p, combat, d)
        if turn:
            return turn
        searching = eng.phase in ('INIT', 'BUSCA', 'AVALIAR') and combat
        if searching and not (p.flag(1) and p.flag(2)) and d.action in (None, 'next'):
            # O Tab só alcança quem está à frente: vira 90° de tempos em tempos.
            if now-getattr(self, 'last_search_turn', 0) > 1.6 and now-self.engaged_at > 1.0:
                self.last_search_turn = now
                return Decision(self.phase, 'Agressor fora da visão; virando para procurar.', 'turn_left:0.50')
        if eng.corpse is not None:
            self.last_corpse = eng.corpse
        corpse = self.last_corpse
        if eng.completed or (d.stop and corpse is not None and corpse.completed):
            if corpse is not None:
                self.kills += len(getattr(corpse, 'done', {})) or 1
                self.skins += sum(1 for skinned in getattr(corpse, 'done', {}).values() if skinned)
            else:
                self.kills += 1
            self.last_corpse = None
            self.last_kill = now
            return self.start_patrol(now, nav, f'Coleta concluída ({self.summary()}).')
        if eng.phase == 'BUSCA' and not combat:
            if eng.target:
                self.skipped[eng.target] = now
            return self.start_patrol(now, nav, f'Alvo descartado: {d.reason}')
        if d.stop:
            if not p.free_bags and combat:
                return self.defend(now, 'Bolsas cheias, mas ainda atacado: lutando antes de ir ao ponto seguro.')
            if not p.free_bags:
                return self.bags_full(now, nav)
            if combat:
                return self.defend(now, f'{d.reason} Ainda em combate; defendendo.')
            if p.token:
                self.skipped[p.token] = now
            return self.start_patrol(now, nav, f'Luta encerrada sem coleta: {d.reason}')
        if now-self.engaged_at > self.s.engage_limit and not combat:
            if p.token:
                self.skipped[p.token] = now
            return self.start_patrol(now, nav, 'Luta/coleta demorou demais; seguindo a rota.')
        return Decision(self.phase, d.reason, d.action, False)

    # ------------------------------------------------------------ fuga
    def flee(self, now, nav, reason):
        if self.engagement is not None and self.engagement.target:
            self.skipped[self.engagement.target] = now   # não volta no mob do qual fugiu
        self.engagement = None
        pos = self.position(nav)
        route_points = [self.point(w) for w in self.route.waypoints]
        safe = self.point(self.route.safe)
        from .navigation import Route
        temp = Route(waypoints=route_points, safe=safe, loop=self.route.loop)
        # Perto: linha reta (sem voltar por pontos atrás do inimigo). Longe: pela rota.
        self.flee_path = [safe] if distance(pos, safe) < 100 else temp.path_to_safe(pos)
        self.nav.set_goal(self.flee_path[0], now)
        self.nav.keep_moving = True
        return self.go('FUGIR', now, reason)

    def keep_running(self, nav):
        """Depois do ponto seguro, segue reto na direção da fuga (para longe de quem persegue)."""
        x, y = self.position(nav)
        return [(x+math.cos(nav.facing)*d, y+math.sin(nav.facing)*d) for d in (35, 70)]

    def flee_step(self, now, v, nav, combat):
        s = self.s.survival
        hurt = v.health < s.flee_below+.15
        if now-self.since > s.flee_timeout*(2 if hurt else 1):
            if combat:
                return self.defend(now, 'A fuga não despistou os inimigos; lutando.')
            self.rest = Rest(s, now)
            return self.release(now, 'DESCANSAR', 'Fuga encerrada; descansando.')
        if not combat and now-self.since > 2:
            # Despistou: para onde estiver e descansa antes de voltar à rota.
            self.rest = Rest(s, now)
            return self.release(now, 'DESCANSAR', 'Os inimigos desistiram; descansando.')
        drive = self.nav.step(now, self.position(nav), nav.facing)
        if drive.status in ('arrived', 'stuck'):
            self.flee_path.pop(0)
            if not self.flee_path:
                if combat and not hurt:
                    return self.defend(now, 'No ponto seguro, ainda em combate e com vida suficiente; defendendo.')
                if combat:
                    self.flee_path = self.keep_running(nav)
                    self.nav.set_goal(self.flee_path[0], now)
                    return self.result('Ainda perseguido e com pouca vida; continuando a correr pela rota.', drive.action)
                self.rest = Rest(s, now)
                return self.release(now, 'DESCANSAR', 'Ponto seguro alcançado; descansando.')
            self.nav.set_goal(self.flee_path[0], now)
            if drive.action:
                return self.result(drive.reason, drive.action)
            drive = self.nav.step(now, self.position(nav), nav.facing)
        return self.result('Fugindo: '+drive.reason, drive.action)

    # ------------------------------------------------------------ vendedor e banco
    def services(self):
        kinds = []
        if self.s.use_vendor and self.route.vendor is not None:
            kinds.append('vendor')
        if self.s.use_mail and getattr(self.route, 'mail', None) is not None:
            kinds.append('mail')
        if self.s.use_bank and getattr(self.route, 'bank', None) is not None:
            kinds.append('bank')
        return kinds

    def vendor_problem(self, nav):
        """Motivo para não ir ao vendedor/banco (None = pode ir)."""
        kinds = self.services()
        if not kinds:
            return 'sem vendedor'
        for kind in kinds:
            info = SERVICES[kind]
            if not nav.cap(info['cap']):
                return f'Atualize o addon ({info["addon"]}) para usar o {info["name"]}.'
            if not getattr(nav, info['vk']):
                return f'{info["name"].capitalize()} sem atalho: no WoW, selecione-o e digite {info["cmd"]}.'
        return self.vendor_failed

    def bags_full(self, now, nav):
        problem = self.vendor_problem(nav)
        if problem is None:
            return self.to_vendor(now, nav, 'Bolsas cheias.')
        reason = 'Bolsas cheias.' if problem == 'sem vendedor' else f'Bolsas cheias. {problem}'
        return self.to_safe(now, nav, reason, stop_after=True)

    def to_vendor(self, now, nav, reason, queue=None):
        self.engagement = None
        self.queue = list(queue) if queue else self.services()
        return self.goto_service(now, None, reason, start=self.position(nav))

    def goto_service(self, now, prefix, reason, start=None):
        kind = self.queue[0]
        point, path = self.route.service(kind)
        if start is not None:
            # 27/12: só pelos caminhos gravados (antes: reto até o ponto seguro se estivesse a menos de 100 m).
            # 31/12: fora da rota (depois de uma luta), primeiro volta pela trilha até onde saiu dela.
            back, _ = self.way_back(start)
            self.trail, self.trail_anchor, self.return_left = [], None, []
            if back:
                self.trip = back+self.network().plan(back[-1], self.point(point))
            else:
                self.trip = self.network().plan(start, self.point(point))
            self.trip_start = tuple(start)
        else:
            self.trip = prefix+[self.point(q) for q in path]+[self.point(point)]
        self.nav.keep_moving = False
        self.nav.set_goal(self.trip[0], now)
        return self.go(SERVICES[kind]['go'], now, f'{reason} Indo ao {SERVICES[kind]["name"]}.')

    def trip_step(self, now, v, p, nav, combat):
        if combat:
            return self.defend(now, 'Atacado no caminho; defendendo.')
        going = self.phase != 'VOLTAR PARA A ROTA'
        label = f'Indo ao {SERVICES[self.queue[0]]["name"]}: ' if going else 'Voltando para a rota: '
        if getattr(self, '_trip_id', None) != id(self.trip):     # viagem nova
            self._trip_id, self.reroutes = id(self.trip), 0
            self.trip_prev = getattr(self, 'trip_start', None)
            self.trip_start = None
        drive = self.nav.step(now, self.position(nav), nav.facing)
        if drive.status == 'stuck' and self.reroute(now):
            return self.result(label+'Preso neste trecho; indo por outro caminho gravado.', drive.action)
        if drive.status in ('arrived', 'stuck'):
            self.trip_prev = self.trip.pop(0)
            if not self.trip:
                if going and self.queue[0] == 'mail':
                    self.sell = {'kind': 'mail', 'stage': 'clear', 'at': now, 'tries': 0, 'pressed': None,
                                 'batches': 0, 'free0': p.free_bags}
                    return self.release(now, 'CORREIO', 'Na caixa de correio; abrindo.')
                if going:
                    kind = self.queue[0]
                    self.sell = {'kind': kind, 'stage': 'target', 'at': now, 'tries': 0, 'pressed': None,
                                 'free0': p.free_bags}
                    return self.release(now, SERVICES[kind]['act'], f'Ao lado do {SERVICES[kind]["name"]}; selecionando.')
                return self.start_patrol(now, nav, f'De volta à rota ({self.summary()}).', release=True)
            self.nav.set_goal(self.trip[0], now)
            if drive.action:
                return self.result(label+drive.reason, drive.action)
            drive = self.nav.step(now, self.position(nav), nav.facing)
        return self.result(label+drive.reason, drive.action)

    MAX_REROUTES = 15

    def reroute(self, now):
        """31/12: ficou um tempão preso numa parede indo ao vendedor: o mapa ligava dois caminhos que
        passam perto um do outro, mas com parede no meio, e ele pulava de ponto em ponto do outro lado.
        Agora o trecho onde prendeu fica bloqueado e ele refaz o caminho a partir do último ponto
        aonde chegou (por onde ele já passou)."""
        prev = getattr(self, 'trip_prev', None)
        if prev is None or not self.trip or self.reroutes >= self.MAX_REROUTES:
            return False
        net = self.network()
        if not net.block(prev, self.trip[0]):
            return False
        new = net.plan(prev, self.trip[-1], from_node=net.node_at(prev))
        if len(new) < 2:
            net.unguess()
            new = net.plan(prev, self.trip[-1], from_node=net.node_at(prev))
        if len(new) < 2:
            return False                     # sem outro caminho: segue como antes (pula o ponto)
        self.trip, self.reroutes = new, self.reroutes+1
        self._trip_id = id(self.trip)
        self.nav.set_goal(self.trip[0], now)
        return True

    def craft_ready(self, nav):
        return (self.s.use_craft and nav.cap(ns.CRAFT) and nav.craft_vk
                and not nav.craft(ns.NOTHING_TO_CRAFT))

    def craft_done(self, now, note):
        """Volta para o fim da venda (mesma conferência de bolsas e caminho de volta)."""
        self.sell = {**self.sell, 'kind': 'vendor', 'stage': 'bags', 'at': now-1.0, 'crafted': True}
        self.phase = 'VENDER'
        return self.result(note)

    def craft_step(self, now, v, p, nav, combat):
        if combat:
            return self.defend(now, 'Atacado fabricando couro; defendendo.')
        st = self.sell
        if st['stage'] == 'open':
            if nav.craft(ns.CRAFT_OPEN):
                st.update(stage='make', at=now, seq=nav.craft_seq)
                return self.result('Couraria aberta; fabricando Light Leather.', 'craft')
            if st['pressed'] is None or now-st['pressed'] > 2.0:
                if st['tries'] >= 3:
                    return self.craft_done(now, 'A janela da Couraria não abriu; seguindo sem fabricar.')
                st['tries'] += 1
                st['pressed'] = now
                return self.result(f'Abrindo a Couraria (tentativa {st["tries"]}).', 'craft')
            return self.result('Aguardando a janela da Couraria.')
        if st['stage'] == 'form':
            if p.in_form:
                return self.craft_done(now, f'{st["note"]} De volta à forma animal.')
            if now-st['pressed'] < 1.8:
                return self.result('Voltando à forma animal.')
            if st['tries'] >= 3:
                return self.sell_fail(now, 'Não consegui voltar à forma animal depois de fabricar '
                                           '(o atalho da Couraria deveria lançar a Forma de Felino).')
            st.update(tries=st['tries']+1, pressed=now)
            return self.result(f'Voltando à forma animal (tentativa {st["tries"]}).', 'craft')
        if st['stage'] == 'make':
            if nav.craft_seq != st['seq'] and (nav.craft(ns.CRAFTED) or nav.craft(ns.NOTHING_TO_CRAFT)):
                self.crafts += 1
                return self.reform(now, p, 'Fabricação concluída.')
            if now-st['at'] > 180:
                return self.reform(now, p, 'A fabricação não terminou em 3 min.')
            return self.result('Fabricando Light Leather…')
        return self.craft_done(now, 'Estado inválido na fabricação.')

    def reform(self, now, p, note):
        # 16/12: fabricar tira a forma animal; o atalho da Couraria volta para Felino antes do farm.
        if not getattr(p, 'soft_api', 0) or p.in_form:      # addon antigo ou já em forma
            return self.craft_done(now, note)
        self.sell.update(stage='form', at=now, pressed=now, tries=0, note=note)
        return self.result(f'{note} Voltando à forma animal.')

    def service_finished(self, now, p, kind, note):
        """Fim de um serviço: segue para o próximo da fila ou volta para a rota."""
        self.queue.pop(0)
        point, path = self.route.service(kind)
        back = [self.point(q) for q in reversed(path)]+[self.point(self.route.safe)]
        if self.queue:
            return self.goto_service(now, None, note, start=self.point(point))
        if self.ending:
            return self.go(SERVICES[kind]['name'].upper(), now, f'{note} Sessão encerrada aqui. {self.summary()}.',
                           stop=True)
        if p.free_bags <= 1:
            return self.sell_fail(now, 'As bolsas continuam cheias (só sobrou o que não se vende nem se guarda).')
        self.trip = back
        self.nav.set_goal(self.trip[0], now)
        return self.go('VOLTAR PARA A ROTA', now, f'{note} {p.free_bags} espaços livres; voltando para a rota.')

    def mail_step(self, now, v, p, nav, combat):
        if combat:
            return self.defend(now, 'Atacado no correio; defendendo.')
        st = self.sell
        if nav.mail(ns.MAIL_ERROR):
            return self.mail_fail(now, p, 'O correio falhou: confira o nome com /stf correio Nome Sobrenome no WoW.')
        if st['stage'] == 'clear':
            # O macro fechado é /cleartarget: sem alvo, a Tecla de interação pega a caixa de correio.
            st.update(stage='open', at=now, pressed=None, tries=0)
            return self.result('Limpando o alvo para a Tecla de interação achar a caixa.', 'mail')
        if st['stage'] == 'open':
            if nav.mail(ns.MAIL_OPEN):
                st.update(stage='send', at=now, seq=nav.mail_seq, pressed=None)
                return self.result('Correio aberto; enviando couro e tecido.')
            if getattr(p, 'soft_api', 0) and not st.get('blind'):
                # 0.7.24: o addon diz se o jogo destaca algo para a Tecla de interação. Sem destaque,
                # gira de 45° em 45° até a caixa aparecer; com destaque, aperta a tecla.
                if st['pressed'] is not None and now-st['pressed'] <= 1.5:
                    return self.result('Aguardando a caixa de correio abrir.')
                if now-st.get('armed', st['at']) > 12:
                    st['armed'] = now        # o addon desliga a Tecla de interação após 15 s
                    return self.result('Religando a Tecla de interação para a caixa.', 'mail')
                if p.soft_interact:
                    if st['tries'] >= 4:
                        return self.mail_fail(now, p, 'A caixa está destacada mas não abriu com a Tecla de interação.')
                    st.update(tries=st['tries']+1, pressed=now)
                    return self.result(f'Caixa destacada pelo jogo; abrindo (tentativa {st["tries"]}).', 'interact')
                if now-st.get('turn_at', -9) < .5:
                    return self.result('Procurando a caixa de correio.')
                seek = st.get('seek', 0)
                if seek >= 8:
                    st.update(blind=True, tries=0, pressed=None)
                    return self.result('O jogo não destacou a caixa em volta; tentando às cegas.')
                st.update(seek=seek+1, turn_at=now)
                return self.result(f'Caixa não destacada; girando para procurar ({seek+1}/8).', 'turn_left:0.25')
            if st['pressed'] is None or now-st['pressed'] > 1.5:
                # Tenta de frente; se não abrir, vira um pouco para cada lado (leque cada vez maior).
                sweep = [None, 'turn_left:0.12', 'turn_right:0.24', 'turn_left:0.36', 'turn_right:0.48',
                         'turn_left:0.60']
                if st['tries'] >= len(sweep):
                    return self.mail_fail(now, p, 'Não consegui abrir a caixa de correio. Grave o ponto do correio '
                                          'colado na caixa (a até 2 passos dela).')
                turn = sweep[st['tries']]
                if turn and not st.get('turned'):
                    st['turned'] = True
                    return self.result('A caixa não abriu; virando um pouco.', turn)
                st.update(turned=False, tries=st['tries']+1, pressed=now)
                return self.result(f'Abrindo a caixa de correio (tentativa {st["tries"]}).', 'interact')
            return self.result('Aguardando a caixa de correio abrir.')
        if st['stage'] == 'send':
            if (not nav.mail(ns.MAIL_OPEN) and not nav.mail(ns.MAIL_DONE) and st['pressed'] is not None
                    and nav.mail_seq != st['seq']):
                # 13/12: lote confirmado e a caixa fechada pelo addon: reabre e manda o próximo,
                # até acabar o couro (o 2º envio na mesma janela ficava sem resposta).
                if st['batches'] >= 12:
                    return self.mail_fail(now, p, 'Muitos envios seguidos.')
                st.update(stage='open', at=now, pressed=None, tries=0, seek=0, blind=False, armed=-99.0,
                          seq=nav.mail_seq)
                return self.result(f'Lote {st["batches"]} enviado; reabrindo a caixa para o próximo.')
            if not nav.mail(ns.MAIL_OPEN) and not nav.mail(ns.MAIL_DONE) and now-st['at'] > 1.0:
                # A caixa fechou (ou nunca abriu de verdade): volta a abrir antes de enviar.
                st.update(stage='open', at=now, pressed=None, tries=st.get('reopen', 0), seek=0, blind=False, armed=-99.0)
                st['reopen'] = st.get('reopen', 0)+2
                return self.result('A caixa de correio não está aberta; abrindo de novo.')
            if nav.mail(ns.MAIL_DONE):
                self.mails += 1
                return self.service_finished(now, p, 'mail', 'Couro enviado pelo correio.')
            if st['pressed'] is None or (nav.mail_seq != st['seq'] and not nav.mail(ns.MAIL_SENDING)):
                if st['batches'] >= 12:
                    return self.mail_fail(now, p, 'Muitos envios seguidos.')
                if st['pressed'] is not None:
                    # 12/12: o 2º envio saiu 1 s depois do 1º e o servidor não respondeu. Espera um pouco.
                    st.setdefault('changed', now)
                    if now-st['changed'] < MAIL_NEXT_BATCH:
                        return self.result('Envio confirmado; preparando o próximo.')
                st.pop('changed', None)
                st.update(batches=st['batches']+1, pressed=now, seq=nav.mail_seq)
                return self.result(f'Enviando pelo correio (envio {st["batches"]}).', 'mail')
            if now-st['pressed'] > 15:
                return self.mail_fail(now, p, 'O envio pelo correio não respondeu em 15 s.')
            return self.result('Aguardando o correio confirmar o envio.')
        return self.sell_fail(now, 'Estado inválido no correio.')

    def mail_fail(self, now, p, reason):
        """12/12: falha no correio não para o farm. Se as bolsas têm espaço, volta para a rota
        pelo mesmo caminho e tenta de novo na próxima ida."""
        st = self.sell or {}
        if p.free_bags > st.get('free0', p.free_bags)+1:
            self.mails += 1             # parte do couro saiu, mesmo sem confirmação
            reason += ' Parte do couro saiu da bolsa.'
        if self.errand or p.free_bags <= 1:
            return self.sell_fail(now, reason)      # bolsas cheias: farmar não adianta
        return self.service_finished(now, p, 'mail', f'{reason} Seguindo sem o correio.')

    def sell_fail(self, now, reason):
        self.vendor_failed = reason
        name = SERVICES[self.sell['kind']]['name'] if self.sell else 'vendedor'
        return self.go(name.upper(), now, f'{reason} Parado no {name}. {self.summary()}.', stop=True)

    def sell_step(self, now, v, p, nav, combat):
        if combat:
            return self.defend(now, 'Atacado no NPC; defendendo.')
        st = self.sell
        kind = st['kind']
        info = SERVICES[kind]
        state = nav.vendor if kind == 'vendor' else nav.bank
        seq = nav.vendor_seq if kind == 'vendor' else nav.bank_seq
        if state(ns.SELL_BLOCKED if kind == 'vendor' else ns.BANK_BLOCKED):
            return self.sell_fail(now, f'O WoW bloqueou o addon no {info["name"]}.')
        if st['stage'] == 'target':
            # Só aceita o alvo depois de apertar o macro: o alvo amigável anterior pode ser o outro NPC.
            if st['pressed'] is not None and now-st['pressed'] > .3 and p.flag(1) and not p.flag(2) and not p.flag(4):
                st.update(stage='open', at=now, tries=0)
                return self.result(f'{info["name"].capitalize()} selecionado; abrindo a janela.', 'interact')
            if st['pressed'] is None or now-st['pressed'] > 1.2:
                if st['tries'] >= 3:
                    return self.sell_fail(now, f'Não consegui selecionar o {info["name"]} (confira {info["cmd"]} no WoW).')
                st['tries'] += 1
                st['pressed'] = now
                return self.result(f'Selecionando o {info["name"]} (tentativa {st["tries"]}).', info['action'])
            return self.result(f'Aguardando o {info["name"]} ficar selecionado.')
        if st['stage'] == 'open':
            if state(ns.MERCHANT_OPEN if kind == 'vendor' else ns.BANK_OPEN):
                st.update(stage='working', at=now, seq=seq)
                return self.result(f'Janela aberta; o addon está {info["doing"]}.')
            if now-st['at'] > 6 and st['tries'] < 1:
                st.update(tries=1, at=now)
                return self.result('A janela não abriu; tentando de novo.', 'interact')
            if now-st['at'] > 6:
                return self.sell_fail(now, f'A janela do {info["name"]} não abriu (confira a tecla de Interagir com o alvo).')
            return self.result(f'Aguardando a janela do {info["name"]} abrir.')
        if st['stage'] == 'working':
            finished = state(ns.SOLD if kind == 'vendor' else ns.DEPOSITED) and seq != st['seq']
            if kind == 'vendor' and not nav.vendor(ns.AUTO_SELL):
                finished = True
            if finished:
                if kind == 'bank' and nav.bank(ns.BANK_FULL):
                    return self.sell_fail(now, 'O banco está cheio.')
                st.update(stage='bags', at=now, sold=nav.sold_count)
                if kind == 'vendor':
                    self.sales += 1
                else:
                    self.deposits += 1
                return self.result(f'{info["done"]}; conferindo as bolsas.')
            if now-st['at'] > 40:
                return self.sell_fail(now, f'O {info["name"]} não terminou em 40 s.')
            return self.result(f'{info["doing"].capitalize()}…')
        if st['stage'] == 'bags':
            if now-st['at'] < 1.0:
                return self.result('Aguardando as bolsas atualizarem.')
            if kind == 'vendor' and not st.get('crafted') and self.craft_ready(nav):
                self.sell = {**st, 'kind': 'craft', 'stage': 'open', 'at': now, 'tries': 0, 'pressed': None,
                             'seq': nav.craft_seq}
                return self.go('FABRICAR', now, 'Fabricando Light Leather com os Ruined Leather Scraps.')
            self.queue.pop(0)
            point, path = self.route.service(kind)
            back = [self.point(q) for q in reversed(path)]+[self.point(self.route.safe)]
            if kind == 'vendor' and not st['sold'] and p.free_bags <= st['free0'] and p.free_bags <= self.s.sell_below:
                if self.queue:
                    return self.goto_service(now, back, 'O vendedor não vendeu nada.')
                # Sem isso ele voltaria aqui logo em seguida (86 idas seguidas no teste de 22/11).
                return self.sell_fail(now, 'Nada foi vendido e as bolsas continuam cheias (se havia itens cinzas, atualize o addon).')
            if self.queue:
                return self.goto_service(now, back, f'{info["done"]}.')
            if self.ending:
                return self.go(info['name'].upper(), now,
                               f'{info["done"]}. Sessão encerrada aqui. {self.summary()}.', stop=True)
            if p.free_bags <= 1:
                return self.sell_fail(now, 'As bolsas continuam cheias (só sobrou o que não se vende nem se guarda).')
            self.trip = back
            self.nav.set_goal(self.trip[0], now)
            return self.go('VOLTAR PARA A ROTA', now, f'{info["done"]}. {p.free_bags} espaços livres; voltando para a rota.')
        return self.sell_fail(now, 'Estado inválido no NPC.')

    def to_safe(self, now, nav, reason, stop_after=False):
        self.after_safe = reason
        self.engagement = None
        decision = self.flee(now, nav, reason+' Voltando ao ponto seguro.')
        # 27/12: ida tranquila ao ponto seguro: pelos caminhos gravados, nunca reto pela parede.
        self.flee_path = self.network().plan(self.position(nav), self.point(self.route.safe))
        self.nav.set_goal(self.flee_path[0], now)
        self.phase = 'VOLTAR AO PONTO SEGURO'
        return Decision(self.phase, decision.reason, decision.action, False)

    def safe_step(self, now, v, nav, combat):
        if combat:
            return self.defend(now, 'Atacado no caminho; defendendo.')
        drive = self.nav.step(now, self.position(nav), nav.facing)
        if drive.status in ('arrived', 'stuck'):
            self.flee_path.pop(0)
            if not self.flee_path:
                drive = self.nav.stop()
                return self.go('PONTO SEGURO', now, f'{self.after_safe} Parado no ponto seguro. {self.summary()}.',
                               drive.action, stop=True)
            self.nav.set_goal(self.flee_path[0], now)
        return self.result('Indo ao ponto seguro: '+drive.reason, drive.action)
