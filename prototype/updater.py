"""Aviso de versão nova no GitHub e atualização com um clique.

O app compara o próprio número de versão com o de prototype/__init__.py na branch main do
repositório. Se o de lá for maior, mostra o aviso. Atualizar baixa o .zip da main e copia os
arquivos por cima, sem tocar em data/ (perfil, rotas, logs) nem no .venv. Todo arquivo que
muda é guardado antes em backup-atualizacao/<versão antiga>/, então nada se perde.
"""
import io
import re
import shutil
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

REPO = 'lunsanttos-arch/Santtos-Farm'
VERSION_URL = f'https://raw.githubusercontent.com/{REPO}/main/prototype/__init__.py'
ZIP_URL = f'https://codeload.github.com/{REPO}/zip/refs/heads/main'
MAX_ZIP = 60 * 1024 * 1024
BACKUP = 'backup-atualizacao'
# Nunca sobrescritos: dados do usuário, ambiente Python, logs e o próprio backup.
KEEP = ('data/', '.venv/', BACKUP + '/', 'instalacao.log')
SKIP_PARTS = ('__pycache__', '.pytest_cache', '.git')


def parse_version(text):
    match = re.search(r'__version__\s*=\s*["\']([0-9][0-9.]*)["\']', text or '')
    return match.group(1) if match else None


def version_tuple(version):
    try:
        return tuple(int(part) for part in str(version).split('.') if part != '')
    except ValueError:
        return ()


def is_newer(remote, local):
    remote_t, local_t = version_tuple(remote), version_tuple(local)
    return bool(remote_t) and bool(local_t) and remote_t > local_t


def _get(url, limit, timeout):
    request = urllib.request.Request(url, headers={'User-Agent': 'SanTTos-Farm-updater'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = response.read(limit+1)
    if len(data) > limit:
        raise ValueError('Download grande demais.')
    return data


def remote_version(timeout=6, fetch=_get):
    """Versão da main no GitHub, ou None se não deu para ver (sem internet etc.)."""
    try:
        return parse_version(fetch(VERSION_URL, 64*1024, timeout).decode('utf-8', 'replace'))
    except Exception:
        return None


def _relative(name):
    """Caminho dentro do repositório (tira a pasta 'Santtos-Farm-main/'), ou None se for inseguro."""
    parts = PurePosixPath(name).parts
    if len(parts) < 2 or name.endswith('/'):
        return None
    rel = PurePosixPath(*parts[1:])
    if rel.is_absolute() or '..' in rel.parts or ':' in str(rel) or '\\' in str(rel):
        return None
    if any(part in SKIP_PARTS for part in rel.parts):
        return None
    text = str(rel)
    if any(text == keep.rstrip('/') or text.startswith(keep) for keep in KEEP):
        return None
    return text


def apply_zip(root, data, old_version):
    """Copia os arquivos do .zip por cima de root. Devolve (trocados, novos, não trocados)."""
    root = Path(root)
    failed = []
    backup = root/BACKUP/str(old_version or 'antiga')
    changed = added = 0
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if not any((_relative(i.filename) or '') == 'prototype/__init__.py' for i in archive.infolist()):
            raise ValueError('O arquivo baixado não parece ser o SanTTos Farm.')
        for info in archive.infolist():
            rel = _relative(info.filename)
            if rel is None:
                continue
            content = archive.read(info)
            target = root/rel
            existed = target.exists()
            if existed and target.read_bytes() == content:
                continue
            try:
                if existed:
                    saved = backup/rel
                    saved.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(target, saved)
                target.parent.mkdir(parents=True, exist_ok=True)
                tmp = target.with_name(target.name+'.novo')
                tmp.write_bytes(content)
                tmp.replace(target)
            except OSError:
                failed.append(rel)       # arquivo em uso (ex.: o .exe aberto): fica o antigo
                continue
            if existed:
                changed += 1
            else:
                added += 1
    return changed, added, failed


def update(root, old_version, timeout=60, fetch=_get):
    return apply_zip(root, fetch(ZIP_URL, MAX_ZIP, timeout), old_version)
