# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Aluno** (hoje, um aluno real): estuda para concursos públicos, no momento para Transpetro 2026.4, Análise de Sistemas – Infraestrutura. Usa o site principalmente no computador, em sessões longas de questões e na leitura das correções. Também usa o celular.
- **Professor**: uma conta usada por um agente de IA (via MCP), acionado pelo próprio aluno. O agente trabalha sobretudo pela API e pelo MCP. A web do professor é secundária, para conferir e corrigir.
- **Administrador**: gerencia contas e parâmetros. Uso raro.

## Product Purpose

Plataforma self-hosted de estudo para concursos. O aluno resolve questões em sessões (aberta com gabarito imediato, revisão de erros pela fila FSRS, simulado e listas de fixação). Marca dúvida antes de ver o gabarito, comenta e recorre. Ao fim de cada ciclo, o professor (um agente) corrige: deixa uma mensagem geral, comentários por questão, notas, resumos com perguntas abertas, listas de fixação e fichas sobre o aluno. O sucesso é o aluno aprender o conceito (e não decorar a resposta) e chegar à prova com os temas cobertos.

## Positioning

O professor é um agente de IA que o próprio aluno aciona. A plataforma é passiva: guarda tudo e nunca chama IA. O ritmo é dado por ciclos curtos (de 2 a 3 dias) com correção. A confiança ("duvidosa") é marcada antes do gabarito e vira matriz de confiança e fila de revisão.

## Operating Context

- Uso diário, a maior parte no computador, com sessões longas de questões, leitura atenta de correções longas (mensagem geral com dezenas de comentários) e estatísticas.
- O conteúdo é técnico de TI: SQL, redes, IPv6, Linux, código e fórmulas (KaTeX), tabelas em Markdown.
- Rede local, poucos usuários. Somente pt-BR.

## Capabilities and Constraints

- Servidor único em Python (FastAPI) com Jinja2 e HTMX, sem etapa de build de JS e sem dependências externas em tempo de execução (rede local). Arquivos estáticos, fontes incluídas, servidos pelo próprio servidor.
- Mobile obrigatório, com alvos de toque de no mínimo 44 px. Desktop é o uso principal.
- Banco SQLite de produção com dados reais: mudanças de interface não mexem em regras, rotas nem banco. Features novas seguem o rito dúvidas → SPEC.md → OK → código.
- Redesenho aprovado em 03/12/2026 com alcance "visual e organização": pode mudar navegação, layout e o que aparece em cada tela, sem mudar regras, rotas ou banco.

## Brand Commitments

- Significados de cor fixos (decisão de 03/12/2026): verde = acerto, vermelho = erro, roxo = a voz do aluno, azul = o professor. Fundo, tons e o resto da paleta estão livres.
- Nome: "Concursos".
- As vozes do aluno e do professor têm cada uma seu estilo, o mesmo em todas as telas.

## Evidence on Hand

- Dados reais na instância: um edital (Transpetro 2026.4), cerca de 2.000 tentativas, 9 ciclos corrigidos, mensagens e comentários do professor (Prof. Marcus), listas de fixação, fichas. Para protótipos, usar uma cópia do banco, nunca o arquivo de produção.

## Product Principles

1. Aprender o conceito, não decorar a resposta: a interface valoriza o raciocínio (dúvida, comentário, correção) acima do placar.
2. Ler bem é parte do estudo: enunciados, gabaritos e correções longas precisam de leitura confortável.
3. O ciclo é o ritmo: o que está aberto, o que vence e o que falta fazer no ciclo atual deve estar sempre à vista.
4. Simples de operar: um processo, nada externo, sem atrito para o aluno.
