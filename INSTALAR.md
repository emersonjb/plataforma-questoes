# Instalação por um agente de IA

Este arquivo é para **agentes de IA que executam comandos** na máquina do usuário: Claude Code (no terminal ou
no app Claude para computador, aba Code), Codex (CLI ou app), Gemini CLI e similares. Siga os passos na ordem.
Converse com o usuário em pt-BR (ou na língua dele). Ele pode não ter familiaridade com terminal: explique em
linguagem simples o que cada comando faz antes de pedir autorização, e não peça que ele digite comandos se
você mesmo pode executá-los.

> **Não executa comandos?** Se você não consegue executar comandos na máquina do usuário (a conversa comum do
> ChatGPT, do Gemini ou do Claude, no navegador, no celular ou no app), **pare aqui**. Não tente instalar,
> simular nem fazer o papel da plataforma. Explique ao usuário que ele precisa de um agente que trabalhe no
> computador onde a plataforma vai ficar; o mais simples, sem terminal, é o app Claude para computador na aba
> **Code** ou o app do Codex. Passe a ele a seção "Requisitos" e o pedido pronto de "Instalar com um agente"
> do [`README.md`](README.md).

## O que você vai montar

- Um **servidor** (Python, FastAPI, SQLite) que fica no ar no computador do usuário. Ele serve a interface web
  (onde o aluno estuda, no computador ou no celular), a API REST e um servidor **MCP** em `/mcp`.
- A **skill** `skill/concursos/`, instalada no seu cliente: é com ela que você (ou outro agente) faz o papel de
  professor depois. A plataforma nunca chama IA: todo o trabalho de IA é do agente.
- A conta do **aluno**, a entrada MCP `concursos-aluno` no seu cliente e o arquivo `~/.concursos/config.toml`.

As contas de professor e os editais **não** fazem parte da instalação: são criados depois, pela skill
(fluxos "Criar professor" e "Incluir novo edital").

## Regras

- **Peça licença** antes de instalar software no sistema (git, uv, Docker), de criar serviços que sobem com o
  computador e de mexer em firewall.
- **Nunca grave tokens** em arquivos do repositório, da skill ou em `~/.concursos/`. Eles só vão para a
  configuração MCP do cliente. Senhas, nem lá: mostre ao usuário uma vez e pronto.
- **Nunca exponha a instância à internet** (redirecionamento de porta, túnel, IP público). Ela foi feita para
  rede local e não tem HTTPS.
- **Nunca apague nem sobrescreva** um diretório de dados (`dados/`), `~/.concursos/` ou uma skill instalada
  sem confirmação explícita.
- Se um passo falhar, leia o erro e tente corrigir uma vez. Se não der, **não force** (não apague dados, não
  edite o código da plataforma, não rode comandos destrutivos para "destravar"): escreva o relato de erro
  descrito em "Relato de erro", no fim deste arquivo, e peça ao usuário que o envie ao mantenedor.

## Passo 0 — Já existe uma instalação?

Confira antes de começar:

- `~/.concursos/config.toml` existe? Se sim, há uma instalação; a linha `instancia = "..."` diz onde.
- Algo responde em `http://127.0.0.1:8000/entrar` (`curl -s -o /dev/null -w '%{http_code}' ...`)?
- Você já está dentro de um clone deste repositório (existe `app/main.py` e `skill/concursos/SKILL.md`)?

Se houver instalação, pergunte se o usuário quer **atualizá-la** (vá para "Atualizar", no fim) ou fazer outra
separada (outra pasta, outra porta, outro diretório de dados).

## Passo 1 — Perguntas (faça todas de uma vez)

1. **Pasta** do repositório. Padrão: `~/plataforma-questoes`.
2. **Acesso pelo celular** ou por outro computador da rede? Se sim, o servidor escuta em todas as interfaces
   (`CONCURSOS_HOST=0.0.0.0`, o padrão). Se não, só no próprio computador (`CONCURSOS_HOST=127.0.0.1`).
3. **Porta.** Padrão: `8000`.
4. **Conta do aluno:** login (3 a 64 caracteres: minúsculas, dígitos, `.`, `-`, `_`; começa com letra ou
   dígito), nome de exibição e senha (mínimo 8 caracteres). O aluno também pode preferir criar a conta ele
   mesmo no navegador; nesse caso, peça o token que aparece ao final do cadastro.
5. **Manter no ar** como serviço que sobe com o computador (recomendado) ou ligar à mão quando for estudar?

Daqui em diante, `<repo>` é a pasta absoluta do repositório, `<dados>` é `<repo>/dados`, `<porta>` é a porta e
`<url>` é `http://127.0.0.1:<porta>`.

## Passo 2 — Pré-requisitos

- **git**: `git --version`.
- **uv**: `uv --version`. Se faltar, peça licença e instale pelo instalador oficial
  (Linux e macOS: `curl -LsSf https://astral.sh/uv/install.sh | sh`; Windows:
  `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`; veja
  <https://docs.astral.sh/uv/>). Não é preciso instalar Python à parte: o uv baixa um Python 3.12+ se o sistema
  não tiver.
- **Sistema:** testado em Linux. macOS e Windows nativo devem funcionar, mas não foram testados numa máquina
  real (os testes automáticos passam simulando o Windows sem banco de fusos horários). No Windows, veja as notas
  abaixo; Docker Desktop é a alternativa (veja "Alternativa: Docker").

### Notas para Windows

Os comandos deste arquivo estão em sintaxe de shell Unix. No PowerShell:

- Git, se faltar: `winget install --id Git.Git -e`.
- Variáveis de ambiente: em vez de `VAR=valor comando`, rode antes `$env:VAR = "valor"` (vale para a sessão do
  terminal). Rodando de dentro de `<repo>` com os padrões (dados em `<repo>\dados`, porta 8000), nem é preciso.
- Python do ambiente: `<repo>\.venv\Scripts\python.exe` (no lugar de `<repo>/.venv/bin/python`).
- `~` é a pasta do usuário (`$HOME`): `~/.concursos` vira `$HOME\.concursos`; `~/.claude/skills` vira
  `$HOME\.claude\skills`.
- Use `curl.exe`, não `curl` (no Windows PowerShell 5, `curl` é outro comando).

Se o seu cliente roda comandos no Git Bash (o Claude Code no Windows, por exemplo), a sintaxe Unix funciona, mas
o Python do ambiente continua em `.venv/Scripts/python.exe`.

**WSL2** também funciona (siga como Linux), mas o acesso pelo celular exige o modo de rede espelhado do WSL
(`networkingMode=mirrored`) e o WSL precisa estar ligado. Prefira o Windows nativo ou o Docker Desktop.

## Passo 3 — Código e dependências

```sh
git clone https://github.com/emersonjb/plataforma-questoes.git <repo>   # pule se já estiver no clone
cd <repo>
uv sync --frozen --no-dev
```

## Passo 4 — Administrador

Gere uma senha e crie o admin. O admin só serve para gerenciar contas e parâmetros na web; o aluno não precisa
dele no dia a dia.

```sh
uv run python -c "import secrets; print(secrets.token_urlsafe(12))"
CONCURSOS_DATA_DIR=<dados> uv run python -m app.cli criar-admin admin --senha '<senha-gerada>'
```

O comando cria o banco e aplica as migrações. Anote a senha para o relatório final.

## Passo 5 — Pôr o servidor no ar

Antes, confira que a porta está livre (o `curl` do passo 0 não pode responder nessa porta).

### Linux, como serviço (recomendado)

Crie `~/.config/systemd/user/concursos.service`, com caminhos absolutos:

```ini
[Unit]
Description=Concursos (plataforma de estudos)

[Service]
WorkingDirectory=<repo>
Environment=CONCURSOS_DATA_DIR=<dados>
Environment=CONCURSOS_HOST=0.0.0.0
Environment=CONCURSOS_PORT=<porta>
ExecStart=<repo>/.venv/bin/python -m app.main
Restart=on-failure

[Install]
WantedBy=default.target
```

(Use `CONCURSOS_HOST=127.0.0.1` se o usuário não quiser acesso pela rede.)

```sh
systemctl --user daemon-reload
systemctl --user enable --now concursos.service
```

Para o serviço subir no boot mesmo sem o usuário entrar na sessão, ofereça `loginctl enable-linger $USER`
(pode pedir senha de administrador do sistema). Logs: `journalctl --user -u concursos -f`.

### macOS, como serviço (não testado)

Crie `~/Library/LaunchAgents/local.concursos.plist` com `ProgramArguments` = `<repo>/.venv/bin/python`, `-m`,
`app.main`; `WorkingDirectory` = `<repo>`; `EnvironmentVariables` com `CONCURSOS_DATA_DIR`, `CONCURSOS_HOST` e
`CONCURSOS_PORT`; `RunAtLoad` e `KeepAlive` verdadeiros; `StandardOutPath` e `StandardErrorPath` =
`<dados>/servidor.log`. Carregue com `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/local.concursos.plist`.

### Windows, subindo com o login (não testado em Windows real)

Crie `<dados>\iniciar.cmd` (só ASCII no arquivo):

```bat
@echo off
title Concursos - servidor (fechar esta janela desliga a plataforma)
cd /d "<repo>"
set CONCURSOS_DATA_DIR=<dados>
set CONCURSOS_HOST=0.0.0.0
set CONCURSOS_PORT=<porta>
".venv\Scripts\python.exe" -m app.main >> "<dados>\servidor.log" 2>&1
```

Ponha um atalho minimizado na pasta Inicializar do usuário e ligue agora:

```powershell
$atalho = (New-Object -ComObject WScript.Shell).CreateShortcut("$([Environment]::GetFolderPath('Startup'))\Concursos.lnk")
$atalho.TargetPath = "<dados>\iniciar.cmd"
$atalho.WorkingDirectory = "<repo>"
$atalho.WindowStyle = 7
$atalho.Save()
Start-Process "<dados>\iniciar.cmd" -WindowStyle Minimized
```

O servidor fica numa janela minimizada chamada "Concursos"; fechá-la desliga a plataforma, e ela volta no
próximo login. Com `CONCURSOS_HOST=0.0.0.0`, o Firewall do Windows pode perguntar se libera o Python: oriente o
usuário a liberar **só em redes privadas**. Para o celular alcançar o servidor, a rede Wi-Fi precisa estar
marcada como privada no Windows. Log: `<dados>\servidor.log`.

### À mão (Linux e macOS, não sobrevive a reinício)

```sh
cd <repo>
CONCURSOS_DATA_DIR=<dados> CONCURSOS_PORT=<porta> nohup .venv/bin/python -m app.main >> <dados>/servidor.log 2>&1 &
```

Para parar: `kill -TERM <pid>` do processo `python -m app.main` **cujo diretório é `<repo>`** (pode haver outras
instâncias na máquina; não mate pelo nome).

### Conferir

Espere alguns segundos e confira `200` em:

```sh
curl -s -o /dev/null -w '%{http_code}\n' <url>/entrar
```

## Passo 6 — Conta do aluno

Pela API (o cadastro já vem aberto numa instalação nova). Para não brigar com aspas e acentos em nenhum shell,
salve este script num arquivo temporário, preencha os valores e rode com `uv run python <arquivo>` de dentro de
`<repo>`:

```python
import json, urllib.request

URL = "<url>"
dados = {"papel": "aluno", "login": "<login>", "nome_exibicao": "<nome>", "senha": "<senha>"}
req = urllib.request.Request(URL + "/api/v1/cadastro", data=json.dumps(dados).encode(),
                             headers={"Content-Type": "application/json"})
print(json.load(urllib.request.urlopen(req)))
```

Apague o arquivo depois (ele tem a senha). A resposta traz `"token": "cq_..."`. **O token aparece uma única vez**: guarde-o só na memória da conversa até o
passo 8. Se perder, o aluno gera outro na web, em "Conta → Tokens de API".

## Passo 7 — Instalar a skill

A skill é a pasta `<repo>/skill/concursos` inteira (`SKILL.md`, `fluxos/`, instruções e modelo de persona).
Instale **uma cópia** na pasta de skills de usuário do seu cliente:

| Cliente | Como |
|---|---|
| Claude Code (terminal ou app Claude, aba Code) | `cp -r <repo>/skill/concursos ~/.claude/skills/` (Windows: `Copy-Item -Recurse <repo>\skill\concursos $HOME\.claude\skills\`) |
| Gemini CLI | `gemini skills install <repo>/skill/concursos --scope user` |
| Codex (CLI ou app) | copie para a pasta de skills de usuário do Codex (`~/.codex/skills/` ou `~/.agents/skills/`, conforme a versão; confira a documentação) |
| Outro com suporte a skills (`SKILL.md`) | copie para a pasta de skills de usuário dele |
| Sem suporte a skills | não copie; no relatório, diga ao usuário para começar as sessões de estudo pedindo "leia `<repo>/skill/concursos/SKILL.md` e siga" |

Se já existir uma skill `concursos` instalada, compare (`diff -r`) e pergunte antes de substituir.

## Passo 8 — Registrar o servidor MCP do aluno

Uma entrada chamada `concursos-aluno`, transporte **Streamable HTTP**, URL `<url>/mcp`, cabeçalho
`Authorization: Bearer <token>`. Registre no **escopo de usuário**, para ela valer em qualquer pasta, e não só
na do repositório:

| Cliente | Como |
|---|---|
| Claude Code (terminal ou app Claude, aba Code) | `claude mcp add --transport http --scope user concursos-aluno <url>/mcp --header "Authorization: Bearer <token>"`. Se o comando `claude` não estiver disponível (comum no app), acrescente a entrada em `mcpServers`, no nível de cima de `~/.claude.json`: `"concursos-aluno": {"type": "http", "url": "<url>/mcp", "headers": {"Authorization": "Bearer <token>"}}`. Faça uma cópia do arquivo antes e preserve o resto dele |
| Gemini CLI | `gemini mcp add --scope user --transport http concursos-aluno <url>/mcp -H "Authorization: Bearer <token>"` |
| Codex (CLI ou app) | em `~/.codex/config.toml`, uma seção `[mcp_servers.concursos-aluno]` com `url = "<url>/mcp"` e o cabeçalho (`http_headers` ou `bearer_token_env_var`, conforme a versão; confira `codex mcp add --help`) |
| Outro | o mecanismo de servidores MCP remotos do cliente, com os dados acima |

Se não souber o comando exato do seu cliente, consulte a ajuda dele (`<cliente> mcp --help`) em vez de adivinhar.
Na dúvida, mostre ao usuário a URL e o cabeçalho para ele registrar.

## Passo 9 — `~/.concursos/config.toml`

Se não existir, crie (sem token):

```toml
instancia = "http://<ip-ou-127.0.0.1>:<porta>"
servidor_mcp_aluno = "concursos-aluno"
```

Use o IP da rede local (Linux: `hostname -I`; macOS: `ipconfig getifaddr en0`; Windows: `ipconfig`, linha
"Endereço IPv4" do adaptador Wi-Fi ou Ethernet) se o acesso pela rede foi
escolhido, ou `127.0.0.1` se não. Se o arquivo já existir, não sobrescreva: mostre a diferença e pergunte.

## Passo 10 — Verificar o MCP

Seu próprio cliente normalmente só enxerga uma entrada MCP nova depois de reiniciado. Verifique o servidor
direto, com o token: salve o script num arquivo temporário e rode `uv run python <arquivo> <url> <token>` de
dentro de `<repo>`.

```python
import json, sys, urllib.request

URL, TOKEN = sys.argv[1], sys.argv[2]

def chamar(corpo):
    req = urllib.request.Request(URL + "/mcp", data=json.dumps(corpo).encode(), headers={
        "Authorization": "Bearer " + TOKEN, "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream"})
    return urllib.request.urlopen(req).read().decode()

chamar({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18",
       "capabilities": {}, "clientInfo": {"name": "instalador", "version": "0"}}})
chamar({"jsonrpc": "2.0", "method": "notifications/initialized"})
print(chamar({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "status", "arguments": {}}}))
```

A saída deve trazer `"papel":"aluno"` e o login criado. `HTTP Error 401` = token errado.

## Passo 11 — Relatório ao usuário

Em poucas linhas:

- Endereço para estudar: `<url>` e, se houver acesso pela rede, `http://<ip>:<porta>` (no celular, na mesma
  rede Wi-Fi). Se o firewall do sistema estiver ativo (`ufw`, `firewalld`), avise que pode ser preciso liberar a
  porta; não mexa nele sem licença.
- Login do aluno; login `admin` e a senha gerada (para guardar num gerenciador de senhas).
- Como ligar, desligar e ver o log (o serviço criado, a janela minimizada no Windows, ou o comando à mão).
- **Próximos passos:** abrir uma sessão nova do agente (no Claude Code do terminal, `/mcp` também serve; nos
  apps, uma sessão nova, ou reiniciar o app se a entrada não aparecer) e pedir "abra o menu de concursos".
  Pela skill: **Criar professor** (cria a conta do professor, a persona e a segunda entrada MCP) e depois
  **Incluir novo edital**.

## Alternativa: Docker

Se o usuário preferir Docker (no Windows, Docker Desktop):

```sh
cd <repo>
CONCURSOS_ADMIN_LOGIN=admin CONCURSOS_ADMIN_SENHA='<senha-gerada>' docker compose up -d --build
```

O contêiner reinicia sozinho (`restart: unless-stopped`), escuta na porta 8000 e guarda os dados em `<repo>/dados`.
Para outra porta, ajuste `ports` em `docker-compose.yml`. Os passos 6 a 11 são iguais. Comandos de operação:
`docker compose exec concursos uv run python -m app.cli <comando>`.

## Atualizar uma instalação existente

O usuário normalmente só diz "atualize a plataforma". Explique em poucas palavras o que vai acontecer (cópia de
segurança, servidor fora do ar por um minuto, dados e professores preservados) e siga os passos. As regras do
início deste arquivo continuam valendo.

1. **Achar a instalação.** A linha `instancia` de `~/.concursos/config.toml` diz o endereço. A pasta `<repo>` é
   o `WorkingDirectory` do serviço (Linux: `systemctl --user cat concursos`; macOS: o `.plist` em
   `~/Library/LaunchAgents`; Windows: o `cd /d` de `<dados>\iniciar.cmd`) ou, com Docker, a pasta do
   `docker-compose.yml`. Sem pista, pergunte ao usuário. `<dados>` é o `CONCURSOS_DATA_DIR` do serviço.
2. **Ver o que há de novo.** `git -C <repo> status --short` deve vir vazio: se houver mudanças locais, pare e
   pergunte (o usuário ou outro agente pode ter mexido no código). Depois, `git -C <repo> fetch` e
   `git -C <repo> log --oneline HEAD..origin/main`. Nada listado: já está atualizada; diga isso e pare. Se houver
   novidades, resuma-as ao usuário em linguagem simples, a partir das mensagens dos commits, e confirme antes de
   continuar.
3. **Backup**, com o servidor no ar, de dentro de `<repo>`:
   `mkdir -p <dados>/backups && CONCURSOS_DATA_DIR=<dados> uv run python -m app.cli backup <dados>/backups/antes-de-atualizar-$(date +%Y%m%d-%H%M%S).tar.gz`
   (no Windows, veja as notas do passo 2: crie a pasta e escreva a data no nome à mão). Com Docker:
   `docker compose exec concursos uv run python -m app.cli backup /dados/antes-de-atualizar.tar.gz` (fica em
   `<repo>/dados`; renomeie com a data depois, se quiser guardar vários).
   Confira que o arquivo foi criado e não está vazio. Sem backup, não continue.
4. **Skill.** Compare a skill instalada com a do repositório **antes de puxar o código** (`diff -r`). Se forem
   diferentes, o usuário pode tê-la editado: pergunte antes de substituir no passo 7.
5. **Parar o servidor:** `systemctl --user stop concursos`; macOS: `launchctl bootout gui/$(id -u)/local.concursos`;
   Windows: feche a janela "Concursos" (ou encerre o processo `python -m app.main` cujo diretório é `<repo>`);
   à mão: `kill -TERM` no processo certo (veja o passo 5). Com Docker, pule: o passo seguinte recria o contêiner.
6. **Código e religar:** `git -C <repo> pull --ff-only`, depois, de dentro de `<repo>`, `uv sync --frozen --no-dev`
   e religue (`systemctl --user start concursos`; macOS: `launchctl bootstrap` como no passo 5; Windows:
   `Start-Process "<dados>\iniciar.cmd" -WindowStyle Minimized`). Com Docker: `git pull --ff-only` e
   `docker compose up -d --build`. Confira `200` em `<url>/entrar`. As migrações do banco rodam sozinhas na
   subida, com cópia automática do banco antes; se a subida falhar, não tente "consertar" o banco: escreva o
   relato de erro (veja "Relato de erro"), com as linhas do log, e peça ao usuário que o envie ao mantenedor. O
   backup do passo 3 permite voltar com `app.cli restaurar`, com o servidor parado, se o usuário quiser.
7. **Skill de novo:** copie como no passo 7 da instalação (com a confirmação do passo 4, se for o caso).
8. **Relatório:** o que mudou (o resumo do passo 2), onde ficou o backup e o próximo passo: abrir uma sessão
   nova do agente (ou reiniciar o app; no Claude Code do terminal, `/mcp` também serve), para ele enxergar
   ferramentas e instruções novas.

`~/.concursos/` (configuração e personas dos professores), os tokens e o diretório de dados não são tocados por
atualizações.

## Relato de erro

Quando um passo falhar e você não resolver com uma correção simples (dependência que não instala, servidor que
não sobe, migração que falha, `500` na conferência, MCP que não responde com o token certo):

1. Escreva o relato em pt-BR, no modelo abaixo, e mostre-o ao usuário num bloco de código, pronto para copiar.
   Salve também em `~/.concursos/relatos/erro-<AAAAMMDD-HHMM>.md` (crie a pasta se faltar) e diga onde ficou.
2. Peça ao usuário que o envie ao **mantenedor do projeto**: abrindo uma issue em
   <https://github.com/emersonjb/plataforma-questoes/issues/new> (é preciso conta no GitHub) ou pelo canal que
   ele já usa com o mantenedor. Não abra a issue você mesmo, salvo se ele pedir.
3. Diga em que estado a instalação ficou (o que já está pronto, o que falta, se o servidor está no ar) e o que
   o usuário pode fazer enquanto isso.

**Nunca ponha no relato:** tokens (`cq_…`), senhas, o conteúdo de `<dados>/secret_key`, dados pessoais (nome,
login, e-mail) nem conteúdo do aluno. Caminhos com o nome do usuário viram `~` ou `<repo>`. Se a mensagem de
erro trouxer algum desses dados, substitua por `[removido]`.

```markdown
## Relato de erro — plataforma Concursos (instalação/atualização)

**Data:** <data e hora>
**Passo:** <ex.: Passo 5 — Pôr o servidor no ar (Linux, como serviço)>
**Comando:** <o comando exato, com os dados sensíveis removidos>
**Saída (literal):**
<trecho relevante, num bloco de código>
**Log do servidor:** <últimas linhas relevantes de `<dados>/servidor.log` ou `journalctl --user -u concursos`, se houver>
**Ambiente:** sistema <e versão>; agente/cliente de IA <nome>; instalação <serviço, à mão ou Docker>;
versão da plataforma <`git -C <repo> rev-parse --short HEAD`>; uv <`uv --version`>
**O que já foi tentado:** <tentativas e resultado>
```
