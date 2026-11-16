# Fluxo 3 — Gerar novas questões

1. Pergunte (ou deduza do pedido): **edital**, **temas** e **quantidade**.
   - Sugestão padrão de temas: os que têm menos questões no banco ou pior desempenho. Para sugerir, use, no
     servidor do professor, `ver_edital` (a árvore traz `questoes_subarvore` por tema) e `estatisticas_aluno`.
2. Leia a persona, `instrucoes-base-professor.md`, o `formato_prova` e as `observacoes_aluno_md` do edital
   (tipos de questão, número de alternativas, estilo da banca, temas a evitar).
3. Use `listar_questoes(edital_id, no_id)` para ver o que já existe no tema e **não repetir** enunciados.
4. Escreva as questões no formato do edital:
   - `origem: "professor"`;
   - `nos`: ids dos temas (mais específicos possível);
   - múltipla escolha: alternativas plausíveis, uma única correta, distribuindo a letra do gabarito;
   - certo/errado: equilibre itens certos e errados;
   - discursiva: inclua `padrao_resposta_md`;
   - textos compartilhados: `criar_texto_base` e depois `texto_base_id`; imagens: `enviar_imagem`.
5. `criar_questoes` em lotes de até ~20 (tudo ou nada: se uma falhar, corrija e reenvie o lote).
6. Relate: quantas questões por tema e por tipo. Não mostre os gabaritos ao aluno, a menos que ele peça.
7. Se as questões nasceram de uma lacuna (pedido do aluno, conversa, correção), ofereça montar com elas uma
   **lista de fixação**: `criar_lista_fixacao(edital_id, titulo, descricao_md, questoes=[ids na ordem])`. Veja
   "Listas de fixação" nas instruções base.

Não invente lei, súmula ou jurisprudência para sustentar um gabarito. Na dúvida, não crie a questão.
