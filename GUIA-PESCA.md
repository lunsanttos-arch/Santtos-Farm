# SanTTos Farm 0.8.0 — Pesca

A pesca fica na aba **🎣 Pesca** do mesmo app (abra pelo INICIAR.bat de sempre).
O addon **não mudou**: não precisa reinstalar nem reiniciar o WoW.

## Preparar o WoW (uma vez)
1. Equipe a vara de pesca.
2. Arraste a magia **Pesca / Fishing** para uma tecla da barra (ex.: `0`).
3. **Saque automático** ligado (o mesmo do farm de couro).
4. Vá para a beira da água, longe de mobs, de frente para a água.
5. **Câmera em primeira pessoa**: role a roda do mouse para frente até o fim.
   A boia fica grande e o personagem não aparece na tela.
6. Evite água com reflexo forte de sol e coisas vermelhas na frente
   (nomes de inimigos, barcos, flores vermelhas).

## Zona cheia (outros jogadores pescando)
- O app só aceita vermelho que **não estava** na foto antes do seu lançamento e que
  aparece **dois quadros seguidos no mesmo lugar**. Boias que já estavam na água ficam de fora.
- Para cada candidato ele **passa o mouse por cima**: o cursor do WoW só muda em cima
  da boia que é sua. Boia de outro jogador é descartada (quadrado vermelho na imagem).
- Se alguém passar na frente da câmera, a área em volta da boia muda toda e isso
  **não** conta como fisgada.
- Use **Marcar a água**: arraste um retângulo só sobre a água onde a sua boia cai,
  sem árvores, bandeiras, pessoas ou céu.
- À noite a pena fica quase preta. Se ele não achar a boia, aumente o brilho/gama do WoW
  ou pesque de dia.

## Usar
1. Na aba Pesca, digite a **Tecla da Pesca** (ex.: `0`).
2. Clique em **Ensaio: 1 lançamento sem clicar**. O app lança uma vez, acha a
   boia e avisa quando perceber a fisgada — sem clicar.
   - "Ensaio OK" → pode pescar.
   - "Sem fisgada" → aumente a **Sensibilidade** (1,3 a 1,6) e repita.
   - "Boia não achada" → confira a câmera em 1ª pessoa e abra `data/pesca-boia.png`.
3. Clique em **Pescar em 5 s** e volte ao WoW. **Não mexa no mouse**: ele vai
   sozinho até a boia na hora da fisgada. **F8** para tudo.

## Como o app pesca
| Passo | O que acontece |
|---|---|
| Foto | O mouse vai para o alto da tela e o app fotografa a água **sem** boia. |
| Lançar | Aperta a tecla da Pesca. O addon confirma que a pesca começou. |
| Achar a boia | Compara com a foto: o vermelho **novo** na água é a pena da boia. |
| Observar | Mede a boia por ~0,6 s para aprender o balanço normal da água. |
| Fisgada | A boia **desce**, **afunda** no respingo ou a imagem muda de repente. |
| Puxar | Espera 0,2–0,45 s, leva o mouse até a boia e dá clique direito. |
| Peixe | O addon confirma que o saque abriu. Pausa curta e repete. |

## Quando ela para sozinha
- Combate (dá para desligar em "Parar se entrar em combate"), morte ou F8.
- Bolsas com N espaços livres ou menos, ou "inventário cheio".
- Fim da sessão (horas).
- 3 lançamentos recusados pelo jogo (longe da água, sem vara, tecla errada).
- 5 lançamentos seguidos sem achar a boia.
- 6 pescas seguidas sem perceber a fisgada → aumente a sensibilidade.
- 5 cliques seguidos sem peixe → diminua a sensibilidade.

## Imagens de diagnóstico (pasta data)
- `pesca-boia.png`: o que o app via quando parou ou não achou a boia.
  Quadro amarelo = área da água; azul-claro = o que ele considera vermelho;
  laranja = candidatos; vermelho = boia de outro jogador (descartada); verde = a sua boia.
- `pesca-fisgada.png`: o quadro em que ele percebeu a última fisgada.
- O log (`data/session.log`) registra cada passo da pesca com os números da visão.

## Limites conhecidos
- A WoW API não diz onde a boia está nem quando o peixe morde: isso vem da
  imagem. Água muito agitada, noite escura ou boia longe pioram a leitura.
- O mouse precisa ficar livre durante a pesca.
