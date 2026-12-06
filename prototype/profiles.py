"""Perfil de Druida novo: usa mana e não presume Forma Felina aprendida."""
from copy import deepcopy


def is_bear(profile):
    return profile.get('class') == 'druid' and profile.get('combat_mode') == 'bear'


def restore_druid(profile):
    """Migra uma vez o perfil herdado; depois respeita a escolha na interface."""
    if profile.get('combat_profile_version') != 1 or is_bear(profile):
        result=druid_bear(profile)
    else:
        result=druid_starter(profile)
    result['combat_profile_version']=1
    return result


def druid_bear(profile=None):
    """Ataque por tecla/macro; não interpreta a barra de fúria como mana.

    A transformação e a escolha de habilidades ficam com o jogador/macro.
    Vida, alvo e eventos reais de coleta continuam sendo conferidos.
    """
    result = deepcopy(profile or {})
    previous_mode = result.get('combat_mode')
    result.update({'version':4, 'class':'druid', 'combat_mode':'bear', 'profession':'Skinning'})
    result['combat_profile_version']=1
    if result.get('operation') not in ('cycle', 'farm'):
        result['operation'] = 'cycle'
    result.setdefault('regions', {}).pop('cat', None)
    result['keys'] = {'attack':result.get('keys', {}).get('attack', '1')}
    result.setdefault('automatic', {}).setdefault('maximum_session', 60)
    if previous_mode != 'bear':
        result['automatic']['cast_interval'] = 1.0
        result['policy'] = {'cast_interval':1.0, 'minimum_mana':.15}
    result.setdefault('targeting', {}).setdefault('attack_neutral', True)
    return result


def uses_mana(profile):
    return profile.get('class')=='warlock' or (profile.get('class')=='druid' and profile.get('combat_mode','starter')=='starter')


def druid_starter(profile=None):
    result=deepcopy(profile or {})
    previous=result.get('class')
    result.update({'version':3,'class':'druid','combat_mode':'starter','profession':'Skinning'})
    result.setdefault('operation','cycle')
    if previous!='druid' or result['operation']=='starter':
        result['operation']='cycle'
    regions=result.setdefault('regions',{})
    if previous in ('feral',) or (previous=='druid' and profile.get('combat_mode')=='feral'):
        regions.pop('energy',None)  # Energia felina não é uma calibração válida de mana.
    regions.pop('cat',None)
    result.setdefault('keys',{}).setdefault('attack','1')
    result['keys']={'attack':result['keys']['attack']}
    if previous=='feral' or (previous=='druid' and profile.get('combat_mode')=='feral'):
        result['policy']={'cast_interval':3.0,'minimum_mana':.15}
    result.setdefault('policy',{'cast_interval':3.0,'minimum_mana':.15})
    result.setdefault('automatic',{}).setdefault('maximum_session',60)
    result.setdefault('targeting',{}).setdefault('attack_neutral',True)
    return result
