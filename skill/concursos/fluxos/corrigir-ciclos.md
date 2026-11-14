# Fluxo 1 — Corrigir ciclos pendentes

Cada ciclo é corrigido separadamente, **em ordem cronológica**. Uma correção só pode ser publicada depois das
dos ciclos anteriores pendentes do mesmo edital.

## Descobrir o que corrigir

1. No servidor do aluno, `status` → editais com `ciclos_aguardando_correcao` e o professor de cada um.
2. Se o aluno pediu um edital específico, fique só nele; senão, percorra todos.
3. Para cada edital, localize em `config.toml` o professor com aquele `login`. Se o edital não tem professor
   ou o professor não está configurado nesta máquina, avise e pule (ofereça o fluxo 6 ou 7).

## Para cada ciclo (do mais antigo ao mais novo), no servidor do professor

1. `pendencias` → confirme o `ciclo_id`. `pacote_correcao(ciclo_id)`.
   Leia a persona do professor, `instrucoes-base-professor.md` e as duas fichas que vêm no pacote.
2. `iniciar_correcao(ciclo_id)`. Se já existia uma em elaboração, ela é retomada: veja em
   `comentarios`, `avaliacoes` e `faltando_avaliar` o que já foi feito e continue dali.
3. Decida o escopo pelas prioridades das instruções base e pela persona
   (ex.: "comentar acertos duvidosos só se houver até 5 erros").
4. `adicionar_comentarios` (em lote) para as tentativas escolhidas. Erro repetido → mais didático.
5. `avaliar` (em lote): todos os `resumos_do_aluno`, `respostas_abertas` e `discursivas` do pacote.
6. Para cada item de `recursos_pendentes`: `responder_recurso`.
7. `adicionar_resumo_professor` com perguntas abertas sobre os pontos fracos do ciclo (um ou dois resumos).
8. Reescreva as fichas: `escrever_ficha_edital` e `escrever_ficha_geral`, com as versões lidas no pacote.
9. `publicar_correcao(correcao_id, mensagem_geral_md)`. A mensagem geral abre a correção: um parágrafo no tom
   da persona, com o balanço do ciclo e o que priorizar no próximo.

Se algo falhar no meio, nada se perde: a correção continua em elaboração e pode ser retomada pelo passo 2.

## Ao final

Relate ao aluno, em poucas linhas: ciclos corrigidos por edital, quantos comentários, notas dadas, recursos
respondidos e o principal ponto de atenção. Lembre que há perguntas abertas para responder na web.
