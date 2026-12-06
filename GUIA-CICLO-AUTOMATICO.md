> Para jogar de Urso com macro na 0.6.3, siga primeiro **GUIA-URSO-MACRO.md**.
> As instruções de mana abaixo se aplicam ao perfil Druida iniciante.

# SanTTos Farm 0.6.1 — uma janela

Este guia descreve **Farm de couro · contínuo**. Para começar com o Druida,
use **Combate + loot + esfola · um alvo**, que agora também faz a coleta. Leia
GUIA-DRUIDA-INICIANTE.md para esse modo e para testar diretamente num cadáver.

O programa tem três abas dentro da mesma janela. O botão PARAR e o estado
atual continuam visíveis em todas elas. A configuração e a seleção das regiões
na imagem não abrem mais janelas separadas. Apenas os seletores nativos de
arquivo são usados ao instalar o addon ou importar um perfil.

## Se você já configurou a versão anterior

Extraia o pacote e copie a pasta `data` anterior para a nova `SanTTos-Warlock`.
Ou abra **Avançado → Importar perfil anterior…** e selecione o `profile.json`
dentro da pasta `data` antiga. O app importa as barras e as imagens necessárias.
Antes de substituir uma configuração existente, guarda seu perfil e imagens
numa pasta `data/backup-before-import-*`.

Mantenha a mesma posição e tamanho da janela do WoW e a mesma interface. As
calibrações salvas podem ser reutilizadas; a verificação precisa ser feita na
nova sessão. Se mudar posição, tamanho ou interface, capture e ajuste novamente.

## Aba Farm: uso normal

Em Farm, selecione primeiro **Modo: Farm de couro · contínuo**. O botão principal muda conforme o próximo passo necessário:

| Botão | O que fazer |
| --- | --- |
| Preparar o jogo | Selecionar o WoW e ajustar as regiões na aba Preparar |
| Verificar jogo em 5 s | Voltar ao WoW durante a contagem; o app lê sem atacar |
| Iniciar farm em 5 s | Conferir as leituras e voltar ao WoW durante a contagem |

A verificação termina sozinha após cinco leituras válidas. Você não precisa
parar um diagnóstico contínuo para poder iniciar. O botão **Verificar novamente**
permite repetir a conferência. Alterar tecla, duração, reserva ou estimativas
exige uma nova verificação. Os ajustes principais ficam bloqueados durante uma operação.

Na aba Farm ficam somente a tecla da magia, a duração da sessão, a reserva de
mana e a opção de incluir alvos amarelos. O rodapé mostra vida, mana, NPC,
habilidade e o motivo da ação/parada. F8 ou PARAR interrompem.

## Aba Preparar: configuração inicial

1. Selecione a janela do WoW. Use Atualizar se abriu o jogo depois do app.
2. Clique em **Capturar jogo em 5 s** e volte ao WoW na contagem.
3. Volte ao app e clique em **Ajustar** para cada região. A imagem aparece na
   própria janela: arraste um retângulo, clique em Salvar seleção ou pressione
   Enter. Esc cancela. Se a seleção for inválida, a instrução aparece ali mesmo.
4. Selecione só o interior das barras de vida, mana e vida do alvo, com as barras
   cheias, sem bordas/números. Selecione letras vermelhas ou amarelas para o nome.
5. Para o indicador de combate, faça uma nova captura durante uma luta e selecione
   um pequeno ícone que apareça somente em combate. Regiões já salvas permanecem
   enquanto a geometria da janela for a mesma.
6. Se a faixa colorida já aparece no canto superior esquerdo do WoW, o addon está
   instalado. Se precisar, clique em **Instalar / atualizar addon** e escolha o
   `Wow.exe` dentro de `_forever_`. Feche o WoW completamente e abra de novo.
7. No WoW, habilite **Click to Move / Mover ao clicar** e **Saque automático**.
   Nos atalhos, use três teclas simples diferentes para as ações abaixo.

| Ação | Sugestão |
| --- | --- |
| Interagir com alvo / Interact With Target | F |
| Selecionar inimigo mais próximo / Target Nearest Enemy | Tab |
| Andar para trás / Move Backward | S |
| Magia ofensiva no primeiro slot | 1 |

O app lê os atalhos pelo addon; não os altera. Não use Ctrl, Alt, Shift ou F8.
A magia precisa estar diretamente no slot 1, sem macro. Outro slot pode ser
informado por `/stf slot N`, com o índice interno de ação do WoW e a tecla
correspondente no app. O primeiro teste deve ser acompanhado.

## Aprender quais NPCs rendem couro

Uma vez por tipo de mob: mate manualmente, selecione o cadáver, saqueie tudo e
esfole com sucesso. Deixe o cursor sobre o mesmo cadáver ou sobre uma área vazia.
O addon não aprende se houver outro cadáver sob o cursor, para evitar confusão.
Selecione depois um exemplar vivo e confira **couro confirmado** na verificação.

O conhecimento usa o ID do NPC, o nível já esfolado e a sua habilidade na
conclusão. Um exemplar de nível maior precisa ser ensinado também. Os dados
ficam nos SavedVariables por personagem, dentro da pasta WTF do cliente, e são
gravados pelo WoW ao sair/recarregar normalmente. Atualizar o app não apaga esses
dados. Não existe catálogo universal no pacote: desconhecidos são pulados antes
da luta. A cor amarela/vermelha não indica, sozinha, se haverá couro.

## Reserva de recursos e ciclo

O padrão exige pelo menos 65% de mana e 85% de vida antes da primeira interação:
30% de custo estimado + 25% de reserva + 10% de margem. O maior gasto líquido de
mana observado por ID pode elevar esse requisito; nunca reduz o custo inicial.
Você ajusta a reserva em Farm e o custo/margem em Avançado. A previsão não é
exata: pet, equipamento, regeneração e inimigos adicionais mudam o gasto real.

O ciclo seleciona candidatos pelo atalho nativo, aprova NPC/habilidade/nível e
recursos, aproxima com Interagir com alvo + Click to Move, para o movimento e
usa a magia. Depois da morte, interage para saquear, aguarda o fechamento do
saque e interage para esfolar. Só conta o ciclo após a própria conjuração de
Skinning e confirmação de saque/inventário. Se necessário, faz até duas
repetições de esfola fora de conjuração/movimento.

Se faltar recurso, aguarda recuperação natural por até 90 segundos. Não usa
comida, bebida, Life Tap ou uma rotação completa de pet/talentos. Se a mana
atingir a reserva durante a luta, para; não garante sobrevivência ao interromper.

Não percorre mapas, não volta ao vendedor, não ressuscita e não resolve todos
os obstáculos. Aproxima somente candidatos que o seletor nativo alcance, com
limite de 12 segundos por aproximação. Trinta buscas sem candidato encerram a
sessão. Duração padrão: 5 minutos; máximo configurável: 30 minutos.

F8, perda de foco, bolsas cheias, leitura inválida/congelada, alteração do alvo,
erro de habilidade e prazos excedidos interrompem. Ao sair, tenta frear Click to
Move com andar para trás e solta as teclas. O freio em segundo plano depende do
cliente; confira a parada do personagem se trocar de janela enquanto se move.

## Aba Avançado e solução de problemas

- **Ajustar faixa do addon**: normalmente a localização agora é automática. Para ajuste manual, capture primeiro em Preparar. Selecione exatamente
  os 36 quadrados, sem margem. Evite HDR, filtros de cor e sobreposições.
- **Importar perfil anterior**: recupera a configuração salva da versão antiga.
- **Ler combate / Testar só o ataque**: testes isolados da rotação antiga.
- **Ler esfola / Testar só a esfola**: piloto visual antigo com cursor sobre um
  cadáver já saqueado. Não são necessários para usar o novo ciclo.
- `/stf off` oculta a faixa e interrompe a leitura; `/stf on` mostra novamente.
- `data/session.log` contém ações/falhas. `data/automatic_stats.json` contém os
  custos de mana; renomeie com o app parado se quiser reiniciar essas estimativas.

## Correção da leitura da faixa na 0.6.1

Atualize também o addon por **Preparar → Instalar / atualizar addon**, escolhendo
o `Wow.exe` de `_forever_`, e reinicie completamente o jogo. A faixa agora tem
**três linhas**, ainda com 216 pixels de largura no tamanho padrão.

O protocolo antigo exigia valores RGB exatos. O novo transmite os dados com
níveis de cor mais espaçados, uma paleta de referência e CRC24. O app mede as
cores de referência, usa a mediana dos pixels internos e tenta localizar escala
e posição perto do topo. Isso tolera pequenas diferenças de renderização; não
garante funcionamento com todo filtro/HDR. Dados que não conferem continuam
bloqueando comandos. A seleção de uma linha das versões anteriores não impede
a tentativa de localizar a faixa nova.

Se ainda falhar, use **Avançado → Ver última faixa capturada**. O app guarda
somente um recorte do topo em `data/telemetry-strip.png` e um relatório em
`data/telemetry-diagnostic.json`, no PC do usuário. Não envia nenhum dos dois.
O recorte mostra se a faixa está completa, escondida ou se o addon antigo ainda
está ativo. Não é uma comprovação automática de que HDR seja a causa.

O addon mantém `Interface: 16001` (Forever 1.60.1), corrigido na 0.4.1. Se o jogo
mostrar incompatível após reinstalar no cliente correto e reiniciar, informe o
número retornado por `/dump select(4, GetBuildInfo())` e a mensagem exata.
As APIs protegidas/secretas não são contornadas; falta de dados interrompe.

A nova leitura e o perfil de Druida ainda precisam de teste no Windows/WoW do usuário.
Os testes automatizados e seus limites estão em RESULTADOS-DOS-TESTES.md.
