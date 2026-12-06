"""Diagnóstico local de dados já públicos/decodificados; sem imagem ou uploads."""
from dataclasses import asdict
from copy import deepcopy
import json
from pathlib import Path
from tkinter import TclError
from . import __version__
from .telemetry import unavailable_capabilities


def make_diagnostic(profile, packet=None, observation=None, *, state, reason, live, stage='leitura', transitions=None):
    record = deepcopy({
        'app_version':__version__, 'state':state, 'reason':reason, 'live':live,
        'stage':stage,
        'profile':{key:profile.get(key) for key in ('class','combat_mode','operation','keys')},
        'calibration':{'geometry':profile.get('geometry'),'regions':profile.get('regions',{})},
        'unavailable':unavailable_capabilities(packet,require_skin=profile.get('operation')=='farm') if packet else None,
        'packet':asdict(packet) if packet else None,
        'observation':asdict(observation) if observation else None,
    })
    if transitions:
        # Últimas transições de estado (de→para, motivo, ação e pacote decodificado).
        record['transicoes']=deepcopy(list(transitions))
    return record


def write_diagnostic(directory,record):
    path=Path(directory)/'diagnostico.json'
    temporary=path.with_suffix('.tmp')
    temporary.write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8')
    temporary.replace(path)
    return path


def save_diagnostic(directory, profile, packet, observation, *, state, reason, live):
    return write_diagnostic(directory,make_diagnostic(profile,packet,observation,state=state,reason=reason,live=live))


def capture_diagnostic(app, profile=None, packet=None, observation=None, *, state, reason, live=False, stage='preparação', transitions=None):
    record=make_diagnostic(profile if profile is not None else getattr(app,'profile',{}),packet,observation,
                           state=state,reason=reason,live=live,stage=stage,transitions=transitions)
    app.diagnostic_record=record  # Disponível mesmo quando o arquivo não pode ser salvo.
    try:
        write_diagnostic(app.data,record)
    except OSError:
        if getattr(app,'log',None): app.log.exception('Diagnóstico mantido em memória; falha ao salvar o arquivo')
    return record


def diagnostic_text(app):
    record=getattr(app,'diagnostic_record',None)
    if record is None:
        path=app.data/'diagnostico.json'
        try:
            record=json.loads(path.read_text(encoding='utf-8'))
        except (OSError,ValueError):
            reason=getattr(app,'last_error',None) or 'Verificação ainda não concluída.'
            try:
                from .vision import validate_profile
                validate_profile(getattr(app,'profile',{}),app.data)
            except Exception as exc:
                reason=str(exc)
            record=capture_diagnostic(app,state='PREPARAÇÃO',reason=reason)
    return json.dumps(record,ensure_ascii=False,indent=2)


def copy_text(app,text):
    try:
        app.root.clipboard_clear()
        app.root.clipboard_append(text)
        message='Texto copiado. Cole na conversa.'
    except (OSError,RuntimeError,TclError) as exc:
        message='A cópia automática falhou. Selecione o texto e use Ctrl+C ou Salvar texto. '+str(exc)
    # A confirmação fica no painel de diagnóstico; preserva o erro do rodapé.
    status=getattr(getattr(app,'ui',None),'diagnostic_status',None)
    if status is not None: status.configure(text=message)
    return message


def copy_diagnostic(app):
    text=diagnostic_text(app)
    show=getattr(getattr(app,'ui',None),'show_diagnostic',None)
    if show: show(text)
    copy_text(app,text)
    return text
