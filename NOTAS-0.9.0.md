# SanTTos Farm 0.9.0 — Menu de entrada

- O app abre no menu **Qual farm vamos fazer?**, com um cartão por farm: Farm de couro e Pesca.
  Mineração e Herbalismo aparecem como "em breve".
- Ao escolher um farm, só as abas dele aparecem (couro: Farm, Preparar, Avançado; pesca: Pesca).
  A aba **⌂ Início** volta ao menu. O último farm usado fica marcado.
- Com um farm rodando, o app não deixa abrir outro (pare com F8 antes).
- Rodapé: vida, alvo e esfolas só aparecem no farm de couro.
- Farm novo no futuro: um item em `prototype/farms.py` (nome, ícone, descrição e abas).
- Testes: tests/test_menu.py (5 testes).

## Ícone e SanTTos Farm.exe
- Ícone novo (assets/santtos.ico e .png): brasão roxo e dourado com o "S", espada (couro) e vara de pesca
  cruzadas. Nos tamanhos pequenos (16-32 px) só o escudo com o S. Aparece no app, na barra de tarefas e no .exe.
  Para redesenhar: `python tools/make_icon.py`.
- **SanTTos Farm.exe** na pasta principal: lançador com o ícone. Abre o app da mesma pasta sem janela preta.
  Na primeira vez sem instalação, roda o INSTALAR.bat; se o app fechar com erro, mostra a mensagem e grava
  data/erro-ao-abrir.txt; na primeira abertura oferece um atalho na área de trabalho.
  Ele não leva o programa dentro: atualizar os .py não exige gerar o .exe de novo.
  Para gerar de novo (só se mudar o ícone): tools/launcher/GERAR-EXE.bat.
- O INICIAR.bat continua funcionando como antes.

## Aba Addon (canto direito, para todos os farms e para PC novo)
- Aba **🧩 Addon** sempre visível no canto direito, com bolinha verde (ok) ou amarela (precisa de atenção).
- Mostra a situação (instalado e atualizado / desatualizado / não instalado neste PC), a pasta do WoW e
  um botão principal que muda conforme o caso: Instalar, Atualizar ou Reinstalar (sem pedir o Wow.exe de novo).
- **Testar agora**: lê a tela do WoW e confere faixa do addon, linha de navegação, Saque automático e
  tecla Interagir com alvo.
- No menu de entrada aparece só um aviso quando o addon precisa de atenção.
- Trocar de PC: copiar a pasta SanTTos-Farm inteira, abrir o SanTTos Farm.exe (o instalador recria o
  Python/.venv se precisar) e clicar em Instalar addon.
- O botão antigo da aba Preparar continua lá.

## Pesca: puxada mais rápida e no lugar certo (06/12, 50 puxadas analisadas)
- Só 9 de ~50 puxadas deram peixe. Cerca de 15 eram fisgadas reais (boia descendo 30-50 px), mas o
  clique ia no lugar onde a boia boiava antes; em 3 delas o clique nem pegou na boia.
- Agora o app clica onde a boia está no quadro da fisgada, confere pelo cursor do WoW (ponto atual,
  depois o ponto antigo) e segue a boia que deriva com a água enquanto espera.
- Puxada na hora: sem espera depois de ver a fisgada (antes ~0,4 s) e quadros mais seguidos enquanto observa.
- O log registra cada puxada (evento fish_click): ponto clicado, se o cursor confirmou e o tempo da
  fisgada até o clique, para a próxima análise.

## Pesca: nunca clicar fora da boia (06/12, 03:23)
- Sessão das 03:23: 4 boias novas ao mesmo tempo, nenhuma confirmada pelo cursor; o app ficou com a melhor
  delas, o clique caiu na água e, com "Clique para mover" ligado, o personagem andou. Os lançamentos
  seguintes foram recusados e a pesca parou.
- Agora, com "Clique para mover" ligado (ou depois que o cursor já confirmou uma vez), o app só trava numa
  boia confirmada pelo cursor e só clica com o cursor em cima dela. Sem confirmação, não clica.
- A imagem da fisgada passou a ser salva depois do clique (atrasava a puxada em ~0,3 s; puxada medida: 0,49 s).

## Pesca: ajuste automático em vez de parar
- Não para mais por "5 cliques seguidos sem peixe" nem por "6 pescas sem perceber a fisgada".
- Clicou e não veio peixe: a sensibilidade baixa (×0,88). A pesca acabou sem perceber a fisgada: sobe (×1,12).
  Limites 0,4 a 2,0. Depois de 3 erros seguidos, passa a exigir a fisgada em 2 quadros seguidos.
- O status mostra cada ajuste ("Ajustando a sensibilidade: 1,00 → 0,88"); o resumo mostra a sensibilidade atual.
- No fim da sessão, o valor aprendido vai para o campo Sensibilidade e fica salvo para a próxima.
- Continua parando por: F8, combate, morte, bolsa cheia, fim da sessão, jogo recusando o lançamento
  3 vezes e 5 lançamentos seguidos sem achar a boia.

## 0.9.1 — Pesca não confunde mais jogadores e NPCs com a boia (addon 0.7.16)
- Problema: a confirmação pelo cursor também acendia em cima de jogadores e NPCs (balão, espada, bolsa),
  então capas e roupas vermelhas viravam "boia".
- Addon 0.7.16: a linha de navegação diz o que está debaixo do mouse: boia de pesca (nome "Fishing Bobber"
  no tooltip) ou um jogador/NPC (unidade "mouseover"). Usa os bits da distância, que o addon não lê mais.
- O app só aceita a boia quando o jogo confirma "boia" e o cursor mudou; jogador/NPC é descartado e o lugar
  fica evitado por 90 s nos próximos lançamentos. Na puxada confere de novo e nunca clica em jogador/NPC.
- O vermelho de outras coisas perto da boia (capa de NPC parado, outra boia) fica fora da medida da fisgada.
- A pesca pede para atualizar o addon (aba Addon + /reload) se ele for antigo.

## 0.9.2 — Personagem não sai mais andando na pesca (addon 0.7.17)
- Sessão longa (04:34-04:59): 39 peixes em 24,5 min (96/h). Cada sessão terminou com o personagem andando
  logo depois de um clique sem peixe: a boia sumiu no instante do clique, ou era a boia de outro jogador
  (o nome no tooltip é igual), e o "Clique para mover" levou o personagem até lá.
- Addon 0.7.17: desliga o "Clique para mover" (CVar autoInteract) quando a Pesca começa e religa 20 s depois
  da última pesca. Quem já pescava com ele desligado continua igual. Sobrevive a /reload no meio da pesca.
- App: se o personagem começar a andar até 2 s depois de um clique, toca a tecla de andar para trás para parar.

## 0.9.3 — Aba do farm de couro no formato da Pesca
- Quatro passos curtos: 1 Antes de começar, 2 Rota (escolher, gravar e ponto seguro juntos), 3 Ajustes
  (campos em grade e opções em duas colunas) e 4 Farmar (botão grande e "Ir agora").
- Vendedor, banco e correio e Rendimento por mob ficam recolhidos embaixo; um clique abre.
- A página caiu de ~1730 px para ~1130 px de rolagem e os textos ficaram mais curtos. Nenhuma opção foi removida.
- Os 3 testes antigos do painel da rota (que já falhavam) foram corrigidos: 458 testes passando.


## 0.9.4

- Farm de couro com uma aba só (igual à Pesca). "Preparar" e "Avançado" saíram da barra de cima.
- Para abrir: no cartão "1 Antes de começar" do Farm há os botões "Preparar (jogo e barras)" e "Teste sem rota e diagnóstico".
- Nessas telas, "← Voltar para o Couro" no topo leva de volta ao Farm.

## 0.9.5

- Couro: o farm não para mais do nada quando a barra de vida fica ilegível por um instante (acontecia ao entrar em luta, com o WoW em foco).
- Agora ele espera até 4 s a barra voltar. Só para se ela continuar ilegível, com a mensagem "Barra de vida ilegível há mais de 4 s".
- Perder o foco do WoW ou mudar o tamanho da janela continua parando na hora.

## 0.9.6

- O registro (session.log) agora guarda muito mais tempo, cerca de um dia de farm em vez de 1h30.
- Quando a rota para, a mensagem diz se foi o F8 ou se o WoW perdeu o foco. Se foi o foco, diz também qual janela ficou na frente.

## 0.9.7

- Farm sempre ativo: o couro e a pesca só param no F8 (ou no botão Parar).
- Se outra janela ficar na frente do WoW (Discord, aviso do Windows etc.), o farm solta as teclas e traz o WoW de volta. Ele tenta de novo a cada segundo até conseguir.
- Se a janela da frente for o próprio SanTTos Farm, ele espera 10 s antes de puxar o WoW de volta, para dar tempo de clicar em Parar.
- Na pesca, quando o WoW volta para a frente, ele recomeça o lance.
- WoW fechado continua parando o farm.

## 0.9.8 — pesca sem parar (igual ao couro)

A pesca só para no F8, no botão Parar, se o personagem morrer ou se as bolsas encherem.

Antes ela parava por: 5 boias não achadas seguidas, 3 lançamentos recusados, combate, fim das 2 h de sessão, leitura do jogo falhando por um instante e cast travado. Agora:
- **Boia não achada**: a busca olha além da área marcada (principalmente para cima, onde a boia caía cortada pela borda). Depois de 2 erros seguidos, alarga mais; depois de 3, esquece os lugares "evitados"; a cada 6, dá 20 s de tempo e continua.
- **Boia antiga na foto**: relançando com a linha ainda na água, a foto ignora a boia antiga. Antes, a nova caindo no mesmo lugar não parecia "nova".
- **Jogador perto da boia**: o lugar fica evitado por 25 s (era 90 s) e só bem em cima do jogador (antes pegava a água em volta).
- **Jogador atrás da boia na fisgada**: tenta clicar na rolha e nas laterais da boia. Se mesmo assim não der, relança sem baixar a sensibilidade (antes baixava, como se fosse fisgada falsa).
- **Lançamento recusado**: 3 recusas seguidas = 20 s de tempo e tenta de novo.
- **Combate**: para de lançar, espera a luta acabar e volta a pescar.
- **Sessão**: 0 = sem limite (padrão). O antigo padrão de 2 h foi trocado por sem limite.
- **Leitura do jogo**: falha de até 15 s é tolerada.
