# Fluxo 10 — Configuração

## Primeira vez

1. Pergunte o endereço da instância (ex.: `http://192.168.0.10:8000`).
2. O aluno precisa de uma conta de aluno e de um token de API: cria-se a conta em `<instancia>/cadastro` e o
   token aparece ao final do cadastro (ou em "Conta → Tokens de API").
3. Oriente o registro da entrada MCP do aluno no cliente:
   - Claude Code: `claude mcp add --transport http --scope user concursos-aluno <instancia>/mcp --header "Authorization: Bearer <token>"`
   - outros clientes: tipo *Streamable HTTP*, URL `<instancia>/mcp`, cabeçalho `Authorization: Bearer <token>`.
4. Crie `~/.concursos/config.toml`:

   ```toml
   instancia = "<instancia>"
   servidor_mcp_aluno = "concursos-aluno"
   ```

5. Verifique a conexão (abaixo) e ofereça o fluxo 8 (criar professor) e o 5 (incluir edital).

## Verificação de conexão

- Servidor do aluno: `status` deve responder com a conta do aluno.
- Para cada professor em `config.toml`: `pendencias` no servidor dele deve responder.
- Se uma ferramenta não existir, a entrada MCP não está registrada no cliente (ou o cliente precisa ser
  reiniciado). Se responder "não autenticado", o token está errado ou foi revogado: gere outro na web.

## Alterações

Trocar o endereço da instância, renomear servidores MCP ou remover um professor: edite `config.toml` e lembre o
aluno de ajustar as entradas MCP correspondentes no cliente.
