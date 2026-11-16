# Fluxo 5 — Copiar um edital existente

1. No servidor do aluno: `listar_editais(busca=...)`. Mostre os candidatos (título, banca, órgão, dono).
2. `ver_edital` do escolhido, para o aluno conferir temas e regras.
3. Pergunte o intervalo do ciclo de correção (em dias) e, se quiser, um novo título.
4. `copiar_edital(edital_id, ciclo_intervalo_dias, titulo)`.
   A cópia traz temas, regras e questões, e é independente do original. Não traz professor.
5. Ofereça o fluxo 7 para escolher o professor da cópia.
