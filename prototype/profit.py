"""Rentabilidade por dia (pedido de 03/12).

Junta três fontes:
- o caderno diário do addon 0.7.15 (SanTTosFarmDB.ledger no SavedVariables, gravado em /reload);
- as sessões da rota (data/sessoes.json, gravado pelo app no fim de cada rota) para as horas;
- os preços por item (data/precos.json, em cobre) — o couro vai para o personagem secundário
  vender, então o valor dele é estimado pelo preço que o jogador informar.
"""
import json
import re
from datetime import datetime
from pathlib import Path

from . import yields

SESSIONS = 'sessoes.json'


# ------------------------------------------------------------------ preços
def parse_price(text):
    """'1g 20s 5c', '35s', '80c' ou um número (prata) -> cobre. Vazio -> None."""
    text = str(text).strip().lower().replace(',', '.')
    if not text:
        return None
    parts = re.findall(r'(\d+(?:\.\d+)?)\s*([gsc]?)', text)
    if not parts or re.sub(r'[\d.\sgsc]', '', text):
        raise ValueError(f'Preço inválido: {text!r}. Use 1g 20s, 35s, 80c ou só o número em prata.')
    total = 0.0
    for number, unit in parts:
        total += float(number)*{'g': 10000, 's': 100, 'c': 1, '': 100}[unit]
    return int(round(total))


def save_prices(data_dir, prices):
    path = Path(data_dir)/'precos.json'
    path.write_text(json.dumps({str(k): int(v) for k, v in sorted(prices.items()) if v}, indent=1),
                    encoding='utf-8')
    return path


# ------------------------------------------------------------------ sessões
def record_session(data_dir, started, ended, policy, errand=None):
    """Acrescenta a sessão em data/sessoes.json (guarda as últimas 500)."""
    path = Path(data_dir)/SESSIONS
    try:
        sessions = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        sessions = []
    sessions.append({'inicio': started.isoformat(timespec='seconds'), 'fim': ended.isoformat(timespec='seconds'),
                     'minutos': round((ended-started).total_seconds()/60, 1),
                     'abates': getattr(policy, 'kills', 0), 'esfolas': getattr(policy, 'skins', 0),
                     'vendas': getattr(policy, 'sales', 0), 'envios': getattr(policy, 'mails', 0),
                     'tarefa': errand or 'rota'})
    path.write_text(json.dumps(sessions[-500:], indent=1, ensure_ascii=False), encoding='utf-8')
    return path


def hours_by_day(data_dir):
    try:
        sessions = json.loads((Path(data_dir)/SESSIONS).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for s in sessions:
        if s.get('tarefa', 'rota') != 'rota':
            continue
        day = str(s.get('inicio', ''))[:10]
        out[day] = out.get(day, 0)+float(s.get('minutos') or 0)/60
    return out


# ------------------------------------------------------------------ cálculo
def day_numbers(d, prices):
    skin = {int(k): v for k, v in (d.get('skin') or {}).items()}
    mailed = {int(k): v for k, v in (d.get('mailed') or {}).items()}
    leather = sum(prices.get(item, 0)*qty for item, qty in skin.items())
    sent = sum(prices.get(item, 0)*qty for item, qty in mailed.items())
    coin, sold = float(d.get('coin') or 0), float(d.get('sold') or 0)
    costs = float(d.get('repair') or 0)+float(d.get('postage') or 0)
    missing = sorted(item for item, qty in skin.items() if qty and not prices.get(item))
    return {'kills': int(d.get('kills') or 0), 'skins': int(d.get('skins') or 0), 'skin': skin, 'mailed': mailed,
            'leather': leather, 'sent': sent, 'coin': coin, 'sold': sold, 'costs': costs,
            'crafted': int(d.get('crafted') or 0), 'total': leather+coin+sold-costs, 'missing': missing}


def load_ledger(app):
    wow_dir = app.profile.get('wow_dir')
    if not wow_dir:
        raise ValueError('A pasta do WoW ainda não é conhecida. Em Preparar, use "Instalar / atualizar addon" '
                         'e selecione o Wow.exe.')
    files = yields.find_saved_variables(wow_dir)
    if not files:
        raise ValueError('O WoW ainda não gravou dados do addon. Digite /reload no jogo (ou saia) e tente de novo.')
    db = yields.parse_lua_table(files[0].read_text(encoding='utf-8', errors='replace')).get('SanTTosFarmDB') or {}
    return db, files[0]


def item_names(db):
    names = {}
    for d in (db.get('ledger') or {}).values():
        if isinstance(d, dict):
            names.update({int(k): v for k, v in (d.get('names') or {}).items()})
    for entry in (db.get('yield') or {}).values():
        if isinstance(entry, dict):
            for k, v in (entry.get('names') or {}).items():
                names.setdefault(int(k), v)
    return names


def report_text(db, prices, hours, character='', days=14):
    ledger = {k: v for k, v in (db.get('ledger') or {}).items() if isinstance(v, dict)}
    if not ledger:
        return ('Ainda não há dados por dia. O caderno diário começa com o addon 0.7.15: instale o addon, farme e '
                'digite /reload no WoW para gravar. (O relatório antigo "Ver o que cada mob rende" continua valendo.)')
    names = item_names(db)
    label = lambda item: names.get(item, f'item {item}')
    m = yields.money
    lines = [f'Rentabilidade por dia{"  ·  " + character if character else ""}', '']
    totals, active, all_missing = [], 0, set()
    for day in sorted(ledger, reverse=True)[:days]:
        n = day_numbers(ledger[day], prices)
        h = hours.get(day)
        per_hour = f'  ·  {m(n["total"]/h)}/hora em {h:.1f} h' if h else ''
        lines.append(f'{day}: ~{m(n["total"])} no dia{per_hour}')
        lines.append(f'   {n["kills"]} abates, {n["skins"]} esfolas'
                     + (f', {n["crafted"]} Light Leather fabricados' if n['crafted'] else ''))
        if n['skin']:
            top = sorted(n['skin'].items(), key=lambda kv: -kv[1])
            lines.append('   Couro: '+', '.join(f'{qty}× {label(item)}' for item, qty in top[:6]))
        lines.append(f'   Couro estimado {m(n["leather"])}  +  moedas do saque {m(n["coin"])}  +  vendedor {m(n["sold"])}'
                     f'  −  conserto/selos {m(n["costs"])}')
        if n['mailed']:
            lines.append(f'   Enviado ao secundário: {sum(n["mailed"].values())} itens'
                         + (f' (~{m(n["sent"])})' if n['sent'] else ''))
        lines.append('')
        if n['kills'] or n['skins']:
            totals.append((n['total'], h))
            active += 1
        all_missing.update(n['missing'])
    if totals:
        avg = sum(t for t, _ in totals)/len(totals)
        hours_known = [(t, h) for t, h in totals if h]
        lines.append(f'Média: ~{m(avg)} por dia farmado ({active} dias)  ·  projeção de 30 dias: ~{m(avg*30)}')
        if hours_known:
            per_h = sum(t for t, _ in hours_known)/sum(h for _, h in hours_known)
            lines.append(f'Média por hora de rota: ~{m(per_h)}')
    if all_missing:
        lines += ['', 'Sem preço (o valor do couro está subestimado): '
                  + ', '.join(label(i) for i in sorted(all_missing))
                  + '. Clique em "Preços dos itens" e coloque quanto o secundário consegue em cada um.']
    return '\n'.join(lines)


def report(app):
    try:
        db, path = load_ledger(app)
    except ValueError as exc:
        return str(exc)
    return report_text(db, yields.load_prices(app.data), hours_by_day(app.data), path.parents[1].name)


# ------------------------------------------------------------------ números da aba (26/12)
# "O rendimento nunca funcionou": o app lia só o personagem que o WoW gravou por último — o
# secundário, que entra para vender e não farma. Agora lê todos: quem mais matou é o farm e os
# outros contam como vendedores (moedas que entraram). A aba mostra só números.
LEATHER_ENDINGS = ('leather', 'hide', 'scraps')
LEATHER_STARTS = ('couro', 'pele', 'retalho')
KNOWN_LEATHER = {783, 2318, 2319, 2934, 4232, 4234, 4235, 4236, 4304, 8169, 8170, 8171, 249427, 249428}


def is_leather(item, names):
    name = str(names.get(item) or '').strip().lower()
    if not name:
        return item in KNOWN_LEATHER
    return name.endswith(LEATHER_ENDINGS) or name.startswith(LEATHER_STARTS)


def load_characters(app):
    """[(personagem, SanTTosFarmDB)] de todos os personagens desta conta que têm o addon."""
    wow_dir = app.profile.get('wow_dir')
    if not wow_dir:
        raise ValueError('A pasta do WoW ainda não é conhecida: use Preparar > Instalar / atualizar addon.')
    out = []
    for path in yields.find_saved_variables(wow_dir):
        try:
            db = yields.parse_lua_table(path.read_text(encoding='utf-8', errors='replace')).get('SanTTosFarmDB')
        except (OSError, ValueError):
            continue
        if isinstance(db, dict):
            out.append((path.parents[1].name, db))
    if not out:
        raise ValueError('O WoW ainda não gravou dados do addon. Digite /reload no jogo e clique em Atualizar.')
    return out


def _ledger(db):
    return {k: v for k, v in (db.get('ledger') or {}).items() if isinstance(v, dict)}


def summary(characters, sessions, days=7):
    """Números da aba: couro por dia e por sessão (cada tipo) e ganho médio, nos últimos dias farmados."""
    kills = lambda db: sum(int(d.get('kills') or 0) for d in _ledger(db).values())
    characters = list(characters)
    farm_name, farm = max(characters, key=lambda c: kills(c[1]))
    ledger = _ledger(farm)
    active = sorted((day for day, d in ledger.items() if int(d.get('kills') or 0) > 0), reverse=True)[:days]
    if not active:
        return None
    names = item_names(farm)
    count = sum(1 for s in sessions if s.get('tarefa', 'rota') == 'rota' and int(s.get('esfolas') or 0) > 0
                and str(s.get('inicio', ''))[:10] in active) or len(active)
    totals, crafted, gain = {}, 0, 0.0
    for day in active:
        d = ledger[day]
        for item, qty in (d.get('skin') or {}).items():
            item = int(item)
            if is_leather(item, names):
                totals[item] = totals.get(item, 0)+int(qty)
        crafted += int(d.get('crafted') or 0)
        gain += float(d.get('coin') or 0)+float(d.get('sold') or 0)-float(d.get('repair') or 0)-float(d.get('postage') or 0)
    sellers = []
    for name, db in characters:
        if name == farm_name:
            continue
        got = sum(float((_ledger(db).get(day) or {}).get('coin') or 0) for day in active)
        if got:
            sellers.append(name)
            gain += got
    rows = [(names.get(item, f'item {item}'), qty/len(active), qty/count)
            for item, qty in sorted(totals.items(), key=lambda kv: -kv[1])]
    if crafted:
        rows.append(('Light Leather fabricado', crafted/len(active), crafted/count))
    return {'farm': farm_name, 'sellers': sellers, 'days': len(active), 'sessions': count, 'rows': rows,
            'gain_day': gain/len(active), 'gain_session': gain/count}


def load_sessions(data_dir):
    try:
        return json.loads((Path(data_dir)/SESSIONS).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
