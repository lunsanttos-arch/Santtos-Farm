"""Relatório de rendimento por tipo de mob, a partir do SavedVariables do addon.

O WoW grava WTF/Account/<conta>/<reino>/<personagem>/SavedVariables/
SanTTosFarmTelemetry.lua ao sair ou em /reload. Preços opcionais: data/precos.json
com {"id_do_item": preço_em_cobre}.
"""
import json
from pathlib import Path


class LuaError(ValueError):
    pass


def parse_lua_table(text):
    """Lê o subconjunto de Lua que o WoW usa em SavedVariables (tabelas, números, textos, booleanos)."""
    i, n = 0, len(text)

    def skip():
        nonlocal i
        while i < n:
            if text[i].isspace():
                i += 1
            elif text.startswith('--', i):
                end = text.find('\n', i)
                i = n if end < 0 else end+1
            else:
                break

    def string():
        nonlocal i
        quote = text[i]
        i += 1
        out = []
        while i < n and text[i] != quote:
            if text[i] == '\\' and i+1 < n:
                i += 1
                out.append({'n': '\n', 't': '\t'}.get(text[i], text[i]))
            else:
                out.append(text[i])
            i += 1
        i += 1
        return ''.join(out)

    def value():
        nonlocal i
        skip()
        if i >= n:
            raise LuaError('fim inesperado')
        c = text[i]
        if c == '{':
            return table()
        if c in '"\'':
            return string()
        start = i
        while i < n and (text[i].isalnum() or text[i] in '.-+_eE'):
            i += 1
        word = text[start:i]
        if word == 'true':
            return True
        if word == 'false':
            return False
        if word == 'nil':
            return None
        try:
            number = float(word)
        except ValueError:
            raise LuaError(f'valor inválido: {word!r}')
        return int(number) if number.is_integer() else number

    def table():
        nonlocal i
        i += 1
        result, index = {}, 1
        while True:
            skip()
            if i < n and text[i] == '}':
                i += 1
                return result
            if text[i] == '[':
                i += 1
                key = value()
                skip()
                if text[i] != ']':
                    raise LuaError('esperado ]')
                i += 1
                skip()
                if text[i] != '=':
                    raise LuaError('esperado =')
                i += 1
                result[key] = value()
            else:
                save = i
                start = i
                while i < n and (text[i].isalnum() or text[i] == '_'):
                    i += 1
                name = text[start:i]
                skip()
                if name and i < n and text[i] == '=':
                    i += 1
                    result[name] = value()
                else:
                    i = save
                    result[index] = value()
                    index += 1
            skip()
            if i < n and text[i] in ',;':
                i += 1

    result = {}
    while True:
        skip()
        if i >= n:
            return result
        start = i
        while i < n and (text[i].isalnum() or text[i] == '_'):
            i += 1
        name = text[start:i]
        skip()
        if not name or i >= n or text[i] != '=':
            raise LuaError('atribuição esperada')
        i += 1
        result[name] = value()


def find_saved_variables(wow_dir):
    root = Path(wow_dir)/'WTF'/'Account'
    if not root.is_dir():
        return []
    return sorted(root.glob('*/*/*/SavedVariables/SanTTosFarmTelemetry.lua'),
                  key=lambda p: p.stat().st_mtime, reverse=True)


def load_prices(data_dir):
    path = Path(data_dir)/'precos.json'
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
        return {int(k): float(v) for k, v in raw.items() if str(k).isdigit()}
    except (OSError, ValueError, TypeError):
        return {}


def money(copper):
    copper = int(round(copper))
    g, s, c = copper//10000, copper//100 % 100, copper % 100
    return (f'{g}g ' if g else '')+(f'{s}s ' if s or g else '')+f'{c}c'


def rank(db, prices):
    rows = []
    for npc, entry in (db.get('yield') or {}).items():
        if not isinstance(entry, dict):
            continue
        skins = int(entry.get('skins') or 0)
        kills = int(entry.get('kills') or 0)
        names = entry.get('names') or {}
        skin = entry.get('skin') or {}
        body = entry.get('body') or {}
        per_skin = {item: qty/skins for item, qty in skin.items()} if skins else {}
        value_skin = sum(prices.get(int(item), 0)*qty for item, qty in per_skin.items())
        value_body = sum(prices.get(int(item), 0)*qty for item, qty in body.items())/kills if kills else 0
        rows.append({'npc': npc, 'name': entry.get('name') or f'NPC {npc}', 'kills': kills, 'skins': skins,
                     'per_skin': per_skin, 'names': names, 'value': value_skin+value_body,
                     'leather': sum(per_skin.values())})
    rows.sort(key=lambda r: (r['value'], r['leather'], r['skins']), reverse=True)
    return rows


def report(app):
    wow_dir = app.profile.get('wow_dir')
    if not wow_dir:
        return ('A pasta do WoW ainda não é conhecida. Em Preparar, clique em "Instalar / atualizar addon" '
                'e selecione o Wow.exe; depois volte aqui.')
    files = find_saved_variables(wow_dir)
    if not files:
        return ('Nenhum dado de rendimento salvo ainda. Mate e esfole alguns mobs com o addon 0.7.0 e digite '
                '/reload no WoW (ou saia do jogo) para o WoW gravar o arquivo.')
    db = parse_lua_table(files[0].read_text(encoding='utf-8', errors='replace')).get('SanTTosFarmDB') or {}
    prices = load_prices(app.data)
    rows = rank(db, prices)
    if not rows:
        return 'O arquivo existe, mas ainda não há saques registrados pelo addon 0.7.0.'
    seen = {}
    lines = [f'Rendimento por tipo de mob  ·  personagem: {files[0].parents[1].name}', '']
    for pos, row in enumerate(rows, 1):
        value = f'  ·  ~{money(row["value"])} por abate' if row['value'] else ''
        lines.append(f'{pos}. {row["name"]} (NPC {row["npc"]}): {row["kills"]} saques, {row["skins"]} esfolas{value}')
        for item, qty in sorted(row['per_skin'].items(), key=lambda kv: -kv[1]):
            label = row['names'].get(item, f'item {item}')
            seen[int(item)] = label
            lines.append(f'     {qty:.2f} × {label} por esfola')
    template = Path(app.data)/'precos.json'
    if not template.exists() and seen:
        template.write_text(json.dumps({str(k): 0 for k in seen}, indent=1), encoding='utf-8')
        lines += ['', f'Criei {template.name} com os itens vistos. Coloque o preço em cobre (1 prata = 100) '
                      'para ordenar por valor.']
    elif not prices:
        lines += ['', 'Sem preços em data/precos.json: a ordem usa a quantidade de couro por esfola.']
    return '\n'.join(lines)
