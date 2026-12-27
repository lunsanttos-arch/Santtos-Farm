"""Leitura visual calibrada. Não consulta memória, rede ou API do WoW."""
from dataclasses import dataclass, asdict
from pathlib import Path
from PIL import Image, ImageChops, ImageStat
import colorsys
import json
import math
from .core import Observation
from .profiles import uses_mana, is_bear


REGIONS = {
    "health": "Barra de VIDA do personagem, cheia",
    "energy": "Barra de ENERGIA do felino, cheia",
    "target": "Barra de VIDA de um inimigo, cheia",
    "hostile": "Nome VERMELHO ou AMARELO de um alvo",
    "cat": "Pequeno indicador aceso da FORMA FELINA",
    "combat": "Pequeno ícone que só aparece EM COMBATE",
}

WARLOCK_REGIONS = {
    "health": "Barra de VIDA do personagem, cheia",
    "energy": "Barra de MANA do personagem, cheia",
    "target": "Barra de VIDA de um inimigo, cheia",
    "hostile": "Nome VERMELHO ou AMARELO de um alvo",
    "combat": "Pequeno ícone que só aparece EM COMBATE",
}


def regions_for(profile):
    if is_bear(profile):
        return {name:title for name,title in WARLOCK_REGIONS.items() if name != 'energy'}
    return WARLOCK_REGIONS if uses_mana(profile) else REGIONS


@dataclass
class Region:
    box: list
    kind: str
    hue: float = 0.0
    saturation: float = 0.4
    value: float = 0.5
    template: str = ""
    threshold: float = 0.94
    baseline: float = 0.5


def crop_checked(frame, box):
    x1, y1, x2, y2 = map(int, box)
    if not (0 <= x1 < x2 <= frame.width and 0 <= y1 < y2 <= frame.height):
        raise ValueError("Região fora da imagem; refaça a calibração.")
    return frame.crop((x1, y1, x2, y2)).convert("RGB")


def hue_distance(a, b):
    return min(abs(a - b), 1 - abs(a - b))


def color_profile(image):
    pixels = image.get_flattened_data() if hasattr(image, "get_flattened_data") else image.getdata()
    hsv = [colorsys.rgb_to_hsv(*(v / 255 for v in p)) for p in pixels]
    vivid = [(h, s, v) for h, s, v in hsv if s > 0.40 and v > 0.25]
    if len(vivid) < max(4, len(hsv) * 0.06):
        raise ValueError("Pouca cor na região. Selecione só o preenchimento da barra/indicador.")
    buckets = [0] * 36
    for h, s, v in vivid:
        buckets[min(35, int(h * 36))] += 1
    winner = max(range(36), key=lambda i: buckets[i])
    chosen = [p for p in vivid if int(p[0] * 36) % 36 == winner]
    return tuple(sum(p[j] for p in chosen) / len(chosen) for j in range(3))


def matching_columns(image, region):
    width, height = image.size
    pix = image.load()
    counts = []
    for x in range(width):
        count = 0
        for y in range(height):
            h, s, v = colorsys.rgb_to_hsv(*(k / 255 for k in pix[x, y]))
            if (hue_distance(h, region.hue) <= 0.065 and
                s >= max(0.20, region.saturation * 0.48) and
                v >= max(0.12, region.value * 0.28)):
                count += 1
        counts.append(count / height)
    return counts


def bar_fraction(frame, region):
    image = crop_checked(frame, region.box)
    columns = matching_columns(image, region)
    active = [v >= max(0.16, region.baseline * 0.45) for v in columns]
    # Espera preenchimento contínuo à esquerda; texto pode causar lacunas pequenas.
    if not any(active):
        return 0.0, 0.0
    # 27/12: o preenchimento é o trecho que começa na esquerda e segue sem buraco grande. Antes
    # contava até a última coluna colorida da caixa: a moldura dourada na ponta direita fazia a
    # vida do Druida (cor laranja) ficar sempre em ~96% e sumir quando caía abaixo de ~60%.
    width = len(active)
    gap = max(3, width // 25)
    first = active.index(True)
    if first > max(2, width * .12):
        return 0.0, 0.0                      # só cor solta à direita: barra vazia ou ausente
    right, missing = first, 0
    for i in range(first, width):
        if active[i]:
            right, missing = i + 1, 0
        else:
            missing += 1
            if missing > gap:
                break
    occupied = sum(active[:right])
    continuity = occupied / right
    full = width
    if right < width and active[-1]:
        # Cor colada na ponta direita e separada do preenchimento: é a moldura, onde a barra termina.
        border = width
        while border > right and active[border-1]:
            border -= 1
        if border - right <= gap:
            return 1.0, continuity               # o preenchimento chega até a moldura: vida cheia
        full = border
    return min(1.0, right / full), continuity


def template_score(frame, region, directory):
    patch = crop_checked(frame, region.box)
    with Image.open(Path(directory) / region.template) as source:
        expected = source.convert("RGB")
    if patch.size != expected.size:
        return 0.0
    diff = ImageStat.Stat(ImageChops.difference(patch, expected)).mean
    return 1 - sum(diff) / (3 * 255)


def classify_target_patch(image, region):
    """Classifica a cor das letras na região, independentemente da cor calibrada.

    Vermelho/amarelo podem ser permitidos; verde ou mistura com verde bloqueiam.
    Não é uma identificação do tipo do NPC: exige região que mude com a reação.
    """
    counts = {"red": 0, "yellow": 0, "green": 0}
    columns = {name: set() for name in counts}
    minimum_s = max(.35, region.saturation * .5)
    minimum_v = max(.42, region.value * .45)
    pix = image.load()
    for x in range(image.width):
        for y in range(image.height):
            h, s, v = colorsys.rgb_to_hsv(*(c/255 for c in pix[x, y]))
            if s < minimum_s or v < minimum_v:
                continue
            kind = ("red" if hue_distance(h, 0) <= .065 else
                    "yellow" if .115 <= h <= .195 else
                    "green" if .25 <= h <= .46 else None)
            if kind:
                counts[kind] += 1
                columns[kind].add(x)
    minimum_pixels = max(4, image.width * image.height * .02)
    enemy_count = counts["red"] + counts["yellow"]
    enemy_columns = columns["red"] | columns["yellow"]
    enemy_visible = enemy_count >= minimum_pixels and len(enemy_columns) / image.width > .15
    green_visible = counts["green"] >= minimum_pixels and len(columns["green"]) / image.width > .15
    if green_visible:
        if not enemy_visible:
            return "green"
        if counts["green"] >= enemy_count * .25:
            return "ambiguous"
    if not enemy_visible:
        return "unknown"
    if counts["red"] >= enemy_count * .80:
        return "red"
    if counts["yellow"] >= enemy_count * .80:
        return "yellow"
    return "red_yellow"


def target_is_allowed(reaction, profile):
    allow_neutral = profile.get("targeting", {}).get("attack_neutral", True)
    return reaction == "red" or (allow_neutral and reaction in ("yellow", "red_yellow"))


def calibrate(frame, name, box, directory):
    patch = crop_checked(frame, box)
    if patch.width < 3 or patch.height < 2:
        raise ValueError("A região precisa ter pelo menos 3 × 2 pixels.")
    if name in ("health", "energy", "target", "hostile"):
        h, s, v = color_profile(patch)
        region = Region(list(box), "color", h, s, v)
        columns = matching_columns(patch, region)
        region.baseline = sorted(columns)[len(columns) // 2]
        if name != "hostile" and sum(c > 0.16 for c in columns) / len(columns) < 0.85:
            raise ValueError("Calibre com a barra CHEIA, sem bordas, números ou ícone.")
        if name == "hostile" and not (hue_distance(h, 0.0) <= .065 or .115 <= h <= .195):
            raise ValueError("Selecione só as letras vermelhas ou amarelas de um nome que muda com a reação do alvo.")
        return region
    if patch.width * patch.height > 15000:
        raise ValueError("Use um indicador pequeno e estável, não o retrato inteiro.")
    filename = name + ".png"
    Path(directory).mkdir(parents=True, exist_ok=True)
    patch.save(Path(directory) / filename)
    return Region(list(box), "template", template=filename)


def validate_profile(profile, directory):
    if not isinstance(profile.get("targeting", {}).get("attack_neutral", True), bool):
        raise ValueError("A opção de atacar alvos amarelos precisa ser verdadeira ou falsa.")
    required = regions_for(profile)
    missing = set(required) - set(profile.get("regions", {}))
    if missing:
        raise ValueError("Falta calibrar: " + ", ".join(sorted(missing)))
    geometry = profile.get("geometry")
    if not isinstance(geometry, list) or len(geometry) != 4:
        raise ValueError("Capture a janela do jogo para registrar a geometria.")
    width, height = geometry[2], geometry[3]
    if width <= 0 or height <= 0:
        raise ValueError("Tamanho da janela inválido.")
    for name in required:
        r = Region(**profile["regions"][name])
        x1, y1, x2, y2 = r.box
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(f"Região inválida: {name}")
        if r.kind not in ("color", "template"):
            raise ValueError(f"Tipo de região inválido: {name}")
        if not 0 < r.threshold <= 1 or not all(math.isfinite(v) for v in (r.hue, r.saturation, r.value, r.baseline)):
            raise ValueError(f"Valores inválidos: {name}")
        if r.kind == "template":
            filename = Path(r.template)
            if filename.name != r.template or not filename.suffix.lower() == ".png":
                raise ValueError("Nome de template inválido.")
            try:
                with Image.open(Path(directory) / filename) as image:
                    if image.size != (x2 - x1, y2 - y1):
                        raise ValueError(f"Imagem de calibração incompatível: {name}")
            except FileNotFoundError as exc:
                raise ValueError(f'Arquivo de calibração ausente: {filename.name} ({name}). Importe o perfil anterior com suas imagens ou ajuste essa região em Preparar.') from exc


def observe(frame, profile, directory, timestamp, focused=True, geometry_ok=True):
    errors = []
    regions = {n: Region(**profile['regions'][n]) for n in regions_for(profile)}
    health, hc = bar_fraction(frame, regions["health"])
    energy, ec = bar_fraction(frame, regions['energy']) if 'energy' in regions else (None, 1)
    target, tc = bar_fraction(frame, regions["target"])
    if hc < 0.65 or health <= 0.01:
        errors.append("Vida não reconhecida; personagem morto, barra ausente ou calibração incompatível.")
        health = None
    if energy is not None and energy > 0 and ec < 0.65:
        errors.append("Barra de energia inconsistente.")
        energy = None
    if tc < 0.65 or target <= 0.01:
        target = None
    hostile_region = regions["hostile"]
    hostile_patch = crop_checked(frame, hostile_region.box)
    reaction = classify_target_patch(hostile_patch, hostile_region)
    hostile = target_is_allowed(reaction, profile)
    cat = (template_score(frame, regions["cat"], directory) >= regions["cat"].threshold) if "cat" in regions else False
    combat = template_score(frame, regions["combat"], directory) >= regions["combat"].threshold
    # A barra de energia não pode ser interpretada quando a forma felina não está ativa.
    # Fora dela, 0 é um valor neutro; a política só decide forma/cura, sem atacar.
    if not uses_mana(profile) and not is_bear(profile) and not cat:
        energy = 0.0
        errors = [e for e in errors if not e.startswith("Barra de energia")]
    return Observation(timestamp, health, energy, target, hostile, cat, combat,
                       focused, geometry_ok, not errors, tuple(errors), reaction)


def save_profile(path, profile):
    path = Path(path)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)
