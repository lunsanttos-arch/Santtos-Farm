# SanTTos Farm 0.8.0 — Pesca

## Novo
- **Aba 🎣 Pesca** (fishui.py): tecla da Pesca, sensibilidade, horas, espaços livres, parar em combate,
  imagens de diagnóstico, botões **Ensaio** (um lançamento sem clicar) e **Pescar**.
- **fish_vision.py:** acha a boia pela diferença de vermelho entre a foto antes do lançamento e depois;
  percebe a fisgada por descida, afundamento ou respingo, comparando com o balanço medido na própria água.
- **fishing.py:** política por fases (foto → lançar → achar → observar → fisgou → puxar → peixe → pausa),
  no mesmo estilo das políticas do farm. Usa a faixa do addon que já existe: conjurando, saque aberto,
  contador de saques, combate, bolsas e erros do jogo.
- **windows.py:** `move_cursor` e `click_at` (leva o mouse até a boia e dá clique direito).

## Addon
Sem mudança (continua 0.7.14). Não precisa reinstalar.

## Testes
20 testes novos em tests/test_fishing.py: detector em água sintética com ondas e vermelho fixo,
política (ciclo completo, ensaio, combate, morte, bolsas, recusas, boia não achada, sem fisgada,
cliques sem peixe, fim da sessão) e executor ponta a ponta lendo imagens com a faixa do addon
(14 peixes em 16 lançamentos em 2 minutos simulados).
Suíte: 409 aprovados. Os 2 testes de painel em test_vendor.py já falhavam antes desta versão.

## Correção 0.8.0b (zona cheia, testado com o print real)
- Tecla da Pesca aceita `-`, `=` e `num 1`; a mensagem mostra o que foi digitado.
- Vermelho escuro: a pena ao entardecer tinha R entre 41 e 54; o limite caiu de 70 para 32.
- Só aceita vermelho novo (≥ 50% do candidato) que se repete em dois quadros; boias que já estavam
  na água são ignoradas.
- Confirmação pelo cursor do WoW (GetCursorInfo): passa o mouse sobre cada candidato e só aceita
  o que muda o cursor (a sua boia). Se o cursor nunca mudar na sessão, fica com o melhor candidato.
- Pessoa passando na frente: mudança na área grande em volta da boia não conta como fisgada.
- Botão **Marcar a água** e área padrão sem o alto da tela (bandeiras, árvores).
- 7 testes novos (água cheia de boias, outro jogador lançando junto, gente passando na frente).

## Ajuste da fisgada (06/12, com a sessão real de 24 lançamentos)
- Boia achada e confirmada pelo mouse em todos os lançamentos.
- As fisgadas falsas eram o balanço normal da boia: desce 3-9 px e perde até 25% do vermelho.
  As fisgadas reais: desce 33-42 px e perde 55-92% do vermelho.
- Nova regra: desceu 15 px ou mais (e perdeu pelo menos 20% do vermelho) ou perdeu 40% do vermelho.
  O limite cresce sozinho com o balanço que a boia já mostrou.
- Reprise nos 23 cliques registrados: as 19 fisgadas falsas seriam ignoradas e os 3 peixes continuariam pescados.
- Clique mais rápido depois da fisgada (0,10-0,25 s).
