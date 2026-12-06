"""Transporte visual v2: níveis espaçados, referência de cores, CRC e localização.

Valores alterados nunca são aprovados apenas por se parecerem com um pacote.
"""
from statistics import median
from PIL import Image

MAGIC = 0x535446
PILOT = 0xD59A


class StripError(ValueError):
    pass


def crc24(values):
    crc = 0xB704CE
    for value in values:
        for byte in int(value).to_bytes(3, 'big'):
            crc ^= byte << 16
            for _ in range(8):
                top = crc & 0x800000
                crc = (crc << 1) & 0xFFFFFF
                if top:
                    crc ^= 0x864CFB
    return crc


def validate_box(image, box):
    if not isinstance(box, (list, tuple)) or len(box) != 4:
        raise StripError('Seleção da faixa inválida.')
    left, top, right, bottom = box
    if not (0 <= left < right <= image.width and 0 <= top < bottom <= image.height):
        raise StripError('Faixa do addon fora da captura.')
    if right-left < 72 or bottom-top < 3:
        raise StripError('Selecione a faixa inteira do addon, sem margem.')


def sample(image, box, column, row, rows):
    left, top, right, bottom = box
    cw, ch = (right-left)/36, (bottom-top)/rows
    x, y = int(left+(column+.5)*cw), int(top+(row+.5)*ch)
    # Mediana de uma pequena área interna evita um único pixel de borda/ruído.
    radius = 1 if min(cw, ch) >= 5 else 0
    pixels = [image.getpixel((xx, yy)) for yy in range(max(0,y-radius),min(image.height,y+radius+1))
              for xx in range(max(0,x-radius),min(image.width,x+radius+1))]
    return tuple(int(median(p[channel] for p in pixels)) for channel in range(3))


def decode_v2(image, box):
    validate_box(image, box)
    if box[3]-box[1] < 6:
        raise StripError('A faixa nova tem três linhas; selecione as três juntas.')
    # Primeiro confirma marcadores de alto contraste antes de ler qualquer dado.
    marker = [sample(image,box,i,0,3) for i in range(4)]
    if any(min(marker[i][c]-marker[i+1][c] for c in range(3)) < 80 for i in (0,2)):
        raise StripError('Faixa de três linhas não identificada.')
    palette = [sample(image,box,i+4,0,3) for i in range(16)]
    for channel in range(3):
        if any(palette[i+1][channel]-palette[i][channel] < 4 for i in range(15)):
            raise StripError('Paleta da faixa coberta ou sem contraste suficiente.')
    for index in range(16):
        observed = sample(image,box,index+20,0,3)
        expected = (PILOT >> (15-index)) & 1
        if any((abs(observed[c]-palette[15][c]) < abs(observed[c]-palette[0][c])) != bool(expected)
               for c in range(3)):
            raise StripError('Marcadores da faixa não conferem.')
    def nibble(value, channel):
        levels = [pixel[channel] for pixel in palette]
        nearest = min(range(16),key=lambda i:abs(levels[i]-value))
        gap = min([levels[nearest]-levels[nearest-1]] if nearest==15 else
                  [levels[nearest+1]-levels[nearest]] if nearest==0 else
                  [levels[nearest]-levels[nearest-1],levels[nearest+1]-levels[nearest]])
        if abs(levels[nearest]-value) > max(1,min(7,gap/2-1)):
            raise StripError('Cores dos dados não correspondem à paleta da faixa.')
        return nearest
    half_values = []
    for i in range(72):
        color = sample(image,box,i%36,1+i//36,3)
        half_values.append((nibble(color[0],0)<<8)|(nibble(color[1],1)<<4)|nibble(color[2],2))
    values = [(half_values[i]<<12)|half_values[i+1] for i in range(0,72,2)]
    if values[:2] != [MAGIC,2]:
        raise StripError('Assinatura ou versão do addon não conferem. Atualize o addon e reinicie o WoW.')
    if crc24(values[:-1]) != values[-1]:
        raise StripError('Faixa localizada, mas os dados não passaram na conferência. Nenhum comando liberado.')
    return values


def locate_v2(image):
    """Procura os marcadores perto do topo, sem depender da escala de interface."""
    width, height = min(image.width,900), min(image.height,160)
    crop=image.crop((0,0,width,height))
    pixels=list(crop.get_flattened_data() if hasattr(crop,'get_flattened_data') else crop.getdata())
    seen = set()
    attempts = 0
    for y in range(height):
        line = [sum(pixel)/3 for pixel in pixels[y*width:(y+1)*width]]
        if max(line)-min(line) < 80:
            continue
        threshold = (max(line)+min(line))/2
        runs = []
        start, previous = 0, line[0]>=threshold
        for x in range(1,width+1):
            state = line[x]>=threshold if x<width else not previous
            if state != previous:
                runs.append((start,x,previous))
                start, previous = x,state
        for first,second,third in zip(runs,runs[1:],runs[2:]):
            if not first[2] or second[2] or not third[2]:
                continue
            lengths = [run[1]-run[0] for run in (first,second,third)]
            if min(lengths)<2 or max(lengths)>18 or max(lengths)-min(lengths)>2:
                continue
            base = sum(lengths)/3
            sizes = {round(base,1)+i/10 for i in range(-6,7)} | {round(base),6}
            for size in sorted(sizes,key=lambda value:abs(value-base)):
                if not 2<=size<=18:
                    continue
                left,top = first[0],round(y-size/2)
                box = (left,top,round(left+36*size),round(top+3*size))
                if box in seen or top<0 or box[2]>image.width or box[3]>image.height:
                    continue
                seen.add(box)
                attempts += 1
                if attempts>2000:
                    return None
                try:
                    return decode_v2(image,box),box
                except StripError:
                    pass
    return None


def diagnostic_crop(frame, directory, error, *, box=None, reader_box=None):
    """Guarda só o topo necessário, no PC do usuário; nunca envia a captura."""
    from pathlib import Path
    import json
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    crop_box = (0,0,min(frame.width,900),min(frame.height,180))
    frame.crop(crop_box).save(directory/'telemetry-strip.png')
    report = {'error':str(error),'capture_size':list(frame.size),'crop_box':list(crop_box),
              'configured_box':box,'detected_box':reader_box}
    (directory/'telemetry-diagnostic.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    return directory/'telemetry-strip.png'
