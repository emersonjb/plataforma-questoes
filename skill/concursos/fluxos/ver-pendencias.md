# Fluxo 3 — Ver pendências

1. No servidor do aluno: `status`. Mostre, por edital: ciclo atual e quando fecha, ciclos aguardando correção,
   correções publicadas ainda não lidas, perguntas abertas a responder, revisões vencidas e recursos pendentes.
2. Mostre os `pedidos_pendentes` do aluno.
3. Para cada professor configurado em `config.toml`, no servidor dele: `pendencias`.
   - **Pedidos de ajuda** feitos pela web a esse professor: pergunte ao aluno se deve aceitar e use
     `responder_pedido(pedido_id, aceitar=true)`.
   - Ciclos aguardando correção e recursos pendentes: ofereça o fluxo 1.
4. Termine com uma sugestão do que fazer agora.
