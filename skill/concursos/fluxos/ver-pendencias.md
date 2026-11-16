# Fluxo 4 — Ver pendências

1. No servidor do aluno: `status`. Mostre, por edital: ciclo atual e quando fecha, ciclos aguardando correção,
   correções publicadas ainda não lidas, perguntas abertas a responder, revisões vencidas, recursos pendentes
   `mensagens_novas_do_professor` (respostas deixadas pelo site; o aluno lê na página da conversa) e
   `listas_a_fazer` (listas de fixação a resolver no site; `tarefa` indica as que vieram de uma correção).
2. Mostre os `pedidos_pendentes` do aluno.
3. Para cada professor configurado em `config.toml`, no servidor dele: `pendencias`.
   - **Pedidos de ajuda** feitos pela web a esse professor: pergunte ao aluno se deve aceitar e use
     `responder_pedido(pedido_id, aceitar=true)`.
   - Ciclos aguardando correção, recursos pendentes e `conversas_a_tratar`: ofereça o fluxo 1.
   - `mensagens_sem_resposta`: o aluno escreveu pelo site e o professor ainda não respondeu. Ofereça o
     fluxo 2 (Conversar agora), que começa por elas.
4. Termine com uma sugestão do que fazer agora.
