"""Catálogo de cenários simulados e relatório em texto/JSON.

Uso (na pasta SanTTos-Farm):
    python -m prototype.sim_scenarios            # tabela no terminal
    python -m prototype.sim_scenarios --json r.json
    python -m prototype.sim_scenarios tres_social --trace   # transições de um cenário
"""
import argparse
import json
import sys

from .simulator import World, Mob, SimConfig, run


def _w(mobs, **cfg):
    return lambda: World(mobs(), SimConfig(**cfg))


SCENARIOS = {
    'parado': ('Um mob parado.', _w(lambda: [Mob(1, pos=(12, 0))])),
    'patrulha': ('Mob patrulhando em L enquanto o Druida se aproxima.',
                 _w(lambda: [Mob(1, pos=(15, 0), patrol=((15, 0), (15, 20), (0, 20)), speed=3)])),
    'patrulha_rapida': ('Mob andando rápido para longe.',
                        _w(lambda: [Mob(1, pos=(15, 0), patrol=((15, 0), (35, 0)), speed=5)])),
    'foge': ('Mob foge com vida baixa.',
             _w(lambda: [Mob(1, pos=(10, 0), hp=4, max_hp=4, flee_below=.3, flee_time=3)])),
    'dois_social': ('Dois mobs puxados juntos.',
                    _w(lambda: [Mob(1, pos=(10, 0), social=(2,)), Mob(2, pos=(12, 3))])),
    'tres_social': ('Três mobs puxados juntos.',
                    _w(lambda: [Mob(1, pos=(10, 0), social=(2, 3)), Mob(2, pos=(12, 3)), Mob(3, pos=(12, -3))])),
    'dois_sem_foco': ('Dois mobs, sem atalhos de foco.',
                      _w(lambda: [Mob(1, pos=(10, 0), social=(2,)), Mob(2, pos=(12, 3))], focus_keys=False)),
    'tres_sem_foco': ('Três mobs, sem atalhos de foco.',
                      _w(lambda: [Mob(1, pos=(10, 0), social=(2, 3)), Mob(2, pos=(12, 3)), Mob(3, pos=(12, -3))],
                         focus_keys=False)),
    'fim_combate_lento': ('Fim de combate atrasado 2,5 s.',
                          _w(lambda: [Mob(1, pos=(10, 0))], combat_end_delay=2.5)),
    'nao_esfolavel': ('Corpo sem couro.', _w(lambda: [Mob(1, pos=(10, 0), skinnable=False)])),
    'bystander_tab': ('Tab seleciona primeiro um NPC que não ataca.',
                      _w(lambda: [Mob(1, pos=(10, 0), social=(2,)), Mob(2, pos=(14, 3)), Mob(9, npc_id=555, pos=(8, 8))],
                         tab_order=(9, 2, 1))),
    'bystander_sem_foco': ('Tab pega NPC que não ataca e não há atalho de foco.',
                           _w(lambda: [Mob(1, pos=(10, 0), social=(2,)), Mob(2, pos=(14, 3)), Mob(9, npc_id=555, pos=(8, 8))],
                              tab_order=(9, 2, 1), focus_keys=False)),
    'guid_secreto': ('Identidade do alvo indisponível durante o combate.',
                     _w(lambda: [Mob(1, pos=(10, 0))], secret_identity_in_combat=True)),
    'guid_secreto_dois': ('Dois mobs com identidade indisponível em combate.',
                          _w(lambda: [Mob(1, pos=(10, 0), social=(2,)), Mob(2, pos=(12, 3))],
                             secret_identity_in_combat=True)),
    'add_no_saque': ('Outro mob ataca durante o saque/esfola.',
                     _w(lambda: [Mob(1, pos=(10, 0)), Mob(2, pos=(25, 0), aggro_at=8.0)])),
    'evade': ('Mob some vivo no meio da luta (evade/fase).',
              _w(lambda: [Mob(1, pos=(10, 0), hp=10, max_hp=10, evade_at=5.0)])),
}

# Resultado esperado: corpos saqueados e se o ciclo pode terminar bem.
EXPECTED = {
    'parado': {1}, 'patrulha': {1}, 'patrulha_rapida': {1}, 'foge': {1},
    'dois_social': {1, 2}, 'tres_social': {1, 2, 3}, 'dois_sem_foco': {1, 2},
    'tres_sem_foco': {2, 3}, 'fim_combate_lento': {1}, 'nao_esfolavel': {1},
    'bystander_tab': {1, 2}, 'bystander_sem_foco': {2}, 'guid_secreto': {1},
    'guid_secreto_dois': {1, 2}, 'add_no_saque': {1, 2}, 'evade': set(),
}


def policy(mode):
    from .automatic import AutoPolicy, AutoSettings
    from .selected_cycle import SelectedCyclePolicy
    settings = AutoSettings(cast_interval=1.0, maximum_session=120 if mode == 'cycle' else 300)
    return (SelectedCyclePolicy if mode == 'cycle' else AutoPolicy)(settings, bear=True)


def play(name, mode):
    world = SCENARIOS[name][1]()
    return run(policy(mode), world, stop_on_next_after=0)


def summarize(name, mode, result):
    return {'cenario': name, 'modo': mode, 'descricao': SCENARIOS[name][0],
            'estado_final': result.final.state, 'motivo_final': result.final.reason,
            'tempo': round(result.elapsed, 1), 'saqueados': sorted(result.looted),
            'esfolados': sorted(result.skinned), 'em_combate_no_fim': result.world.combat,
            'vida_final': round(result.world.hp, 2),
            'ok': result.looted == EXPECTED[name] and not result.world.combat}


def main(argv=None):
    parser = argparse.ArgumentParser(description='Cenários simulados do SanTTos Farm')
    parser.add_argument('names', nargs='*', help='cenários (padrão: todos)')
    parser.add_argument('--mode', choices=('cycle', 'farm', 'both'), default='both')
    parser.add_argument('--json', help='grava o relatório completo neste arquivo')
    parser.add_argument('--trace', action='store_true', help='mostra as transições de estado')
    args = parser.parse_args(argv)
    names = args.names or list(SCENARIOS)
    modes = ('cycle', 'farm') if args.mode == 'both' else (args.mode,)
    rows, full = [], []
    for name in names:
        for mode in modes:
            result = play(name, mode)
            row = summarize(name, mode, result)
            rows.append(row)
            full.append({**row, 'transicoes': result.transitions, 'acoes': result.actions})
            mark = 'OK ' if row['ok'] else 'ERR'
            print(f"{mark} {name:20s} {mode:5s} {row['tempo']:5.1f}s saque={row['saqueados']} "
                  f"esfola={row['esfolados']} -> {row['estado_final']}: {row['motivo_final']}")
            if args.trace:
                for t in result.transitions:
                    print(f"    {t['t']:6.2f} {str(t['de']):22s} -> {t['para']:22s} "
                          f"{str(t['acao'] or ''):9s} {t['motivo']}")
    if args.json:
        with open(args.json, 'w', encoding='utf-8') as handle:
            json.dump(full, handle, ensure_ascii=False, indent=1)
    failed = [r for r in rows if not r['ok']]
    print(f"\n{len(rows)-len(failed)}/{len(rows)} cenários dentro do esperado.")
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
