---
version: 1
slug: "app-web-templates-base-html"
primary_target: "app/web/templates/base.html"
related_targets: ["app/web/templates/inicio_aluno.html","app/web/templates/sessao.html","app/web/templates/revisao.html"]
---

# Interface do aluno: Caderno de erros

Escopo: a casca do site (navegação, tokens, componentes) e, como primeiras telas, Início do aluno, sessão (questão a responder e gabarito) e Correção do ciclo. Modo: Operate (a correção é leitura dentro de uma ferramenta). Alcance aprovado: visual e organização, sem regras, rotas ou banco. Uso principal no computador; celular obrigatório.

Escolha: direção sorteada "Caderno de erros", escolhida pelo usuário em 03/12/2026 na página de decisão.

## Direction contract

THESIS: O estudo como um caderno de erros bem cuidado: trilho azul-tinta para navegar, papel branco para trabalhar e o marca-texto como o sistema de estado. Recusa o painel de cartões com métricas (o padrão da categoria) e o caderno creme com serifa (o oposto previsível).

OWN-WORLD: Chão frio #f6f7f9, papel branco, grafite #1e2329, trilho tinta #16233b. Grifos translúcidos inclinados, de bordas irregulares: amarelo = pendente ou dúvida, verde = acerto, rosa = erro (também riscado), lilás = a voz do aluno; caneta azul #2350b8 = o professor. Atkinson Hyperlegible Next na interface, Literata na leitura, JetBrains Mono no código. Pauta de 24 px como ritmo. Só o que se aperta é azul-tinta; grifo nunca é botão. Estado também pela forma (cheio, riscado, tracejado). Raises: emission-line (estado pela forma), lexicon (medida fixa, largura extra vai para a margem), warm-consumer (cor só para o que se aperta), crouwel (pauta única), orienteering (tarefas do ciclo como camada que se risca).

STORY: O aluno abre e vê o que falta no ciclo como tarefas a riscar, com o número que importa grifado; estuda numa coluna de leitura com a margem carregando placar, tema e origem; lê a correção na mesma coluna, com o sumário na margem; volta ao início e risca.

FIRST VIEWPORT: Início no computador. Trilho de 240 px à esquerda: marca, grupos Praticar / Acompanhar / Organizar, contadores grifados (Revisar erros, Listas, Revisões, Conversas), conta no pé. Coluna de 720 px: data, "Olá, Emerson", Para hoje como lista de tarefas com caixas e números grifados, ações Estudar (primária tinta), Revisar erros, Simulado, depois o edital com números grandes. Margem de 300 px com régua do ciclo atual e a correção mais recente. No celular: barra tinta no topo com o menu; a margem desce para depois da coluna.

FORM: Candidato 4 de 7 da lista própria (caderno de erros com marca-texto). seed:acc2b1c5ea99a3b8

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
