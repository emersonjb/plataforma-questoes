# Instruções para agentes de IA

Este repositório é a **plataforma Concursos**: um servidor self-hosted (Python, FastAPI, SQLite, Jinja2 + HTMX)
para estudar para concursos públicos, com interface web, API REST e servidor MCP. A plataforma é passiva: nunca
chama LLMs. O "professor" que corrige ciclos, cria questões e conversa com o aluno é um agente de IA usando a
skill em `skill/concursos/`. Produto e interface: somente pt-BR.

## Qual é o pedido?

- **Instalar, configurar, pôr no ar ou atualizar a plataforma** → siga [`INSTALAR.md`](INSTALAR.md) à risca.
- **Estudar** (corrigir ciclos, conversar com o professor, gerar questões, incluir edital, criar professor…) →
  isso é trabalho da skill: leia `skill/concursos/SKILL.md` e siga. Se o servidor MCP `concursos-aluno` não
  estiver disponível no seu cliente, a instalação não foi feita ou não terminou: veja `INSTALAR.md`.
- **Erro do sistema que você não resolve** (instalando, atualizando ou estudando) → não conserte a plataforma por
  conta própria: escreva o relato de erro (modelo em `INSTALAR.md`, "Relato de erro", e na skill, "Erros do
  sistema") e peça ao usuário que o envie ao mantenedor.
- **Desenvolver** (mudar código, interface, banco) → regras abaixo.
- **Você não executa comandos** (a conversa comum de um chat, na web, no celular ou no app) → não dá para
  instalar nem usar a plataforma daqui. Explique ao usuário que é preciso um agente que trabalhe no computador
  onde ela vai rodar (executar comandos, ler e gravar arquivos, conectar-se a MCP). Não precisa de terminal: o
  mais simples é o app Claude para computador, na aba Code, ou o app do Codex. Indique as seções "Requisitos" e
  "Instalar com um agente" do [`README.md`](README.md).

## Desenvolvimento

- Documentos de referência: `SPEC.md` (especificação completa, com decisões em §14 e fases em §16),
  `PRODUCT.md` (usuários e princípios) e `DESIGN.md` (sistema visual da interface).
- **Features novas seguem o rito:** dúvidas com recomendação → nova versão do `SPEC.md` → OK explícito do
  mantenedor → código. Ajustes de documentação e correções pequenas não precisam.
- `app/services/` concentra todas as regras; `app/api/` (REST), `app/mcp/` (MCP) e `app/web/` (web) só chamam os
  serviços. Não ponha regra de negócio nas camadas de entrada.
- Testes: `uv sync && uv run pytest`.
- **Dados reais:** um `dados/` existente pode ser de uma instância em uso. Nunca rode `alembic`, `app.cli` ou o
  servidor de testes contra ele: use `CONCURSOS_DATA_DIR` apontando para uma pasta temporária.
- **Migrações:** Alembic em `app/db/alembic/versions/`, aplicadas automaticamente quando o servidor sobe.
  Prefira migrações só aditivas (tabelas novas; `ALTER` no SQLite costuma recriar a tabela) e escreva um teste
  que parta da revisão anterior com dados, como em `tests/test_migracoes.py`.
- **Instância ao vivo:** o Jinja relê os templates do disco a cada requisição. Se a instância do dia a dia roda
  a partir desta pasta, editar templates aqui muda a instância na hora (e pode dar 500 se o Python
  correspondente também mudou). Desenvolva num `git worktree` separado.
- Sem dependências externas em tempo de execução: HTMX, KaTeX e fontes são servidos de `app/web/static/vendor/`.
- Textos de interface, mensagens de erro e documentação em pt-BR.
- Se mudar algo que o instalador usa (CLI, variáveis de ambiente, `/api/v1/cadastro`, nomes de ferramentas MCP,
  estrutura da skill), atualize `INSTALAR.md` e `README.md` junto.
