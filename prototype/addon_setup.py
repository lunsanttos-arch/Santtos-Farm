"""Instala e confere o addon SanTTos Farm Telemetry na pasta do WoW.

Usado pelo cartão "Addon do WoW" do menu de entrada (vale para todos os farms)
e pelo botão antigo da aba Preparar. A pasta do WoW fica salva no perfil
(wow_dir); num PC novo ela não existe e o app pede o Wow.exe de novo.
"""
from pathlib import Path
import shutil

from . import __addon_version__

SOURCE = Path(__file__).resolve().parents[1]/'addon'/'SanTTosFarmTelemetry'
NAME = 'SanTTosFarmTelemetry'
# Addons que vão juntos para a pasta do WoW: a faixa dos farms e o Leilão (compra para desencantar).
EXTRAS = (Path(__file__).resolve().parents[1]/'addon'/'SanTTosLeilao',)

MISSING, OUTDATED, CURRENT, NO_WOW = 'missing', 'outdated', 'current', 'no_wow'


def addon_files(source=SOURCE):
    return sorted(p for p in Path(source).iterdir() if p.suffix in ('.lua', '.toc'))


def destination(wow_dir, name=NAME):
    return Path(wow_dir)/'Interface'/'AddOns'/name


def _pairs(wow_dir, source):
    """(pasta de origem, pasta de destino) de cada addon que o app instala."""
    yield Path(source), destination(wow_dir)
    for extra in EXTRAS:
        if extra.is_dir():
            yield extra, destination(wow_dir, extra.name)


def wow_dir_from_exe(filename):
    exe = Path(filename)
    if not exe.stem.lower().startswith('wow') or exe.suffix.lower() != '.exe':
        raise ValueError('Selecione o Wow.exe dentro da pasta _forever_ do cliente Forever.')
    return exe.parent


def status(wow_dir, source=SOURCE):
    """(situação, texto curto) do addon instalado nesta pasta do WoW."""
    if not wow_dir or not Path(wow_dir).is_dir():
        return NO_WOW, 'Ainda não instalado neste PC. Clique em Instalar e escolha o Wow.exe.'
    pairs = [(addon_files(src), dst) for src, dst in _pairs(wow_dir, source)]
    files, target = pairs[0]
    if not target.is_dir() or not all((target/p.name).exists() for p in files):
        return MISSING, f'Não instalado em {wow_dir}. Clique em Instalar.'
    if any(not (dst/p.name).exists() or (dst/p.name).read_bytes() != p.read_bytes() for files, dst in pairs for p in files):
        return OUTDATED, f'Desatualizado. Clique em Atualizar para instalar a versão {__addon_version__}.'
    return CURRENT, f'Instalado e atualizado (versão {__addon_version__}).'


def describe(wow_dir, source=SOURCE):
    """Para a aba Addon: situação, título curto, detalhe e texto do botão principal."""
    state, text = status(wow_dir, source)
    title = {NO_WOW: 'Não instalado neste PC', MISSING: 'Não instalado', OUTDATED: 'Desatualizado',
             CURRENT: 'Instalado e atualizado'}[state]
    action = {NO_WOW: 'Instalar addon', MISSING: 'Instalar addon', OUTDATED: 'Atualizar addon',
              CURRENT: 'Reinstalar'}[state]
    where = f'Pasta do WoW: {wow_dir}' if wow_dir and Path(wow_dir).is_dir() else 'Pasta do WoW: ainda não escolhida neste PC'
    detail = f'Versão do app: {__addon_version__}  ·  {where}'
    return {'state': state, 'title': title, 'detail': detail, 'action': action, 'text': text}


def install(wow_dir, source=SOURCE):
    """Copia o addon; guarda .bak de arquivos diferentes. Devolve a pasta de destino."""
    if not Path(wow_dir).is_dir():
        raise ValueError(f'A pasta do WoW não existe: {wow_dir}')
    for src, target in _pairs(wow_dir, source):
        target.mkdir(parents=True, exist_ok=True)
        for path in addon_files(src):
            existing = target/path.name
            if existing.exists() and existing.read_bytes() != path.read_bytes():
                shutil.copy2(existing, existing.with_suffix(existing.suffix+'.bak'))
            shutil.copy2(path, existing)
    return destination(wow_dir)


def done_message(target):
    return (f'Addon {__addon_version__} instalado em {target}. Feche completamente o WoW e abra de novo. '
            'Habilite SanTTos Farm Telemetry (e SanTTos Leilão, se for usar o Leilão) na lista de addons. '
            'A faixa colorida deve aparecer no canto superior esquerdo.')
