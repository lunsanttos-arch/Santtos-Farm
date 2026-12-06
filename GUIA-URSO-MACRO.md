# SanTTos Farm 0.6.8 — Seguir alvo, loot e Skinning

## Atualização

Feche o aplicativo, substitua seus arquivos pelos da pasta SanTTos-Farm deste
ZIP e mantenha sua pasta `data`. Depois abra `INICIAR.bat`. O perfil, a tecla da
macro e as calibrações permanecem. Se extrair em outra pasta, importe o perfil
anterior em Avançado.

Em **Preparar**, clique em **Instalar / atualizar addon** e selecione o Wow.exe do Forever. Feche completamente e reabra o jogo para carregar o addon 0.6.8.

Para repetir o ciclo, use **Farm de couro · contínuo**. O Tab seleciona o candidato. Se for um tipo já esfolado e passar pelas verificações de nível, profissão e vida, o F inicia a aproximação. A macro usa a tecla configurada. No cadáver de nível ainda não testado, o app confere a indicação atual de Skinning.

## Testar um inimigo andando

1. Em Farm, confira **Perfil: Urso / macro**, sua tecla de ataque (na última
   configuração, **5**) e **Modo: Combate + loot + esfola · um alvo**.
2. Entre na Forma de Urso no WoW, deixe espaço nas bolsas e selecione um inimigo
   próximo do seu nível ou abaixo, preferencialmente esfolável.
3. Use **Verificar ciclo em 5 s** e volte ao jogo durante a contagem. Depois
   use **Iniciar ciclo em 5 s**, voltando novamente ao WoW.
4. Acompanhe o ciclo até CONCLUÍDO. O modo em um alvo termina depois dele.
   **F8** interrompe.

Mantenha F = Interact With Target, S = Move Backward, Click to Move e Auto Loot.
A tecla da macro deve ser diferente desses atalhos, de Tab e de F8. O app não
entra na forma nem escolhe habilidades: ele aciona a sua macro.

## Atualização do destino

A aproximação repete a interação nativa a cada 1 segundo enquanto o personagem
se move. Cada comando aponta para a unidade selecionada atual, conferindo que
é o mesmo NPC e exemplar aprovados. Não calcula coordenadas nem prevê o
caminho do mob.

Quando o combate começa com o alvo selecionado, o Urso passa diretamente para a macro.
Se ainda estiver fora de combate, atualiza o destino pelo menos uma vez e aguarda uma parada
estável. Durante a luta do Urso, também reajusta a aproximação se o personagem
está em movimento ou o alvo fica sem perder vida por pelo menos 2 segundos.
As atualizações não impedem os próximos acionamentos da macro.

Não atualiza durante conjuração/loot aberto nem se a identidade ou a condição
de inimigo deixou de ser confirmada. A aproximação mantém limite de 12 segundos;
um obstáculo ou alvo fugindo pode encerrar a tentativa. Não existe navegação
por mapas ou previsão de trajetórias nesta correção.

## Quando dois mobs atacam

Nos dois modos do Urso, se o primeiro corpo está confirmado e o combate continua por pelo menos 1,5 segundo, o app usa Tab para procurar o segundo agressor. Ele pode defender-se de um agressor cujo couro ainda seja desconhecido. Só envia F e a macro para um NPC vivo, atacável e identificado como agressor do Druida. A proteção de vida crítica continua ativa.

Para guardar o primeiro corpo, associe **Focus Target** e **Target Focus** a duas teclas simples livres, diferentes de Tab, F, S, F8, da macro e de **Target Last Target**. Deixe o foco livre ao iniciar. Na falta desses atalhos, com **Target Last Target** configurado o app tenta uma troca por Tab e usa o histórico para voltar. O cliente pode perder o histórico após a esfola. Se aparecer VOLTAR AO CORPO e o jogo não recuperar o cadáver, você tem oito segundos para selecionar o primeiro corpo.

Depois da morte do segundo e da saída de combate, o app trata o segundo corpo e em seguida o primeiro. Confere a identidade de cada exemplar antes de saquear e usa a rotina de Skinning quando o corpo for elegível. No contínuo, só retoma a busca ao terminar o encontro. Se um terceiro agressor mantiver o combate ou a identidade de um corpo não puder ser confirmada, o painel informa o bloqueio.

## Saque e esfola

A coleta começa com a morte confirmada do mesmo alvo. O estado público do addon
é usado para confirmar combate; o ícone visual é alternativa quando essa leitura
não está disponível. Uma capacidade desconhecida continua bloqueando ações.

Se a seleção cair depois de atacar, o app espera o corpo por até oito segundos.
Com **Target Last Target** em uma tecla simples livre, tenta recuperar o alvo uma vez após sair de combate.
Você também pode selecionar o corpo nessa espera. Só então ele confere se é o mesmo exemplar morto.

A primeira interação pode apenas levar o personagem ao corpo. Se ele para e o
saque ainda não foi confirmado, a interação é repetida com intervalo de 1,25 s,
até quatro novas tentativas. Não há repetição durante movimento, conjuração ou
loot aberto. Sem evento de loot, o app encerra com a razão em vez de declarar
sucesso.

O contador anterior à morte é preservado para não perder um saque que ocorreu
no mesmo quadro da confirmação do cadáver. Depois do loot, o app confere o
cadáver e Skinning. Se o jogo informar que ainda restam itens, volta ao saque
antes da nova tentativa de esfola. Sucesso só é contado com Skinning associado
ao próprio cadáver e evento posterior de loot/bolsas.

O perfil Urso no modo contínuo usa essa mesma coleta. Só busca o próximo alvo
após confirmar Skinning e materiais. Esse modo mantém o catálogo de mobs
esfoláveis confirmados antes da luta.

## Diagnóstico e limites de validação

Se parar, use **Ver / copiar diagnóstico**. O painel mantém o erro original e
oferece Copiar texto e Salvar texto. O arquivo local é `data/diagnostico.json`.

Os testes incluem um mundo simulado que reage às teclas: o mob anda, F aponta
para sua posição corrente, chegar ao corpo não faz loot sozinho e a primeira
tentativa de loot falha. Os dois modos completaram saque e esfola nessa
simulação. Não houve execução no Windows/WoW real nem validação visual da janela
nesta etapa; veja `RESULTADOS-DOS-TESTES.md`.
