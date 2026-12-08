"""Pesca: acha a SUA boia (pena vermelha) e percebe a fisgada só pela imagem.

Como funciona
1. Antes de lançar, o app tira uma foto da água.
2. Depois do lançamento, compara: um grupo de pixels vermelhos que NÃO existia na
   foto (e continua no mesmo lugar por dois quadros) é candidato a boia. Boias de
   outros jogadores que já estavam na água ficam de fora.
3. O executor confirma passando o mouse por cima: o cursor do WoW só muda em cima
   da boia que é sua (fishui.py).
4. Observa um quadradinho em volta da boia. Na fisgada ela desce, afunda ou
   respinga. Se a imagem inteira em volta muda (alguém passou na frente), não conta.

O addon não sabe onde a boia está: a WoW API não entrega objetos do mundo.
Tudo é feito com Pillow (sem numpy).
"""
from dataclasses import dataclass
from statistics import median
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageStat

# Área padrão onde a boia pode cair (frações da janela). O usuário pode marcar a sua.
DEFAULT_AREA = (0.15, 0.20, 0.85, 0.72)
# Vermelho da pena em HSV do Pillow (0-255). Valor mínimo baixo: ao entardecer a
# pena fica vermelho-escura (medido num print real: R entre 41 e 54).
HUE_LOW, HUE_HIGH, MIN_SAT, MIN_VAL = 13, 244, 100, 32
REDUCE = 4            # a busca é feita numa imagem 4x menor (rápida)
NEW_SHARE = 0.5       # pelo menos metade do vermelho do candidato precisa ser novo
SAME_PLACE = 14       # px: candidato precisa reaparecer perto disso no quadro seguinte
# 08/12: as boias caíam na borda de cima da área marcada e ficavam cortadas. A busca olha um pouco
# além da área (mais para cima, onde a boia cai quando vai longe) e alarga quando não acha.
# (cima, lados, baixo) em frações da janela, por nível de busca.
MARGINS = ((0.08, 0.03, 0.02), (0.16, 0.08, 0.05), (0.26, 0.15, 0.08))
AVOID_KEEP = 25.0     # s: lugar de jogador/NPC parado evitado nos próximos lançamentos
# Fisgada (medido na sessão real de 06/12, 24 lançamentos):
#   balanço normal da boia: desce 3-9 px e perde 4-25% do vermelho;
#   fisgada de verdade: desce 33-42 px e perde 55-92% do vermelho.
MIN_DIP = 15          # px que a boia precisa descer (com sensibilidade 1)
DIP_KEEP = 0.80       # descendo, ainda precisa ter perdido pelo menos 20% do vermelho
SUNK = 0.60           # sobrou menos que isso do vermelho = afundou


def red_mask(image):
    """Máscara L (0/255) dos pixels vermelhos."""
    h, s, v = image.convert('RGB').convert('HSV').split()
    hue = h.point(lambda x: 255 if x <= HUE_LOW or x >= HUE_HIGH else 0)
    sat = s.point(lambda x: 255 if x >= MIN_SAT else 0)
    val = v.point(lambda x: 255 if x >= MIN_VAL else 0)
    return ImageChops.multiply(ImageChops.multiply(hue, sat), val)


def area_box(size, area=DEFAULT_AREA):
    width, height = size
    x1, y1, x2, y2 = area
    if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1):
        raise ValueError('Área da água inválida.')
    return (int(width*x1), int(height*y1), int(width*x2), int(height*y2))


def search_box(size, area=DEFAULT_AREA, level=0):
    """Área marcada + margem do nível de busca, sem passar das bordas nem descer até as barras."""
    width, height = size
    x1, y1, x2, y2 = area_box(size, area)
    up, side, down = MARGINS[max(0, min(level, len(MARGINS)-1))]
    return (max(0, int(x1-width*side)), max(int(height*0.02), int(y1-height*up)),
            min(width, int(x2+width*side)), min(int(height*0.82), max(y2, int(y2+height*down))))


def area_from_box(size, box):
    """Converte um retângulo em pixels (seleção do usuário) em frações da janela."""
    width, height = size
    x1, y1, x2, y2 = box
    if x2-x1 < width*0.05 or y2-y1 < height*0.05:
        raise ValueError('Marque uma área maior: toda a água onde a sua boia pode cair.')
    area = (round(x1/width, 4), round(y1/height, 4), round(x2/width, 4), round(y2/height, 4))
    area_box(size, area)
    return area


def blob_stats(mask):
    """Contagem, centro e altura dos pixels acesos de uma máscara pequena."""
    width = mask.width
    count = sx = sy = 0
    top = bottom = None
    for index, value in enumerate(mask.tobytes()):
        if value:
            x, y = index % width, index // width
            count += 1
            sx += x
            sy += y
            top = y if top is None else top
            bottom = y
    if not count:
        return 0, None, None, 0
    return count, sx/count, sy/count, bottom-top+1


def lit(mask):
    return sum(1 for value in mask.tobytes() if value)


@dataclass
class Bobber:
    x: float          # centro, em pixels da janela
    y: float
    half: int         # metade do lado do quadrado observado
    pixels: int       # pixels vermelhos novos quando foi achada
    score: float = 0.0

    @property
    def box(self):
        return (int(self.x-self.half), int(self.y-self.half), int(self.x+self.half), int(self.y+self.half))


class BobberDetector:
    """Acha a boia e avisa a fisgada. Sensibilidade 1.0 = padrão; 1.5 = mais sensível."""

    def __init__(self, area=DEFAULT_AREA, sensitivity=1.0, min_pixels=8):
        if not 0.3 <= float(sensitivity) <= 3:
            raise ValueError('Sensibilidade precisa ficar entre 0,3 e 3.')
        self.area = tuple(area or DEFAULT_AREA)
        area_box((100, 100), self.area)
        self.sensitivity = float(sensitivity)
        self.min_pixels = int(min_pixels)
        self.confirm_frames = 1      # quadros seguidos com sinal de fisgada antes de avisar
        self.avoid = []              # (x, y, até quando): jogadores/NPCs parados; vale entre lançamentos
        self.level = 0               # nível de busca (MARGINS): sobe quando a boia não é achada
        self.reset()

    def reset(self):
        self.before = None          # vermelho da água antes do lançamento (engordado)
        self.before_box = None
        self.bobber = None
        self.exclude = None         # vermelho de outras coisas perto da boia (fica fora da medida)
        self.pending = []           # candidatos do quadro anterior (precisam se repetir)
        self.rejected = []          # candidatos que o mouse mostrou não serem a sua boia
        self.samples = []
        self.base = None
        self.previous = None
        self.previous_wide = None
        self.natural = 0.0
        self.last = {}

    # ------------------------------------------------------------ 1. antes
    def begin(self, frame, now=None, forget=None):
        """Foto da água antes de apertar a tecla da pesca.

        forget: boia antiga ainda na água (relançando). Ela some ao lançar de novo; se a foto a
        guardasse, a boia nova caindo no mesmo lugar não pareceria "nova" (08/12: errava em sequência)."""
        import time
        now = time.monotonic() if now is None else now
        self.avoid = [a for a in self.avoid if a[2] > now]
        self.reset()
        self.before_box = search_box(frame.size, self.area, self.level)
        # Engorda o vermelho que já existia: boias de outros balançando não viram "novas".
        before = red_mask(frame.crop(self.before_box)).filter(ImageFilter.MaxFilter(7))
        if forget is not None:
            left, top = self.before_box[:2]
            draw = ImageDraw.Draw(before)
            h = forget.half*1.3
            draw.rectangle((forget.x-left-h, forget.y-top-h, forget.x-left+h, forget.y-top+h), fill=0)
        self.before = before

    # ------------------------------------------------------------ 2. achar
    def _candidates(self, frame, limit):
        box = self.before_box
        if frame.size[0] < box[2] or frame.size[1] < box[3]:
            raise RuntimeError('A janela do WoW mudou de tamanho durante a pesca.')
        after = red_mask(frame.crop(box))
        new = ImageChops.subtract(after, self.before)
        small = new.reduce(REDUCE).filter(ImageFilter.BoxBlur(1))
        data = small.tobytes()
        cells = sorted((i for i, v in enumerate(data) if v >= 12), key=data.__getitem__, reverse=True)[:1500]
        half = max(18, int(frame.height*0.045))
        near = max(SAME_PLACE*2, half//2)   # raio do "evitar": só em cima do jogador, não a água em volta
        marked = area_box(frame.size, self.area)
        center = frame.width/2
        found, seen = [], 0
        for index in cells:
            cx = (index % small.width)*REDUCE + REDUCE//2
            cy = (index // small.width)*REDUCE + REDUCE//2
            gx, gy = box[0]+cx, box[1]+cy
            if any(abs(gx-b.x) < half and abs(gy-b.y) < half for b in found):
                continue
            # Já descartados (vermelho de jogador/NPC ou boia de outro) não gastam a busca.
            if any(abs(gx-rx) < half and abs(gy-ry) < half for rx, ry in self.rejected) or \
                    any(abs(gx-ax) < near and abs(gy-ay) < near for ax, ay, _ in self.avoid):
                continue
            seen += 1
            if seen > 25:
                break
            crop_box = (max(0, cx-half), max(0, cy-half), min(new.width, cx+half), min(new.height, cy+half))
            count, mx, my, height = blob_stats(new.crop(crop_box))
            total = lit(after.crop(crop_box))
            if count < self.min_pixels or count < NEW_SHARE*total:
                continue
            x, y = box[0]+crop_box[0]+mx, box[1]+crop_box[1]+my
            if any(abs(x-rx) < SAME_PLACE and abs(y-ry) < SAME_PLACE for rx, ry in self.rejected):
                continue
            if any(abs(x-ax) < near and abs(y-ay) < near for ax, ay, _ in self.avoid):
                continue
            # A boia costuma cair na frente do personagem: perto do meio da tela pesa mais.
            score = count*(1-0.5*min(1, abs(x-center)/center))
            if not (marked[0] <= x <= marked[2] and marked[1] <= y <= marked[3]):
                score *= 0.8              # fora da área marcada (na margem): vale um pouco menos
            found.append(Bobber(x, y, max(half, int(height*2.2)), count, round(score, 1)))
        found.sort(key=lambda b: b.score, reverse=True)
        return found[:limit]

    def find(self, frame, limit=4):
        """Candidatos que apareceram depois do lançamento e se repetiram no mesmo lugar."""
        if self.before is None:
            raise RuntimeError('Foto da água antes do lançamento ausente.')
        current = self._candidates(frame, limit*2)
        stable = [b for b in current
                  if any(abs(b.x-p.x) < SAME_PLACE and abs(b.y-p.y) < SAME_PLACE for p in self.pending)]
        self.pending = current
        self.last = {'achou': bool(stable), 'candidatos': len(current), 'estaveis': len(stable),
                     'pixels': [b.pixels for b in stable[:limit]]}
        return stable[:limit]

    def reject(self, bobber, unit=False, now=None, keep=AVOID_KEEP):
        """O mouse passou por cima e o jogo disse que não é uma boia. Jogador/NPC (unit=True) fica
        evitado também nos próximos lançamentos, por `keep` segundos."""
        self.rejected.append((bobber.x, bobber.y))
        if unit:
            import time
            now = time.monotonic() if now is None else now
            self.avoid = [a for a in self.avoid if a[2] > now][-20:] + [(bobber.x, bobber.y, now+keep)]

    def lock(self, bobber, frame=None):
        self.bobber = bobber
        self.exclude = self._exclusion(frame, bobber) if frame is not None else None
        self.samples, self.base, self.previous, self.previous_wide = [], None, None, None
        self.natural = 0.0          # maior balanço normal já visto nesta boia (px)
        self.seen = None            # posição do vermelho no último quadro
        self.target = None          # onde clicar na fisgada
        self.hits = 0               # quadros seguidos com sinal de fisgada

    def _exclusion(self, frame, bobber):
        """Vermelho perto da boia que NÃO é ela (capa de um jogador/NPC parado, outra boia): fica fora
        da medida, senão a boia afundando quase não muda a conta."""
        h = bobber.half*2
        region = (max(0, int(bobber.x-h)), max(0, int(bobber.y-h)),
                  min(frame.width, int(bobber.x+h)), min(frame.height, int(bobber.y+h)))
        mask = red_mask(frame.crop(region))
        cx, cy = int(bobber.x-region[0]), int(bobber.y-region[1])
        seed, best = None, None
        for y in range(max(0, cy-12), min(mask.height, cy+13)):
            for x in range(max(0, cx-12), min(mask.width, cx+13)):
                if mask.getpixel((x, y)):
                    d = (x-cx)**2+(y-cy)**2
                    if best is None or d < best:
                        seed, best = (x, y), d
        if seed is None:
            return None
        ImageDraw.floodfill(mask, seed, 128, thresh=0)
        own = mask.point(lambda v: 255 if v == 128 else 0).filter(ImageFilter.MaxFilter(17))
        other = ImageChops.subtract(mask.point(lambda v: 255 if v == 255 else 0), own)
        if not other.getbbox():
            return None
        return region[0], region[1], other.filter(ImageFilter.MaxFilter(5))

    def _without_others(self, mask, left, top):
        ex = getattr(self, 'exclude', None)
        if not ex:
            return mask
        canvas = Image.new('L', mask.size, 0)
        canvas.paste(ex[2], (ex[0]-left, ex[1]-top))
        return ImageChops.subtract(mask, canvas)

    def locate(self, frame):
        """Atalho sem confirmação pelo mouse: trava no melhor candidato estável."""
        found = self.find(frame)
        if found:
            self.lock(found[0], frame)
            return self.bobber
        return None

    # ------------------------------------------------------------ 3. observar
    def _crop(self, frame, half):
        b = self.bobber
        x1, y1 = max(0, int(b.x-half)), max(0, int(b.y-half))
        x2, y2 = min(frame.width, int(b.x+half)), min(frame.height, int(b.y+half))
        if x2-x1 < 6 or y2-y1 < 6:
            raise RuntimeError('A boia ficou fora da tela.')
        return frame.crop((x1, y1, x2, y2)).convert('RGB'), y1

    @staticmethod
    def _change(gray, previous):
        if previous is None or previous.size != gray.size:
            return 0.0
        return sum(ImageStat.Stat(ImageChops.difference(gray, previous)).mean)/len(gray.getbands())

    def _measure(self, frame):
        crop, top = self._crop(frame, self.bobber.half)
        left = max(0, int(self.bobber.x-self.bobber.half))
        count, mx, my, height = blob_stats(self._without_others(red_mask(crop), left, top))
        self.seen = None if mx is None else (left+mx, top+my)     # onde o vermelho está agora
        gray = crop      # diferença em cores: uma roupa escura sobre água escura também conta
        diff = self._change(gray, self.previous)
        self.previous = gray
        wide, _ = self._crop(frame, self.bobber.half*3)
        wide_gray = wide.reduce(2)
        wide_diff = self._change(wide_gray, self.previous_wide)
        self.previous_wide = wide_gray
        return count, (None if my is None else top+my), diff, height, wide_diff

    @property
    def ready(self):
        return self.base is not None

    def update(self, frame):
        """Um quadro da boia. Devolve True na fisgada.

        Os primeiros 6 quadros medem o "normal" daquela água (ondas, brilho).
        """
        if self.bobber is None:
            raise RuntimeError('Nenhuma boia para observar.')
        count, cy, diff, height, wide_diff = self._measure(frame)
        s = self.sensitivity
        if self.base is None:
            if count >= self.min_pixels and cy is not None:
                self.samples.append((count, cy, diff, height, wide_diff))
            if len(self.samples) >= 6:
                ys = [sample[1] for sample in self.samples]
                mid_y = median(ys)
                rest = self.samples[1:]
                self.base = {'count': median(sample[0] for sample in self.samples), 'y': mid_y,
                             'jitter': median(abs(y-mid_y) for y in ys),
                             'diff': median(sample[2] for sample in rest),
                             'wide': median(sample[4] for sample in rest),
                             'height': max(2, median(sample[3] for sample in self.samples))}
            self.last = {'fase': 'medindo', 'pixels': count}
            return False
        base = self.base
        # O limite cresce com o balanço normal que a boia já mostrou (onda, vento).
        dip_limit = max(MIN_DIP, base['height'], 2*self.natural, 4*base['jitter'])/s
        sunk_ratio = min(0.85, SUNK*s**0.5)
        keep_ratio = min(0.95, DIP_KEEP*s**0.25)
        diff_limit = max(8.0, 4*base['diff'])/s
        dip = 0.0 if cy is None else cy-base['y']
        share = count/base['count'] if base['count'] else 0.0
        self.last = {'fase': 'observando', 'pixels': count, 'base_pixels': round(base['count'], 1),
                     'sobrou': round(share, 2), 'desceu': round(dip, 1), 'limite_descida': round(dip_limit, 1),
                     'balanco_normal': round(self.natural, 1),
                     'mudanca': round(diff, 1), 'limite_mudanca': round(diff_limit, 1),
                     'mudanca_em_volta': round(wide_diff, 1)}
        # Alguém ou algo passou na frente: a área grande em volta mudou tanto quanto a boia.
        if wide_diff > max(10.0, 3*base['wide']) and wide_diff >= 0.6*diff:
            self.last['fase'] = 'coberta'
            return False
        sunk = share < sunk_ratio
        dipped = dip > dip_limit and share < keep_ratio
        splash = diff > diff_limit and dip > dip_limit*0.5 and share < keep_ratio
        if sunk or dipped or splash:
            self.hits = getattr(self, 'hits', 0) + 1
            self.last['motivo'] = 'afundou' if sunk else 'desceu' if dipped else 'respingo'
            self.last['quadros_com_sinal'] = self.hits
            if self.hits < self.confirm_frames:
                return False
            # Clicar onde a boia ESTÁ agora (na fisgada ela desce 30-50 px), não onde estava.
            self.target = self.seen if (self.seen and count >= self.min_pixels) else \
                (self.bobber.x, base['y']+min(dip if dip > 0 else 0, 40)*0.6)
            return True
        self.hits = 0
        # Balanço normal: segue a boia que deriva com a água e aprende o tamanho do balanço.
        if share >= keep_ratio and self.seen:
            x, y = self.seen
            self.bobber.x += (x-self.bobber.x)*0.3
            if abs(dip) < dip_limit*0.5:
                base['y'] += (y-base['y'])*0.1
                dip = y-base['y']
            self.natural = max(self.natural, abs(dip))
        return False

    def click_points(self):
        """Pontos para tentar o clique, na ordem: onde a boia está agora, onde ela boiava."""
        points = []
        for point in (self.target, (self.bobber.x, self.base['y'] if self.base else self.bobber.y)):
            if point and all(abs(point[0]-p[0]) > 4 or abs(point[1]-p[1]) > 4 for p in points):
                points.append((point[0], point[1]))
        return points

    # ------------------------------------------------------------ diagnóstico
    def debug_image(self, frame, path, note=''):
        """Salva o que o app enxergou: área da água, vermelho e a boia."""
        image = frame.convert('RGB').copy()
        draw = ImageDraw.Draw(image)
        box = area_box(frame.size, self.area)
        draw.rectangle(box, outline=(255, 255, 0), width=2)
        wide = self.before_box or search_box(frame.size, self.area, self.level)
        draw.rectangle(wide, outline=(255, 255, 0), width=1)
        for ax, ay, _ in self.avoid:
            draw.ellipse((ax-14, ay-14, ax+14, ay+14), outline=(255, 0, 255), width=2)
        box = wide
        mask = red_mask(frame.crop(box))
        overlay = Image.new('RGB', mask.size, (0, 255, 255))
        image.paste(overlay, box[:2], mask)
        for x, y in self.rejected:
            draw.rectangle((x-12, y-12, x+12, y+12), outline=(255, 60, 60), width=2)
        for b in self.pending:
            draw.rectangle(b.box, outline=(255, 160, 0), width=1)
        if self.bobber is not None:
            draw.rectangle(self.bobber.box, outline=(0, 255, 0), width=3)
        if note:
            draw.rectangle((box[0], box[3]+4, box[0]+min(1200, 7*len(note)), box[3]+24), fill=(0, 0, 0))
            draw.text((box[0]+4, box[3]+8), note[:160], fill=(255, 255, 255))
        image.save(path)
        return path
