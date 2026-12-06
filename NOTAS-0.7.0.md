# SanTTos Farm 0.7.0 — Rota

## Novo
- **Addon:** 4ª linha da faixa com posição no mundo (UnitPosition), direção (GetPlayerFacing),
  mapa, atalhos de movimento, distância do alvo, elite/raro, comendo, morto. Assinatura e CRC próprios;
  sem ela o resto do app funciona igual. Registra por tipo de NPC o que saiu no saque e na esfola.
- **navigation.py:** gravação de rota (ponto a cada 8 jd), ponto seguro, condução por W/A/D com
  destravamento (pula, contorna, pula o ponto) e calibração automática dos eixos (8 convenções).
- **survival.py:** poção em combate (com recarga), fuga ao ponto seguro sem parar para virar,
  descanso com cura e comida.
- **grind.py:** orquestrador da rota. Patrulha → Tab → luta/coleta (mesma rotina do farm contínuo,
  incluindo vários agressores) → segue. Defende quando atacado, vira para achar agressor fora da
  visão, ignora elites, evita mob do qual fugiu, volta ao ponto seguro com bolsas cheias ou fim de sessão.
- **routeui.py:** aba Rota (gravar, sobrevivência, rodar, rendimento) e executor com teclas seguradas.
- **yields.py:** lê o SavedVariables do addon e ordena os mobs por couro por esfola ou por valor
  (preços opcionais em data/precos.json).

## Sobre "APIs com informações dos mobs"
A API web da Blizzard não traz NPCs comuns (o endpoint de criaturas cobre pets e montarias) e os
sites do Forever ainda avisam que muitos dados são do jogo original. Por isso o rendimento é
aprendido no próprio jogo pelo addon.

## Testes
14 cenários de rota no simulador (patrulha, eixos trocados, fuga e sobrevivência, começar ferido,
defesa, elite, bolsas cheias, morte), teste ponta a ponta do executor lendo imagens da faixa,
testes do addon (posição, direção, rendimento) e do relatório. 298 testes no total.

## Limites conhecidos
- Fugir em WoW nem sempre funciona: se o mob for tão rápido quanto você, a fuga só ganha distância.
- Obstáculos: o app pula, contorna e, preso, segue para o próximo ponto. Grave a rota em terreno aberto.
- A posição pode não existir em instâncias; use em mundo aberto.
