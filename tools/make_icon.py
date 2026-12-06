"""Desenha o ícone do SanTTos Farm (assets/santtos.png e assets/santtos.ico).

Brasão: escudo roxo com borda dourada e um "S" dourado, com uma espada (couro)
e uma vara de pesca cruzadas por trás. Desenhado em 1024 px e reduzido para cada tamanho.
Uso: python tools/make_icon.py
"""
import math
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageChops

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'assets'
N = 1024
GOLD_HI, GOLD, GOLD_LO = (255, 226, 140), (242, 182, 60), (170, 108, 22)
TEAL = (45, 212, 191)
FONT = Path('/usr/share/fonts/truetype/google-fonts/Poppins-Bold.ttf')


def shield_points(inset=0):
    """Escudo: topo reto com cantos arredondados, laterais que descem para uma ponta."""
    top, left, right, bottom = 150+inset, 215+inset, N-215-inset, N-95-inset
    cx = N/2
    pts = []
    r = 70
    # canto superior esquerdo -> superior direito (arcos)
    for a in range(180, 271, 5):
        t = math.radians(a)
        pts.append((left+r+r*math.cos(t), top+r+r*math.sin(t)))
    for a in range(270, 361, 5):
        t = math.radians(a)
        pts.append((right-r+r*math.cos(t), top+r+r*math.sin(t)))
    # lateral direita descendo em curva até a ponta
    for i in range(0, 41):
        s = i/40
        x = right - (right-cx)*s**1.8
        y = top+r + (bottom-top-r)*(1-(1-s)**1.6)
        pts.append((x, y))
    for i in range(40, -1, -1):
        s = i/40
        x = left + (cx-left)*s**1.8
        y = top+r + (bottom-top-r)*(1-(1-s)**1.6)
        pts.append((x, y))
    return pts


def vertical_gradient(size, top, bottom):
    grad = Image.new('RGB', (1, 256))
    for y in range(256):
        t = y/255
        grad.putpixel((0, y), tuple(round(top[i]+(bottom[i]-top[i])*t) for i in range(3)))
    return grad.resize(size)


def mask_of(points):
    mask = Image.new('L', (N, N), 0)
    ImageDraw.Draw(mask).polygon(points, fill=255)
    return mask


def stroke(draw, points, width, fill):
    """Linha grossa com pontas redondas."""
    draw.line(points, fill=fill, width=width, joint='curve')
    r = width/2
    for x, y in (points[0], points[-1]):
        draw.ellipse((x-r, y-r, x+r, y+r), fill=fill)


def draw_tools(td):
    """Espada (couro) e vara de pesca cruzadas em X, por trás do escudo."""
    dark = (20, 10, 40, 255)
    steel = (222, 228, 242, 255)
    # espada: ponta no alto à direita, cabo embaixo à esquerda
    tip, guard = (930, 95), (250, 775)
    L = math.hypot(guard[0]-tip[0], guard[1]-tip[1])
    ux, uy = (guard[0]-tip[0])/L, (guard[1]-tip[1])/L
    px, py = -uy, ux
    for width, color, extra in ((60, dark, 26), (40, steel, 0)):
        t = (tip[0]-ux*extra, tip[1]-uy*extra)
        td.polygon([t, (guard[0]+px*width, guard[1]+py*width), (guard[0]-px*width, guard[1]-py*width)], fill=color)
    stroke(td, [(guard[0]+px*120, guard[1]+py*120), (guard[0]-px*120, guard[1]-py*120)], 70, dark)
    stroke(td, [(guard[0]+px*108, guard[1]+py*108), (guard[0]-px*108, guard[1]-py*108)], 42, GOLD+(255,))
    h1, h2 = (guard[0]+ux*30, guard[1]+uy*30), (guard[0]+ux*130, guard[1]+uy*130)
    stroke(td, [h1, h2], 62, dark)
    stroke(td, [h1, h2], 38, (126, 74, 40, 255))
    pm = (guard[0]+ux*160, guard[1]+uy*160)
    td.ellipse((pm[0]-46, pm[1]-46, pm[0]+46, pm[1]+46), fill=dark)
    td.ellipse((pm[0]-29, pm[1]-29, pm[0]+29, pm[1]+29), fill=GOLD+(255,))
    # vara: ponta no alto à esquerda com linha e anzol; carretel embaixo à direita
    r1, r2 = (95, 95), (905, 905)
    stroke(td, [r1, r2], 54, dark)
    stroke(td, [r1, r2], 32, TEAL+(255,))
    rc = (790, 790)
    td.ellipse((rc[0]-62, rc[1]-62, rc[0]+62, rc[1]+62), fill=dark)
    td.ellipse((rc[0]-43, rc[1]-43, rc[0]+43, rc[1]+43), fill=TEAL+(255,))
    td.ellipse((rc[0]-14, rc[1]-14, rc[0]+14, rc[1]+14), fill=dark)
    hx, hy, hr = 95, 330, 40
    td.line([r1, (hx, hy)], fill=dark, width=18)
    td.line([r1, (hx, hy)], fill=steel, width=8)
    arc = [(hx+hr-hr*math.cos(math.radians(t)), hy+hr*math.sin(math.radians(t))) for t in range(0, 181, 6)]
    stroke(td, [(hx, hy-12)] + arc, 36, dark)
    stroke(td, [(hx, hy-12)] + arc, 18, steel)
    tipx, tipy = arc[-1]
    td.polygon([(tipx-14, tipy+6), (tipx+14, tipy+6), (tipx, tipy-34)], fill=steel)


def build(with_tools=True):
    image = Image.new('RGBA', (N, N), (0, 0, 0, 0))
    outer = mask_of(shield_points(0))
    inner = mask_of(shield_points(40))

    if with_tools:
        tools = Image.new('RGBA', (N, N), (0, 0, 0, 0))
        draw_tools(ImageDraw.Draw(tools))
        image.alpha_composite(tools)

    # sombra do escudo sobre as ferramentas
    shadow = Image.new('RGBA', (N, N), (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 170), (0, 0), outer.filter(ImageFilter.GaussianBlur(16)))
    image.alpha_composite(shadow, (0, 12))
    # contorno escuro, borda dourada e miolo roxo
    image.paste((20, 10, 40), (0, 0), outer.filter(ImageFilter.MaxFilter(17)))
    image.paste(vertical_gradient((N, N), GOLD_HI, GOLD_LO), (0, 0), outer)
    image.paste(vertical_gradient((N, N), (124, 74, 246), (34, 16, 92)), (0, 0), inner)
    shine = Image.new('L', (N, N), 0)
    ImageDraw.Draw(shine).ellipse((-150, -560, N+150, 470), fill=55)
    image.paste((255, 255, 255), (0, 0), ImageChops.multiply(shine, inner))

    # "S" dourado com contorno escuro
    font = ImageFont.truetype(str(FONT), 600)
    letter = Image.new('L', (N, N), 0)
    d = ImageDraw.Draw(letter)
    box = d.textbbox((0, 0), 'S', font=font)
    w, h = box[2]-box[0], box[3]-box[1]
    cx, cy = N/2, N/2-25
    d.text((cx-w/2-box[0], cy-h/2-box[1]), 'S', font=font, fill=255)
    image.paste((26, 10, 60), (0, 0), letter.filter(ImageFilter.MaxFilter(29)))
    image.paste(vertical_gradient((N, N), GOLD_HI, GOLD), (0, 0), letter)
    return image


def small_version():
    """Só o escudo, ocupando o quadrado todo: para 16-32 px (barra de tarefas, atalho pequeno)."""
    image = build(with_tools=False)
    box = image.getbbox()
    side = max(box[2]-box[0], box[3]-box[1])
    cx, cy = (box[0]+box[2])/2, (box[1]+box[3])/2
    return image.crop((int(cx-side/2), int(cy-side/2), int(cx+side/2), int(cy+side/2)))


def main():
    OUT.mkdir(exist_ok=True)
    big, small = build(), small_version()
    big.resize((512, 512), Image.LANCZOS).save(OUT/'santtos.png')
    frames = {s: (small if s <= 32 else big).resize((s, s), Image.LANCZOS) for s in (16, 20, 24, 32, 40, 48, 64, 128, 256)}
    frames[256].save(OUT/'santtos.ico', append_images=[frames[s] for s in (128, 64, 48, 40, 32, 24, 20, 16)],
                     sizes=[(s, s) for s in frames])
    for s in (16, 24, 32, 48, 64, 128):
        frames.get(s, big.resize((s, s), Image.LANCZOS)).save(OUT/f'santtos-{s}.png')
    print('ok', OUT)


if __name__ == '__main__':
    main()
