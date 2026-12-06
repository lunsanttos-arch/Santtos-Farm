# SanTTos Farm 0.6.9 — análise técnica e correções

Base: v0.6.8 "Dois Mobs". Nada foi reescrito do zero: a leitura da faixa, o
addon, a interface, o perfil Urso, a aproximação e a coleta de um alvo
continuam iguais. O addon **não mudou** (continua 0.6.8; não precisa reinstalar).

## Arquitetura atual (como está organizada)

```
Addon (Lua) ── faixa colorida 3 linhas ──> telemetry.py / strip.py  (Packet)
Tela (barras) ─────────────────────────> vision.py                  (Observation)
                                              │
              autoui.py (executor: lê, decide, envia tecla, registra)
                                              │
        ┌─────────────── políticas (decisão pura, sem Windows) ───────────────┐
        │ selected_cycle.py  SelectedCyclePolicy  um alvo selecionado          │
        │ automatic.py       AutoPolicy           farm contínuo (Tab)          │
        │ tracking.py        FollowTarget/LostTarget  seguir alvo/recuperar    │
        │ selected_cycle.py  CorpsePolicy         saque → esfola → couro       │
        │ two_mobs.py        BearCollection       vários agressores (Urso)     │
        └──────────────────────────────────────────────────────────────────────┘
                                              │
                                windows.py (SendInput, foco, F8)
```

O ponto forte do projeto é que toda decisão é uma função pura `step(observação,
pacote) -> Decision`. Isso permitiu testar tudo fora do jogo.

## Novo: ambiente de simulação local

- `prototype/simulator.py` — mundo simulado que gera exatamente os mesmos
  pacotes do addon e reage às teclas (Interagir, macro, Tab, último alvo, foco,
  andar para trás). Mobs andam, patrulham, fogem, puxam vizinhos, chegam
  depois, somem (evade); o fim do combate pode atrasar; o GUID pode ficar
  indisponível em combate.
- `prototype/sim_scenarios.py` — 16 cenários, nos dois modos (ciclo e farm).
- `SIMULAR.bat` — roda tudo no Windows e grava `data\simulacao.json` com cada
  transição.

## Bugs encontrados (reproduzidos no simulador com o código 0.6.8)

| # | Situação | Comportamento na 0.6.8 | 0.6.9 |
|---|----------|------------------------|-------|
| 1 | 3 ou mais mobs atacando | Parava em combate ("Combate interrompeu a coleta"), apanhando, sem saquear | Luta com cada agressor e coleta os 3 |
| 2 | GUID indisponível em combate | Farm contínuo parava em 1,8 s ("O alvo mudou"); ciclo com 2 mobs estourava 12 s | Identidade oculta = desconhecida, não troca de alvo |
| 3 | Mob chega durante saque/esfola | Parava e deixava o Druida apanhando | Guarda o corpo, luta, volta e termina a coleta |
| 4 | Tab pega NPC que não ataca, sem atalho de foco | Um só Tab; 8 s parado apanhando; desistia | Continua procurando (defesa primeiro) e informa o corpo perdido |
| 5 | Mob some vivo (evade) | Mensagem "Corpo não recuperado"; farm contínuo parava | Mensagem correta; farm contínuo segue para outro NPC |

Também foi corrigido um caso que aparecia junto do 3: a esfola terminava no
mesmo instante em que o novo mob atacava, e o app tentava pôr no foco um corpo
que já tinha sumido.

## O que mudou em cada funcionalidade pedida

1. **Rastreamento de alvo em movimento** — a lógica de seguir já funcionava
   (patrulha, patrulha rápida e fuga passam). Mudou só a confirmação da
   unidade: `same_unit()` aceita identidade oculta *apenas em combate* e só
   porque nenhuma tecla de troca de alvo foi enviada.
2. **Máquina de estados multi-inimigo** — `BearCollection` deixou de ser fixa
   em dois. Estados: `PRIMEIRO/COLETAR → GUARDAR CORPO → PROCURAR AGRESSOR →
   AGRESSOR EM COMBATE → MORTE EM COMBATE → (repete) → RECUPERAR CORPO /
   VOLTAR AO CORPO → CONCLUÍDO`.
3. **Fim do combate** — mantém a carência de 1,5 s após uma morte (o jogo
   demora a sair de combate) e 0,5 s para confirmar um combate novo durante a
   coleta.
4. **Sequência saque/esfola** — `CorpsePolicy` pode retomar um corpo já
   saqueado (vai direto à esfola) quando um combate interrompeu a coleta.
5. **Próximo alvo e recuperação** — após o combate, tenta Target Last Target e
   Target Focus, só interage com cadáver confirmado e informa quantos corpos o
   jogo não deixa reselecionar por atalho.
6. **Logs de transição** — `prototype/transitions.py`. Cada mudança de estado,
   ação ou parada vira uma linha JSON `"event": "transition"` no log, com
   estado anterior, tempo nele, motivo, ação e o pacote decodificado (flags com
   nome, capacidades ausentes, contadores). As últimas 40 entram no
   `diagnostico.json` ("Ver / copiar diagnóstico").

## Limite real do jogo (não é bug)

Sem clicar no corpo com o mouse, só existem três formas de reselecionar um
cadáver: o alvo atual, o último alvo e o foco. Com 4+ agressores, os corpos do
meio não têm atalho de volta; o app avisa no final ("N corpo(s) não puderam ser
reselecionados por atalho") em vez de travar.

## Mudanças de comportamento que você vai notar

- Coleta parcial (ex.: 2 de 3 corpos) conta como ciclo concluído e o farm
  contínuo segue. Antes, qualquer corpo não recuperado parava tudo.
- Sem atalhos de foco, se o primeiro Tab não achar o agressor, o app continua
  apertando Tab para defender. Nunca ataca nem interage com um NPC que não está
  atacando o Druida.

## Testes

- 257 testes antigos continuam passando (um teste teve a verificação ajustada
  ao comportamento 4 acima, mantendo a regra "NPC neutro nunca é atacado").
- 11 testes novos (`test_simulator.py`, `test_transition_log.py`). Eles
  **falham no código 0.6.8** e passam no 0.6.9.
- Os 11 testes de interface (Tk) exigem tela; não foram alterados.

## O que só dá para validar no cliente

O simulador reproduz a lógica, não o jogo. Precisam de confirmação no WoW:
se o GUID realmente fica oculto em combate no seu cliente, se o atalho de
último alvo devolve o corpo do meio, e o alcance real de Interagir com cadáver.
Se algo falhar, mande o `diagnostico.json`: agora ele traz o caminho completo
de estados até a parada.
