# Validação da versão 0.6.9

Um simulador reativo (prototype/simulator.py) passou a gerar os pacotes do addon e a reagir às teclas. Dezesseis cenários rodaram nos modos de um alvo e contínuo: mob parado, patrulhando, fugindo, dois e três mobs juntos, sem atalhos de foco, fim de combate atrasado, corpo sem couro, Tab em NPC que não ataca, identidade indisponível em combate, mob chegando durante a esfola e mob que some vivo. Os 32 casos terminaram como esperado. Os testes novos falham no código 0.6.8 e passam no 0.6.9.

Foram 268 testes aprovados (257 anteriores e 11 novos), incluindo o Lua do addon com APIs simuladas. Os 11 testes de interface Tk precisam de tela e não foram alterados. O código passou em compileall.

Ainda dependem do cliente: identidade realmente oculta em combate, retorno do corpo intermediário por último alvo e alcance de interação com cadáveres.

# Validação da versão 0.6.8

Com o perfil Urso, os testes dos modos contínuo e de um alvo simularam dois NPCs do mesmo tipo, cada um com sua identidade. O segundo continuou atacando depois da morte do primeiro. Os testes conferiram a aproximação antes da macro, a morte dos dois antes da primeira interação de saque e a coleta de ambos.

Outros casos cobriram um terceiro NPC selecionado que não atacava o Druida, retorno por foco e por último alvo, perda temporária da seleção do segundo corpo, um segundo corpo sem couro e dados de agressão indisponíveis. O teste do addon executou o Lua com funções do jogo simuladas. Foram 265 testes aprovados e três testes de interface pulados por falta de display. O código Python passou em compileall.

O comportamento dos atalhos de foco e de último alvo, a disponibilidade dos dados de agressão e o alcance dos cadáveres ainda dependem de validação no cliente WoW Forever.
