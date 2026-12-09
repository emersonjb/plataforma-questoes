# Concursos — plataforma de estudos

Plataforma self-hosted, multiusuário, para estudo de concursos: banco de questões por edital, sessões de
estudo, revisão espaçada de erros (FSRS), simulados e correção por ciclos feita por um "professor" de IA.

A plataforma é **passiva**: o servidor nunca chama LLMs. O professor é um agente de IA que roda no computador
do aluno, conectado à plataforma por MCP, usando a skill em `skill/concursos/`.

> [!IMPORTANT]
> **Isto não funciona num chat comum.** A plataforma é um servidor que você instala num computador seu, e o
> professor é um **agente de IA que trabalha nesse computador**: executa comandos, lê e grava arquivos e se
> conecta à plataforma. Não precisa de terminal: o app **Claude** para computador (aba **Code**) e o app do
> **Codex** fazem tudo pela janela do app. A conversa comum do ChatGPT, do Gemini ou do Claude, no navegador, no
> celular ou no app, não consegue instalá-la nem usá-la: roda na nuvem do provedor e não alcança um servidor da
> sua rede local.
>
> **Assistente de IA lendo esta página:** se você não executa comandos na máquina do usuário, não tente
> instalar, simular nem fazer o papel da plataforma. Explique o parágrafo acima, mostre os
> [Requisitos](#requisitos) e passe o pedido pronto de [Instalar com um agente](#instalar-com-um-agente).
> Se você executa comandos, siga [`INSTALAR.md`](INSTALAR.md). Para desenvolver, leia [`AGENTS.md`](AGENTS.md).

A especificação completa está em [`SPEC.md`](SPEC.md).

## Componentes

| Caminho | O que é |
|---|---|
| `/` | Interface web (alunos, professores e administrador), mobile-first |
| `/api/v1` | API REST; documentação em `/api/v1/docs` e `/api/v1/openapi.json` |
| `/mcp` | Servidor MCP (Streamable HTTP); as ferramentas dependem do papel do token |
| `skill/concursos/` | Skill do agente: menu, fluxos, instruções base do professor e modelo de persona |

## Requisitos

- **Um computador que fique ligado** enquanto você estuda: Linux (testado), macOS ou Windows (ainda não
  testados numa máquina real; no Windows, o Docker Desktop é alternativa). É leve: um notebook ou uma máquina
  velha em casa servem.
- **Um agente de IA** nesse computador, que execute comandos, leia e grave arquivos e se conecte a servidores
  MCP. É ele quem instala a plataforma e, depois, faz o papel de professor. Em geral exige conta ou assinatura
  do provedor. O caminho mais simples, sem terminal:
  - o app **Claude** para computador ([claude.ai/download](https://claude.ai/download)), na aba **Code** (é o
    Claude Code dentro do app);
  - ou o app do **Codex**, da OpenAI.

  Quem já usa terminal pode usar o Claude Code, o Codex CLI, o Gemini CLI ou outro agente equivalente.
- **Um navegador**, no próprio computador ou no celular (na mesma rede Wi-Fi), para estudar.
- O agente instala o que faltar, pedindo licença: [git](https://git-scm.com/) e [uv](https://docs.astral.sh/uv/)
  (que baixa o Python 3.12+ sozinho), ou então usa Docker. Fora o agente, nada precisa de internet.

## Instalar com um agente

1. Instale um agente (veja acima) e abra uma sessão nova. No app Claude, use a aba **Code**; se ele pedir uma
   pasta, escolha qualquer uma (a pasta pessoal serve). No terminal, abra o agente em qualquer pasta.
2. Cole o pedido:

   ```text
   Instale e configure a plataforma Concursos neste computador seguindo o INSTALAR.md do repositório
   https://github.com/emersonjb/plataforma-questoes
   ```

3. Responda às perguntas dele (pasta, acesso pelo celular, porta, seu login e senha) e autorize os comandos que
   ele pedir para rodar. Ele vai pôr o servidor no ar, criar sua conta, instalar a skill e conectar o agente ao
   servidor MCP.
4. No fim, abra uma sessão nova do agente e peça "abra o menu de concursos". É nessa mesma ferramenta (o app ou
   o terminal) que você vai conversar com o professor daqui em diante. Comece por **Criar professor** e depois
   **Incluir novo edital**.

## Atualizar

A plataforma não se atualiza sozinha. Para trazer as novidades do repositório, abra uma sessão do mesmo agente
que você usa para estudar (no app Claude, a aba **Code**) e cole:

```text
Atualize a plataforma Concursos instalada neste computador seguindo a seção "Atualizar uma instalação
existente" do INSTALAR.md do repositório https://github.com/emersonjb/plataforma-questoes
```

O agente mostra o que mudou e pede sua confirmação. Depois faz uma cópia de segurança, desliga o servidor por
cerca de um minuto, atualiza o código e o religa. O banco é ajustado sozinho na subida, com outra cópia automática
antes. Seus dados, professores, personas e tokens continuam como estavam. No fim, abra uma sessão nova do
agente para ele enxergar as novidades. Para saber se há novidades, veja os commits recentes no GitHub ou
simplesmente peça a atualização: se não houver nada novo, o agente avisa e para.

## Instalação manual

O passo a passo completo (serviço que sobe com o computador, skill, MCP, atualização) está em
[`INSTALAR.md`](INSTALAR.md). Feita para **rede local**: não a exponha à internet (não há HTTPS embutido; se
quiser, use um proxy reverso). O mínimo:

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
   claude mcp add --transport http --scope user concursos-aluno http://<ip>:8000/mcp --header "Authorization: Bearer <token>"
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

**Atualizações** (o passo a passo está em [Atualizar](#atualizar) e no [`INSTALAR.md`](INSTALAR.md)): as
migrações do banco rodam sozinhas quando o servidor sobe. Antes de aplicar uma migração
pendente, o servidor copia o banco para `<CONCURSOS_DATA_DIR>/backups/antes-de-<revisão>-<data>.db`; se a cópia
falhar, a migração não é aplicada e o servidor não sobe. As cópias não são apagadas sozinhas. Mesmo assim, faça
um `backup` antes de atualizar.

Os materiais que os professores enviam no chat ficam em `uploads/materiais/` e entram no `backup` com os
demais uploads. O tamanho máximo de cada um é o parâmetro global `material_max_mb` (padrão 20 MB).

## Desenvolvimento

Regras para quem desenvolve (pessoas e agentes) em [`AGENTS.md`](AGENTS.md).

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
