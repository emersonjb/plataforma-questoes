# Fluxo 6 — Escolher ou trocar o professor de um edital

1. No servidor do aluno: `status` → escolha o edital. Mostre o professor atual, se houver.
2. Liste os professores de `config.toml`. O aluno escolhe um, ou cria outro (fluxo 7).
3. Se for troca, avise: o professor anterior **perde o acesso imediatamente**; histórico, correções e fichas
   permanecem, e o novo professor herda a correção em elaboração e os ciclos pendentes. Confirme.
4. Servidor do aluno: `enviar_pedido_ajuda(edital_id, professor_login)`.
5. Servidor do professor escolhido: `pendencias` → `responder_pedido(pedido_id, aceitar=true)`.
6. Confirme com `status` e relate.
