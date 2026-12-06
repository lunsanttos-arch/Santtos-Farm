"""Skinning piloto: reconhecer dois textos e interagir uma vez sob o cursor.

Não deduz saque concluído nem confirma a extração de couro. O teste é iniciado
pelo usuário depois de saquear e termina após uma única interação.
"""
from dataclasses import dataclass, asdict
from pathlib import Path
import json
import math
import shutil
import time
from PIL import Image
from .core import Decision
from .vision import crop_checked


MARKERS = {"dead": "Palavra MORTO no painel do alvo",
           "skinnable": "Somente a palavra ESFOLÁVEL no tooltip",
           "loot_open": "Somente o título ITENS da janela de loot"}


def is_glyph(pixel, name):
    r, g, b = pixel
    if name in ("dead", "loot_open"):
        return r > 155 and g > 130 and r > b * 1.5 and g > b * 1.5
    if name == "skinnable":
        return g > 65 and g > r * 1.25 and g > b * 1.25
    raise ValueError("Marcador de Skinning desconhecido.")


def pixels(image):
    return list(image.get_flattened_data() if hasattr(image, "get_flattened_data") else image.getdata())


def calibrate_marker(frame, name, box, directory):
    if name not in MARKERS:
        raise ValueError("Marcador desconhecido.")
    patch = crop_checked(frame, box)
    if patch.width < 5 or patch.height < 3 or patch.width * patch.height > 8000:
        raise ValueError("Selecione somente o texto, em uma região pequena.")
    if sum(is_glyph(p, name) for p in pixels(patch)) < 12:
        raise ValueError("Texto/cor esperado não reconhecido na seleção.")
    filename = "skin-" + name + ".png"
    Path(directory).mkdir(parents=True, exist_ok=True)
    patch.save(Path(directory) / filename)
    padding = {"dead": [3, 3], "skinnable": [180, 45], "loot_open": [260, 160]}[name]
    return {"box": list(box), "template": filename, "threshold": .88, "search_padding": padding}


def marker_score(frame, name, marker, directory):
    patch = crop_checked(frame, marker["box"])
    with Image.open(Path(directory) / marker["template"]) as im:
        reference = im.convert("RGB")
    if reference.size != patch.size:
        return 0.0
    expected, actual = pixels(reference), pixels(patch)
    expected_mask = [is_glyph(p, name) for p in expected]
    actual_mask = [is_glyph(p, name) for p in actual]
    count = sum(expected_mask)
    if count < 12:
        return 0.0
    union = sum(a or b for a, b in zip(expected_mask, actual_mask))
    overlap = sum(a and b for a, b in zip(expected_mask, actual_mask))
    shape = overlap / union if union else 0.0
    color_error = sum(sum(abs(x-y) for x, y in zip(a, b)) for a, b, mask in zip(expected, actual, expected_mask) if mask)
    color = 1 - color_error / (count * 3 * 255)
    return max(0.0, min(shape, color))


def find_marker_score(frame, name, marker, directory):
    """Busca curta por glifos, para tolerar tooltip de largura variável."""
    exact = marker_score(frame, name, marker, directory)
    if exact >= .98:
        return exact
    px, py = marker.get("search_padding", [0, 0])
    if px == 0 and py == 0:
        return exact
    with Image.open(Path(directory) / marker["template"]) as im:
        reference = im.convert("RGB")
    width, height = reference.size
    points = [(x, y) for y in range(height) for x in range(width) if is_glyph(reference.getpixel((x, y)), name)]
    if len(points) < 12:
        return 0.0
    points.sort()
    anchors = [points[round((len(points)-1)*part/5)] for part in range(6)]
    ax, ay = anchors[0]
    x1, y1, x2, y2 = marker["box"]
    left, top = max(0, x1-px), max(0, y1-py)
    right, bottom = min(frame.width-width, x1+px), min(frame.height-height, y1+py)
    pix = frame.load()
    best = exact
    for y in range(top+ay, bottom+ay+1):
        for x in range(left+ax, right+ax+1):
            if not is_glyph(pix[x, y], name):
                continue
            ox, oy = x-ax, y-ay
            if not all(is_glyph(pix[ox+bx, oy+by], name) for bx, by in anchors[1:]):
                continue
            candidate = dict(marker, box=[ox, oy, ox+width, oy+height])
            best = max(best, marker_score(frame, name, candidate, directory))
            if best >= .98:
                return best
    return best


def validate_skinning(config, geometry, directory):
    if not config or config.get("size") != list(geometry[2:]):
        raise ValueError("A referência de Skinning não corresponde ao tamanho da janela. Importe ou recalibre.")
    width, height = config["size"]
    for name in MARKERS:
        marker = config.get("markers", {}).get(name)
        if marker is None:
            raise ValueError("Falta calibrar Skinning: " + name)
        x1, y1, x2, y2 = marker["box"]
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError("Região de Skinning fora da janela.")
        filename = marker["template"]
        if Path(filename).name != filename or not filename.endswith(".png"):
            raise ValueError("Nome de template inválido.")
        threshold = marker["threshold"]
        if not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not .5 <= threshold <= 1:
            raise ValueError("Limiar inválido.")
        padding = marker.get("search_padding", [0, 0])
        if len(padding) != 2 or any(not isinstance(v, int) or not 0 <= v <= 350 for v in padding):
            raise ValueError("Área de busca inválida.")
        with Image.open(Path(directory) / filename) as image:
            if image.size != (x2-x1, y2-y1):
                raise ValueError("Tamanho do template incompatível.")
            if sum(is_glyph(p, name) for p in pixels(image.convert("RGB"))) < 12:
                raise ValueError("Template não contém o texto/cor esperado.")


def import_reference(reference_directory, geometry, directory):
    source = Path(reference_directory)
    config = json.loads((source / "reference.json").read_text(encoding="utf-8"))
    if config["size"] != list(geometry[2:]):
        raise ValueError("Teu print é 1642 × 773. A janela atual tem outro tamanho; use os botões de calibração manual.")
    validate_skinning(config, geometry, source)
    for marker in config["markers"].values():
        shutil.copyfile(source / marker["template"], Path(directory) / marker["template"])
    validate_skinning(config, geometry, directory)
    return config


@dataclass(frozen=True)
class SkinningObservation:
    timestamp: float
    dead: bool
    skinnable: bool
    cursor: tuple
    focused: bool = True
    geometry_ok: bool = True
    valid: bool = True
    combat: bool = False
    health: float = 1.0
    dead_score: float = 0.0
    skin_score: float = 0.0
    loot_open: bool = False


def read_markers(frame, config, directory):
    scores = {name: find_marker_score(frame, name, marker, directory) for name, marker in config["markers"].items()}
    return {name: scores[name] >= config["markers"][name]["threshold"] for name in MARKERS}, scores


class SkinningPolicy:
    def __init__(self):
        self.reset()

    def reset(self, now=None):
        self.started = time.monotonic() if now is None else now
        self.stopped = False
        self.clicked_at = None
        self.position = None
        self.stable_frames = 0

    def halt(self, reason, state="SKINNING · PARADO"):
        self.stopped = True
        return Decision(state, reason, stop=True)

    def step(self, o, now=None):
        now = time.monotonic() if now is None else now
        if self.stopped:
            return Decision("SKINNING · PARADO", "Teste encerrado; reinicie manualmente.", stop=True)
        if not o.focused or not o.geometry_ok:
            return self.halt("Perda de foco ou mudança da janela.")
        age = now - o.timestamp
        if not math.isfinite(age) or age < -.1 or age > 1:
            return self.halt("Captura desatualizada.")
        if not o.valid or o.health is None or not math.isfinite(o.health) or not .25 < o.health <= 1:
            return self.halt("Leitura do personagem inválida ou vida crítica.")
        if o.combat:
            return self.halt("Ainda está em combate; nenhuma interação de Skinning será enviada.")
        if len(o.cursor) != 2 or any(not isinstance(v, (int, float)) or not math.isfinite(v) or v < 0 for v in o.cursor):
            return self.halt("Posição do cursor inválida.")
        if o.loot_open:
            self.stable_frames = 0
            self.position = None
            if self.clicked_at is not None:
                return self.halt("A janela ITENS foi reconhecida depois da interação. Recolha os itens e confira o resultado no jogo.", "SKINNING · ITENS ABERTOS")
            if now - self.started > 15:
                return self.halt("A janela ITENS continua aberta. Termine o saque antes de testar Skinning.")
            return Decision("SKINNING · AGUARDAR SAQUE", "Janela ITENS aberta: nenhuma interação de Skinning será enviada.")
        if self.clicked_at is not None:
            if now - self.clicked_at >= 7:
                return self.halt("Uma interação foi enviada. Confira no jogo se a esfola terminou e se recebeu o couro. O programa não confirma o resultado automaticamente.", "SKINNING · CONFERIR RESULTADO")
            return Decision("SKINNING · AGUARDANDO", "Aguardando a interação do jogo. Não haverá segundo clique automático.")
        if now - self.started > 15:
            return self.halt("Não reconheceu os dois textos com o cursor estável dentro de 15 segundos.")
        if not o.dead or not o.skinnable:
            self.stable_frames = 0
            self.position = None
            return Decision("SKINNING · RECONHECENDO", "Aguardando MORTO no alvo e ESFOLÁVEL no tooltip. Deixe o cursor sobre o cadáver já saqueado.")
        if self.position is None or max(abs(a-b) for a, b in zip(o.cursor, self.position)) > 2:
            self.position = o.cursor
            self.stable_frames = 1
        else:
            self.stable_frames += 1
        if self.stable_frames < 3:
            return Decision("SKINNING · VALIDANDO", f"Textos reconhecidos; cursor estável {self.stable_frames}/3.")
        self.clicked_at = now
        return Decision("SKINNING · INTERAGINDO", "Enviar um clique direito no cadáver sob o cursor.", "right_click")
