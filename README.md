# Concursos — plataforma de estudos

Plataforma self-hosted, multiusuário, para estudo de concursos: banco de questões por edital, sessões de
estudo, revisão espaçada de erros (FSRS), simulados e correção por ciclos feita por um "professor" de IA.

A plataforma é **passiva**: o servidor nunca chama LLMs. O professor é um agente que roda na máquina do
aluno, em qualquer cliente de LLM com suporte a MCP, usando a skill em `skill/concursos/`.

A especificação completa está em [`SPEC.md`](SPEC.md).

## Componentes

| Caminho | O que é |
|---|---|
| `/` | Interface web (alunos, professores e administrador), mobile-first |
| `/api/v1` | API REST; documentação em `/api/v1/docs` e `/api/v1/openapi.json` |
| `/mcp` | Servidor MCP (Streamable HTTP); as ferramentas dependem do papel do token |
| `skill/concursos/` | Skill do agente: menu, fluxos, instruções base do professor e modelo de persona |

## Instalação

Requisitos: Python 3.12+ e [uv](https://docs.astral.sh/uv/) (ou Docker). Feita para **rede local**; não a
exponha à internet (não há HTTPS embutido; se quiser, use um proxy reverso).

### Com uv

```sh
uv sync --no-dev
CONCURSOS_DATA_DIR=./dados uv run python -m app.cli criar-admin admin
CONCURSOS_DATA_DIR=./dados uv run python -m app.main
```

Acesse `http://<ip-do-servidor>:8000`.

### Com Docker Compose

```sh
CONCURSOS_ADMIN_LOGIN=admin CONCURSOS_ADMIN_SENHA='uma-senha-forte' docker compose up -d --build
```

Os dados ficam em `./dados`. As variáveis do administrador só têm efeito enquanto não existir nenhum admin.

### Variáveis de ambiente

| Variável | Padrão | Descrição |
|---|---|---|
| `CONCURSOS_DATA_DIR` | `./dados` | SQLite (`concursos.db`) e `uploads/` |
| `CONCURSOS_HOST` | `0.0.0.0` | Endereço de escuta |
| `CONCURSOS_PORT` | `8000` | Porta |
| `CONCURSOS_SECRET_KEY` | gerada em `<dados>/secret_key` | Assina os cookies de sessão |
| `CONCURSOS_ADMIN_LOGIN` / `CONCURSOS_ADMIN_SENHA` | — | Cria o primeiro admin na primeira inicialização |

As migrações do banco são aplicadas automaticamente na inicialização.

## Primeiros passos

1. **Administrador** (web): em "Parâmetros", decida se o cadastro fica aberto; se fechar, gere convites.
2. **Aluno**: cadastre-se em `/cadastro` e guarde o token de API mostrado ao final.
3. **Agente**: copie `skill/concursos/` para a pasta de skills do seu cliente de LLM e registre o servidor MCP
   do aluno. No Claude Code, por exemplo:

   ```sh
   claude mcp add --transport http concursos-aluno http://<ip>:8000/mcp --header "Authorization: Bearer <token>"
   ```

   Em outros clientes: transporte *Streamable HTTP*, URL `http://<ip>:8000/mcp`, cabeçalho
   `Authorization: Bearer <token>`.
4. Peça ao agente o menu da skill ("abra o menu de concursos"). O fluxo **Configuração** cria
   `~/.concursos/config.toml`; **Criar professor** cadastra a conta do professor e a persona; **Incluir novo
   edital** extrai o edital, cria as questões e vincula o professor.
5. Estude pela web (celular ou desktop): Estudar, Revisar erros, Simulados, Resumos.
6. Ao fim de cada ciclo, peça ao agente para **corrigir ciclos pendentes** e leia a correção em "Revisões".

Cada conta (o aluno e cada professor) é uma entrada MCP separada no cliente, todas com a mesma URL e tokens
diferentes. Os tokens ficam na configuração do cliente, nunca nos arquivos da skill.

## Operação

```sh
uv run python -m app.cli criar-admin <login>          # cria um administrador
uv run python -m app.cli backup [arquivo.tar.gz]      # banco (cópia consistente) + uploads; pode rodar com o servidor no ar
uv run python -m app.cli restaurar <arquivo> --confirmar   # com o servidor parado
uv run python -m app.cli recalcular                   # refaz resultados, simulados e revisões a partir das tentativas
```

Com Docker, prefixe com `docker compose exec concursos` (ou `docker compose run --rm concursos` para
`restaurar`, com o serviço parado). Use sempre o mesmo `CONCURSOS_DATA_DIR` do servidor.

**Atualizações:** as migrações do banco rodam sozinhas quando o servidor sobe. Antes de aplicar uma migração
pendente, o servidor copia o banco para `<CONCURSOS_DATA_DIR>/backups/antes-de-<revisão>-<data>.db`; se a cópia
falhar, a migração não é aplicada e o servidor não sobe. As cópias não são apagadas sozinhas. Mesmo assim, faça
um `backup` antes de atualizar.

Os materiais que os professores enviam no chat ficam em `uploads/materiais/` e entram no `backup` com os
demais uploads. O tamanho máximo de cada um é o parâmetro global `material_max_mb` (padrão 20 MB).

## Desenvolvimento

```sh
uv sync
uv run pytest
```

- `app/services/` concentra todas as regras; REST (`app/api/`), MCP (`app/mcp/`) e web (`app/web/`) só as chamam.
- Valores padrão ajustáveis ficam em poucos lugares: `services/config_global.py` (parâmetros globais),
  `services/editais.py` (regras de simulado), `services/revisao.py` (agendador FSRS).
- Nova migração: `CONCURSOS_DATA_DIR=/tmp/x uv run alembic revision --autogenerate -m "descrição"` (nunca
  contra o banco de uso). Prefira migrações só aditivas (tabelas novas) e teste a partir da revisão anterior
  com dados, como em `tests/test_migracoes.py`.
- HTMX e KaTeX são servidos localmente de `app/web/static/vendor/` (a instância não precisa de internet).
