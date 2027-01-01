"""Rotas e condução por teclado (virar e andar), sem prever coordenadas de tela.

Convenção interna: x = norte, y = oeste (jardas); direção 0 = norte, ângulo
crescendo no sentido anti-horário, então o vetor de frente é (cos, sin).
Como a convenção real do cliente pode diferir, AxisCalibration observa o
deslocamento enquanto o personagem anda para frente e escolhe, entre as 8
combinações de troca/inversão de eixos, a que bate com a direção informada.
"""
from dataclasses import dataclass, field, asdict
import json
import math
from pathlib import Path

from .nav_strip import angle_diff

TURN_RATE = math.pi          # rad/s ao segurar a tecla de virar (padrão do jogo)
ARRIVE = 3.0                 # jardas
SPACING = 8.0                # distância entre pontos gravados


def distance(a, b):
    return math.hypot(a[0]-b[0], a[1]-b[1])


def bearing(src, dst):
    return math.atan2(dst[1]-src[1], dst[0]-src[0]) % (2*math.pi)


# ------------------------------------------------------------- eixos
TRANSFORMS = [  # (troca, sinal_x, sinal_y)
    (False, 1, 1), (False, 1, -1), (False, -1, 1), (False, -1, -1),
    (True, 1, 1), (True, 1, -1), (True, -1, 1), (True, -1, -1),
]


def transform(point, mode):
    swap, sx, sy = TRANSFORMS[mode]
    x, y = (point[1], point[0]) if swap else (point[0], point[1])
    return (sx*x, sy*y)


class AxisCalibration:
    """Coleta (deslocamento, direção) andando reto e escolhe o modo de eixos."""

    def __init__(self):
        self.samples = []
        self.last = None

    def add(self, position, facing, moving):
        if self.last is not None and moving:
            delta = (position[0]-self.last[0][0], position[1]-self.last[0][1])
            if math.hypot(*delta) >= 1.0 and abs(angle_diff(facing, self.last[1])) < .05:
                self.samples.append((delta, facing))
                self.last = (position, facing)
                return
        if self.last is None or not moving or abs(angle_diff(facing, self.last[1])) >= .05:
            self.last = (position, facing)

    def spread(self):
        facings = [f for _, f in self.samples]
        return max((abs(angle_diff(a, b)) for a in facings for b in facings), default=0.0)

    def result(self):
        # Uma direção só não separa os espelhamentos: exige ao menos ~45° entre amostras.
        if len(self.samples) < 2 or self.spread() < .75:
            return None, None
        best, best_error = None, None
        for mode in range(8):
            errors = [abs(angle_diff(bearing((0, 0), transform(d, mode)), f)) for d, f in self.samples]
            error = sum(errors)/len(errors)
            if best_error is None or error < best_error:
                best, best_error = mode, error
        return (best, best_error) if best_error < .35 else (None, best_error)


# ------------------------------------------------------------- rota
@dataclass
class Route:
    name: str = 'rota'
    map_id: int = 0
    waypoints: list = field(default_factory=list)
    safe: list = None
    loop: bool = True
    axis: int = None
    vendor: list = None          # ponto ao lado do vendedor (opcional)
    vendor_path: list = field(default_factory=list)   # caminho gravado do ponto seguro até o vendedor
    bank: list = None            # ponto ao lado do banqueiro (opcional, pode ser em outra zona)
    bank_path: list = field(default_factory=list)
    mail: list = None            # ponto em frente à caixa de correio (opcional)
    mail_path: list = field(default_factory=list)

    def service(self, kind):
        """(ponto, caminho) do vendedor ('vendor') ou do banco ('bank')."""
        return getattr(self, kind), getattr(self, kind+'_path')

    def save(self, directory):
        path = Path(directory)/'rotas'/f'{safe_name(self.name)}.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(path)
        return path

    @classmethod
    def load(cls, path):
        data = json.loads(Path(path).read_text(encoding='utf-8'))
        route = cls(**{k: data.get(k) for k in ('name', 'map_id', 'waypoints', 'safe', 'loop', 'axis')})
        route.waypoints = [tuple(map(float, p)) for p in route.waypoints or []]
        route.safe = tuple(map(float, route.safe)) if route.safe else None
        for kind in ('vendor', 'bank', 'mail'):
            setattr(route, kind, tuple(map(float, data[kind])) if data.get(kind) else None)
            setattr(route, kind+'_path', [tuple(map(float, p)) for p in data.get(kind+'_path') or []])
        route.loop = bool(route.loop) if route.loop is not None else True
        route.validate()
        return route

    def validate(self):
        if len(self.waypoints) < 2:
            raise ValueError('A rota precisa de pelo menos 2 pontos.')
        if self.safe is None:
            raise ValueError('Marque o ponto seguro da rota.')
        for a, b in zip(self.waypoints, self.waypoints[1:]):
            if distance(a, b) > 80:
                raise ValueError('Dois pontos da rota estão a mais de 80 jardas; grave de novo andando.')
        for kind, label in (('vendor', 'vendedor'), ('bank', 'banco'), ('mail', 'correio')):
            point, path = self.service(kind)
            if point is None:
                continue
            trip = [self.safe]+list(path)+[point]
            for a, b in zip(trip, trip[1:]):
                if distance(a, b) > 80:
                    raise ValueError(f'O caminho até o {label} tem um salto de mais de 80 jardas; '
                                     'grave de novo começando no ponto seguro.')

    def nearest(self, position):
        return min(range(len(self.waypoints)), key=lambda i: distance(position, self.waypoints[i]))

    def path(self, start, goal):
        """Índices do caminho mais curto pela rota (circular se loop)."""
        n = len(self.waypoints)
        forward = list(range(start, goal+1)) if goal >= start else (
            list(range(start, n))+list(range(0, goal+1)) if self.loop else list(range(start, goal-1, -1)))
        backward = list(range(start, goal-1, -1)) if goal <= start else (
            list(range(start, -1, -1))+list(range(n-1, goal-1, -1)) if self.loop else forward)
        def length(seq):
            return sum(distance(self.waypoints[a], self.waypoints[b]) for a, b in zip(seq, seq[1:]))
        return forward if length(forward) <= length(backward) else backward

    def path_to_safe(self, position):
        start = self.nearest(position)
        goal = self.nearest(self.safe)
        points = [self.waypoints[i] for i in self.path(start, goal)]
        if distance(position, self.safe) < distance(position, points[0]):
            return [self.safe]
        return points+[self.safe]


def safe_name(name):
    clean = ''.join(c if c.isalnum() or c in '-_' else '-' for c in name.strip())[:40]
    return clean or 'rota'


class RouteRecorder:
    def __init__(self, name='rota', spacing=SPACING):
        self.route = Route(name=name)
        self.spacing = spacing

    def add(self, position, map_id=0):
        if self.route.map_id and map_id and map_id != self.route.map_id:
            raise ValueError('Você mudou de mapa durante a gravação. Grave uma rota por mapa.')
        self.route.map_id = self.route.map_id or map_id
        if not self.route.waypoints or distance(position, self.route.waypoints[-1]) >= self.spacing:
            self.route.waypoints.append((round(position[0], 1), round(position[1], 1)))
            return True
        return False

    def mark_safe(self, position):
        self.route.safe = (round(position[0], 1), round(position[1], 1))


def keep_services(route, old):
    """Regravar a rota com o mesmo nome não pode apagar vendedor, correio e banco (03/12).

    Os caminhos começam no ponto seguro: só são mantidos se ele não mudou (até 30 jardas).
    Devolve a lista de serviços mantidos e a de perdidos.
    """
    kept, lost = [], []
    for kind in ('vendor', 'mail', 'bank'):
        point, path = old.service(kind)
        if point is None or getattr(route, kind) is not None:
            continue
        if route.safe is not None and old.safe is not None and distance(route.safe, old.safe) <= 30:
            setattr(route, kind, point)
            setattr(route, kind+'_path', list(path))
            kept.append(kind)
        else:
            lost.append(kind)
    return kept, lost


class VendorRecorder:
    """Grava o caminho do ponto seguro até o vendedor ou o banco (andando, como a rota).

    Pode atravessar zonas (ex.: Barrens -> Orgrimmar): a posição do addon é a do continente.
    """

    def __init__(self, route, spacing=SPACING, kind='vendor'):
        if route.safe is None:
            raise ValueError('Marque o ponto seguro antes de gravar o caminho.')
        self.route = route
        self.spacing = spacing
        self.kind = kind
        self.points = []

    def start_check(self, position):
        far = distance(position, self.route.safe)
        if far > 300:
            raise ValueError(f'Você está longe da rota "{self.route.name}" ({far:.0f} jardas do ponto seguro dela). '
                             'Para outra região: grave e salve a rota nova primeiro; ela fica escolhida em '
                             '"Rota para farmar" e aí você grava o vendedor e o correio dela.')
        if far > 30:
            raise ValueError(f'Comece no ponto seguro da rota "{self.route.name}" (você está a {far:.0f} jardas dele).')

    def add(self, position, map_id=0):
        if not self.points and not getattr(self, 'checked', False):
            self.start_check(position)
            self.checked = True
        last = self.points[-1] if self.points else self.route.safe
        if distance(position, last) >= self.spacing:
            self.points.append((round(position[0], 1), round(position[1], 1)))
            return True
        return False

    def finish(self, position):
        setattr(self.route, self.kind+'_path', list(self.points))
        setattr(self.route, self.kind, (round(position[0], 1), round(position[1], 1)))
        self.route.validate()
        return self.route


# ------------------------------------------------------------- condutor
@dataclass(frozen=True)
class Drive:
    action: str = None       # 'fwd_down', 'fwd_up', 'turn_left:0.25', 'turn_right:0.25', 'jump'
    reason: str = ''
    status: str = 'moving'   # 'moving', 'arrived', 'stuck'


class Navigator:
    """Leva o personagem até um ponto: vira com A/D e anda com W segurado."""

    def __init__(self, arrive=ARRIVE):
        self.arrive = arrive
        self.keep_moving = False     # fuga: vira sem soltar o W
        self.forward = False
        self.turn_rate = TURN_RATE
        self.pending_turn = None     # (facing_antes, duração, sinal)
        self.goal = None
        self.best = None
        self.progress_at = None
        self.unstick = 0
        self.busy_until = 0.0

    def set_goal(self, goal, now):
        if goal != self.goal:
            self.goal = tuple(goal)
            self.best = None
            self.progress_at = now
            self.unstick = 0

    def learn_turn(self, facing):
        if self.pending_turn is None:
            return
        before, duration, sign = self.pending_turn
        self.pending_turn = None
        turned = angle_diff(facing, before)*sign
        if duration >= .08 and turned > .05:
            rate = turned/duration
            if .5*TURN_RATE <= rate <= 2*TURN_RATE:
                self.turn_rate = .7*self.turn_rate+.3*rate

    def step(self, now, position, facing):
        self.learn_turn(facing)
        if now < self.busy_until:
            return Drive(None, 'Aguardando o efeito do último comando.')
        dist = distance(position, self.goal)
        if dist <= self.arrive:
            return Drive(None, 'Ponto alcançado.', 'arrived')
        if self.best is None or dist < self.best-.5:
            self.best, self.progress_at, self.unstick = dist, now, 0 if self.best is None else self.unstick
        delta = angle_diff(bearing(position, self.goal), facing)
        if self.forward and now-self.progress_at > 2.0:
            self.unstick += 1
            self.progress_at = now
            if self.unstick == 1:
                return Drive('jump', 'Sem avançar há 2 s; pulando o obstáculo.')
            if self.unstick == 2:
                self.busy_until = now+.6
                return self.turn(facing, math.pi/3, now, 'Ainda preso; contornando pela esquerda.')
            self.forward = False
            return Drive('fwd_up', 'Preso neste trecho; pulando para o próximo ponto.', 'stuck')
        if abs(delta) > 1.2 and self.forward and not self.keep_moving:
            self.forward = False
            return Drive('fwd_up', 'Curva fechada; parando para virar.')
        if abs(delta) > .15 and (not self.forward or abs(delta) > .35):
            return self.turn(facing, delta, now, f'Virando {math.degrees(abs(delta)):.0f}° para o próximo ponto.')
        if not self.forward:
            self.forward = True
            self.progress_at = now
            return Drive('fwd_down', 'Andando para o próximo ponto.')
        return Drive(None, f'Andando; faltam {dist:.0f} jardas.')

    def turn(self, facing, delta, now, reason):
        duration = round(min(abs(delta)/self.turn_rate, .6), 2)
        self.pending_turn = (facing, duration, 1 if delta > 0 else -1)
        self.busy_until = now+duration+.05
        return Drive(('turn_left:' if delta > 0 else 'turn_right:')+f'{duration:.2f}', reason)

    def stop(self):
        if self.forward:
            self.forward = False
            return Drive('fwd_up', 'Parando o movimento.')
        return Drive(None, 'Parado.')


# ------------------------------------------------------------------ caminhos conhecidos (27/12)
JOIN = 6.0          # pontos de caminhos diferentes a até 6 m viram um cruzamento


class PathNetwork:
    """27/12: em trechos sem caminho gravado o urso ia em linha reta e prendia nas paredes (foto do
    gato preso no muro). Agora tudo o que foi gravado — a rota, o ponto seguro e os caminhos do
    vendedor, do correio e do banco — vira um mapa de ruas, e a viagem segue só por ele, como um GPS.
    Em linha reta, só o pedaço até entrar no caminho conhecido mais próximo."""

    def __init__(self, route, point=lambda p: p):
        self.nodes, self.adj = [], {}
        self.blocked = set()                 # 31/12: trechos onde ele ficou preso (parede no meio)
        wps = [self._node(point(q)) for q in route.waypoints]
        self._line(wps, closed=route.loop)
        safe = None
        if route.safe:
            safe = self._node(point(route.safe))
            if wps:
                self._edge(safe, min(wps, key=lambda i: distance(self.nodes[i], self.nodes[safe])))
        for kind in ('vendor', 'mail', 'bank'):
            spot = getattr(route, kind, None)
            if spot is None:
                continue
            ids = [self._node(point(q)) for q in (getattr(route, kind+'_path', None) or [])]+[self._node(point(spot))]
            self._line(([safe] if safe is not None else [])+ids)
        self.joins = set()                   # ligações automáticas entre caminhos que passam perto
        for i in range(len(self.nodes)):
            for j in range(i+1, len(self.nodes)):
                if j not in self.adj[i] and distance(self.nodes[i], self.nodes[j]) <= JOIN:
                    self._edge(i, j)
                    self.joins.add(frozenset((i, j)))

    def _node(self, p):
        self.nodes.append((float(p[0]), float(p[1])))
        self.adj[len(self.nodes)-1] = {}
        return len(self.nodes)-1

    def _edge(self, a, b):
        if a == b:
            return
        d = distance(self.nodes[a], self.nodes[b])
        self.adj[a][b] = self.adj[b][a] = d

    def _line(self, ids, closed=False):
        for a, b in zip(ids, ids[1:]):
            self._edge(a, b)
        if closed and len(ids) > 2:
            self._edge(ids[-1], ids[0])

    def nearest(self, p):
        return min(range(len(self.nodes)), key=lambda i: distance(self.nodes[i], p))

    def node_at(self, p, tol=1.0):
        if not self.nodes:
            return None
        i = self.nearest(p)
        return i if distance(self.nodes[i], p) <= tol else None

    def block(self, p, q):
        """Marca o trecho p→q como impossível (ficou preso nele). True se era um trecho do mapa."""
        a, b = self.node_at(p), self.node_at(q)
        if a is None or b is None or a == b or b not in self.adj[a]:
            return False
        key = frozenset((a, b))
        if key in self.blocked:
            return False
        self.blocked.add(key)
        self.guessed = set()
        if key in self.joins:
            # Dois caminhos que correm lado a lado com parede no meio: as outras ligações automáticas
            # ali perto quase sempre atravessam a mesma parede. Bloqueia junto (desfaz se faltar caminho).
            ends = (self.nodes[a], self.nodes[b])
            for other in self.joins-self.blocked:
                i, j = tuple(other)
                if min(distance(self.nodes[i], e) for e in ends) <= self.NEAR_WALL:
                    self.guessed.add(other)
            self.blocked |= self.guessed
        return True

    NEAR_WALL = 25.0

    def unguess(self):
        """Desfaz os bloqueios por tabela (ficou sem caminho); mantém só o trecho onde prendeu."""
        self.blocked -= getattr(self, 'guessed', set())
        self.guessed = set()

    def plan(self, start, goal, from_node=None):
        """Pontos até goal andando só pelos caminhos conhecidos (Dijkstra), sem os trechos bloqueados.
        Com from_node, sai desse ponto do mapa (ele sabe chegar lá) em vez do mais perto de start."""
        import heapq
        if not self.nodes:
            return [goal]
        a, b = (self.nearest(start) if from_node is None else from_node), self.nearest(goal)
        best, prev, todo = {a: 0.0}, {}, [(0.0, a)]
        while todo:
            d, i = heapq.heappop(todo)
            if i == b:
                break
            if d > best.get(i, 1e18):
                continue
            for j, w in self.adj[i].items():
                if frozenset((i, j)) in self.blocked:
                    continue
                if d+w < best.get(j, 1e18):
                    best[j], prev[j] = d+w, i
                    heapq.heappush(todo, (d+w, j))
        if b not in best:
            return [goal]                    # sem ligação conhecida: o único jeito é direto
        path, i = [b], b
        while i != a:
            i = prev[i]
            path.append(i)
        pts = [self.nodes[i] for i in reversed(path)]
        # Já depois do primeiro ponto (no meio do trecho)? Segue direto para o seguinte.
        if from_node is None and len(pts) > 1 and distance(start, pts[1]) < distance(pts[0], pts[1]):
            pts.pop(0)
        if distance(pts[-1], goal) > 0.5:
            pts.append(tuple(goal))
        return pts
