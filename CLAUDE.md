# SanTTos Farm

App de Windows (Python 3.10–3.14 + Tkinter) com addons de World of Warcraft (Lua) que automatiza farms
no **WoW Forever** (Classic+ oficial da Blizzard, cliente moderno, `## Interface: 16001`, casa de leilão
nova `C_AuctionHouse`). Repositório: `lunsanttos-arch/Santtos-Farm` (**público**), branch `main`.

## Com quem você está falando
- O dono é o "dono das ideias": **não programa**. Ele pede, você faz o código inteiro, testa e entrega.
- Fale em **português do Brasil**, simples e direto. Sem jargão; explique o que mudou e o que ele faz no jogo.
- Telas **clean**: não poluir; mostrar informação só quando precisa.
- Farms **nunca param sozinhos**: só param no F8. Se outra janela ficar na frente, o app traz o WoW de volta.
- Ele joga no Forever; personagens têm nome e sobrenome (ex.: o couro vai pelo correio para "Santozza Gorn").
- Compra/automação contra as regras da Blizzard pode dar ban: já foi avisado e decidiu seguir.

## Como o app conversa com o jogo
- O addon **SanTTos Farm Telemetry** pinta uma faixa de células coloridas no canto superior esquerdo
  (linhas 1–3: estado do personagem; linha 4: navegação/posição). O app tira print da janela e decodifica
  (`prototype/strip.py`, `telemetry.py`, `nav_strip.py`). Cada linha tem magic + CRC24.
- O addon **SanTTos Leilão** pinta a **linha 5** (logo abaixo, mesma paleta) com o estado do leilão,
  correio e desencanto (`prototype/leilao.py` decodifica).
- Ações que o jogo exige "tecla de verdade" (comprar, desencantar, pegar correio, vender) são **macros**
  criados pelos addons e ligados a teclas livres (F6, F7, F9–F12, teclado numérico). O app aperta a tecla;
  o macro chama `/run` de uma função do addon que faz **um passo** por aperto.
- Movimento: o app segura/solta W e vira com A/D (`navigation.py`), seguindo pontos gravados.

## Mapa do código
- `prototype/app.py` — entrada (`python -m prototype.app`). `dashboard.py` — menu "Qual farm vamos fazer?"
  e abas. `farms.py` — cartões do menu.
- Farm de couro: `grind.py` (rota, combate, esfolar, vendedor, correio), `routeui.py` (gravar/rodar rota),
  `automatic.py`, `selected_cycle.py`, `two_mobs.py`, `skinning.py`, `survival.py`.
- Pesca: `fishing.py`, `fish_vision.py`, `fishui.py`.
- Leilão: `leilao.py` (linha 5, caminho leiloeiro→correio, `LeilaoPolicy` com as fases ABRIR LEILÃO →
  COMPRAR → IR AO CORREIO → PEGAR DO CORREIO → DESENCANTAR → IR AO LEILOEIRO → ESPERAR), `leilaoui.py` (aba).
- `addon_setup.py` instala os dois addons na pasta do WoW (aba Addon).
- `addon/SanTTosFarmTelemetry/Telemetry.lua` — faixa, macros STFVendedor/STFCorreio, `/stf`.
- `addon/SanTTosLeilao/Leilao.lua` — janela do leilão, preços (confere a essência/pó no leilão a cada
  rodada; Auctionator de reserva), lista de tipos que desencantam, macros STFLeilao/STFLeilaoEss/STFLeilaoPo,
  `/leilao`.
- `data/` — perfil, rotas e caminho do leilão do usuário (não versionar logs, prints e diagnósticos).
- Instalação no Windows: `INSTALAR.ps1` (baixa Python oficial com checksum, cria `.venv`), `INICIAR.bat`,
  `SanTTos Farm.exe`.

## Regras do Leilão (pedidas pelo dono)
- Antes de começar, o app pergunta: **Magic Essence** (compra armas) ou **Strange Dust** (compra roupas).
- Arma verde até nível 20 mais barata que 1 essência (Lesser até 15, Greater 16–20). Roupa verde até
  nível 25 mais barata que o Strange Dust médio que ela dá.
- Só tipos que desencantam: varinha, vara de pescar, arremesso, "diversos", camisa, tabardo e berloque
  ficam de fora. Item que falha 2 vezes ou que o jogo recusa vai para `naoDesencanta` e nunca mais é comprado.
- Só desencanta o que o próprio addon comprou (`paraDesencantar`).
- Ainda **não foi validado dentro do jogo**: a tabela de desencanto é a do clássico; o caminho até o
  correio e a abertura do correio são os pontos mais frágeis. Ajuste a partir do `data/session.log` que ele mandar.

## Testes (rode sempre antes de entregar)
- `pip install -r requirements.txt pytest`; precisa de Tkinter e da biblioteca `liblua5.3`
  (testes de Lua rodam o addon real via ctypes).
- Windows: `.venv\Scripts\python -m pytest -q`. Linux: `xvfb-run -a python -m pytest -q`.
- Em 0.11.2: 522 testes passando.

## Atualização pelo GitHub (0.12.0)
- `prototype/updater.py`: o app compara `__version__` local com o da `main` no GitHub e mostra
  "vX disponível · atualizar" no topo. Atualizar baixa o .zip da `main` e copia por cima, sem tocar
  em `data/`, `.venv/` e logs; o que muda vai para `backup-atualizacao/<versão antiga>/`.
- Duas pessoas mexem no app (o dono e um amigo), cada uma com o próprio Claude e a própria pasta
  (instalação por .zip, sem git). Antes de subir: clone/pull a `main`, aplique só as mudanças da pasta
  local que ainda não estão lá (nunca sobrescreva a `main` com uma pasta mais antiga), rode os testes,
  suba `__version__` acima do que está na `main` e dê push. Assim o outro recebe o aviso.
- `data/` não vai para o GitHub (perfil, rotas e logs são de cada um).

## Entregar uma versão
1. Suba `__version__` em `prototype/__init__.py` (e `__addon_version__` se mudar `Telemetry.lua`;
   `## Version` no `.toc` do Leilão se mudar `Leilao.lua`).
2. Atualize o topo do `COMECE-AQUI.txt` com o que mudou, em linguagem simples.
3. Testes passando → commit em `main` → push (sem isso o aviso de versão nova não aparece para ninguém).
4. Diga a ele: aba Addon > Atualizar, e `/reload` no WoW.
