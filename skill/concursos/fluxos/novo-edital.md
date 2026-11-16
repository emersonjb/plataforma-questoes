# Fluxo 4 — Incluir novo edital

1. **Receba** o edital (arquivo ou texto). Pergunte se há provas anteriores, temas a excluir, se o aluno quer
   que você gere questões e qual o intervalo do ciclo de correção (em dias; padrão 7).
2. **Extraia**:
   - metadados: título, órgão, cargo, banca, ano;
   - `texto_original_md`: o conteúdo programático, como está no edital;
   - **árvore de temas**: fiel ao edital, com `codigo` quando houver numeração. Para cada disciplina, informe
     `qtd_questoes_prova` e, se houver pesos, `peso_pontuacao`. Coloque o valor no nível em que o edital o
     informa; temas que o aluno quer deixar de fora ficam com `excluido: true` (não os apague);
   - `formato_prova`: tipos de questão, número de alternativas, estilo da banca;
   - `regras_simulado`: `duracao_min`, `total_questoes`, `pontuacao` (ex.: erro −1 em provas Cebraspe),
     `permitir_branco`, `nota_corte` (em pontos), `tipos`;
   - `observacoes_aluno_md`: o que o aluno pediu.
3. **Mostre ao aluno um resumo** (metadados, árvore, regras) **e espere a confirmação.**
4. No servidor do aluno: `criar_edital`.
5. **Professor:** use um já configurado ou crie outro (fluxo 8).
6. **Vínculo:** `enviar_pedido_ajuda` (servidor do aluno) e `responder_pedido(aceitar=true)` (servidor do professor).
7. **Questões**, no servidor do professor:
   - provas anteriores: `criar_questoes` com `origem: "prova_anterior"` (banca, órgão, cargo, ano, referência),
     classificadas nos temas; gabarito conforme o gabarito oficial. Questões anuladas pela banca: não importe;
   - opcional: `buscar_questoes` em outros editais da instância e `importar_questoes`;
   - se o aluno pediu: gere questões (fluxo 3).
8. Relate o que foi criado e diga ao aluno que já pode estudar pela web.
