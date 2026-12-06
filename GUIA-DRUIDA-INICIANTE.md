> Para jogar de Urso com macro na 0.6.3, siga primeiro **GUIA-URSO-MACRO.md**.
> As instruções de mana abaixo se aplicam ao perfil Druida iniciante.

# Druida iniciante — combate, saque e esfola — 0.6.1

O modo padrão agora é **Combate + loot + esfola · um alvo**. Ele usa a magia e
as barras do Druida iniciante e continua pela coleta quando o alvo morre. O
antigo treino apenas de ataque fica em Avançado, como teste separado.

## Atualizar e preparar

1. Abra `INICIAR.bat`. Importe o perfil anterior em **Avançado → Importar perfil
   anterior…** ou mantenha a pasta `data`. O modo antigo de treino é convertido
   para o novo ciclo; as regiões salvas são preservadas.
2. Atualize o addon: **Preparar → Instalar / atualizar addon**, selecione o
   `Wow.exe` de `_forever_`, feche o jogo completamente e abra novamente.
3. No WoW, ligue **Click to Move / Mover ao clicar** e **Saque automático**.
   Vincule **Interagir com alvo** a F e **Andar para trás** a S, ou outras teclas
   simples. Configure a magia ofensiva disponível na tecla 1, diretamente no
   primeiro slot da barra. As ações precisam de teclas diferentes.
4. Confira as cinco regiões de leitura na aba Preparar e mantenha o WoW na
   posição/tamanho usados na calibração. A faixa do addon tem três linhas e sua
   localização é automática. O ciclo integrado precisa dessa leitura.

## Teste mais rápido: cadáver já selecionado

Selecione no jogo um cadáver que ainda tenha saque. Em **Farm**, escolha
**Combate + loot + esfola · um alvo**, clique em **Verificar ciclo em 5 s** e
volte ao WoW na contagem. Depois confira as leituras, clique em **Iniciar ciclo
em 5 s** e mantenha o jogo em foco até terminar.

O app confirma o NPC morto e começa pelo saque. Não exige vida do alvo nem que
esse cadáver tenha sido morto na mesma sessão. Se ele já foi completamente
saqueado, a primeira interação pode iniciar Skinning diretamente; o app exige
um evento real de sucesso para reconhecer esse caso.

## Uma luta completa

Selecione manualmente um inimigo em alcance da magia, vire o Druida para ele e
inicie o ciclo. O alvo é identificado antes do primeiro ataque. A luta usa as
barras já calibradas e só a magia configurada, sem Forma Felina, pet ou cura
não configurada. Se dados do NPC ficarem indisponíveis durante o combate, a
coleta só começa quando o addon confirmar o mesmo cadáver.

Após a morte, o app aguarda sair de combate, para o movimento e usa **Interagir
com alvo**. Com Click to Move, o cliente aproxima do cadáver para saquear. O
programa aguarda o evento de saque fechado antes de verificar a esfola.

Este modo termina depois do alvo escolhido. Não seleciona outro automaticamente.
Ao atingir o limite de sessão com um cadáver já confirmado, a coleta pode
continuar por até 45 segundos para concluir o saque/esfola.
F8 ou PARAR interrompem. A sessão permite de 0,5 a 5 minutos e os ajustes de
reserva/custo do farm contínuo não se aplicam a este ciclo em um alvo.

## Como a esfola é decidida

| Situação após saquear | Resultado |
| --- | --- |
| Skinning não reconhecido neste Druida | Finaliza o saque e informa que pulou a esfola |
| Cadáver identificado como não esfolável | Finaliza o saque e informa o motivo |
| Skinning reconhecido e texto público Esfolável | Interage para esfolar e aguarda confirmação |
| Tooltip indisponível, mas NPC confirmado por esfola anterior e habilidade suficiente | Usa o registro confirmado |
| Tooltip e registro insuficientes | Finaliza o saque e informa que não identificou a esfola |

O addon novo consulta o tooltip do alvo morto fora de combate, sem depender de
posicionar o cursor. Não lê nem contorna valores secretos. O primeiro sucesso
de esfola registra ID, nível e habilidade para esse personagem. A profissão e
os registros precisam existir neste Druida; os dados do Bruxo não são usados
como se pertencessem ao personagem novo.

A conclusão de Skinning precisa corresponder ao próprio cadáver. Recebimento
é acompanhado por eventos de saque/inventário. Se o jogo recusar por habilidade,
ferramenta, bolsa ou alvo, o motivo aparece no rodapé. A confirmação não depende
apenas de desaparecer um tooltip ou uma barra.

## Farm contínuo de couro

Depois de confirmar um tipo com uma esfola bem-sucedida, você pode escolher
**Farm de couro · contínuo**. Esse modo mantém a exigência de saber, antes da
luta, quais NPCs são esfoláveis, comparar habilidade/nível e reservar mana. Ele
seleciona com Tab e aproxima com a interação nativa. O pacote não contém um
catálogo universal nem percorre o mapa sozinho.

Para dúvidas sobre a faixa colorida e os limites do ciclo contínuo, consulte
GUIA-CICLO-AUTOMATICO.md. As mudanças da 0.6.1 e os testes estão em
RESULTADOS-DOS-TESTES.md. A integração ainda precisa ser validada no cliente real.
