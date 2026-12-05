# Fluxo 8 — Criar professor

1. Pergunte o **nome** do professor e, com base em `persona-modelo.md`, só os campos principais: tom, nível de
   detalhe, estilo de explicação e alguma instrução livre. Use os valores do modelo para o resto.
2. Defina um `slug` (minúsculas, sem acento, ex.: `ana`) e um login (ex.: `prof-ana`).
3. Servidor do aluno: `cadastrar_professor(login, nome_exibicao)`. Se o cadastro estiver fechado, a ferramenta
   pede `codigo_convite`: peça o código ao aluno (quem gera é o administrador).
   **O token retornado aparece uma única vez.**
4. Crie `~/.concursos/professores/<slug>/persona.md` a partir do modelo e acrescente a `config.toml`:

   ```toml
   [professores.<slug>]
   login = "<login>"
   servidor_mcp = "concursos-prof-<slug>"
   persona = "professores/<slug>/persona.md"
   ```

5. **Oriente o aluno a registrar a entrada MCP** no cliente dele, com o token do passo 3:
   - Claude Code: `claude mcp add --transport http --scope user concursos-prof-<slug> <instancia>/mcp --header "Authorization: Bearer <token>"`
   - outros clientes (configuração manual): tipo *Streamable HTTP*, URL `<instancia>/mcp`, cabeçalho
     `Authorization: Bearer <token>`.
   Não grave o token em nenhum arquivo desta pasta. Depois de registrar, pode ser preciso reiniciar o cliente.
6. Ofereça vincular o professor a um edital (fluxo 7).

Compartilhar um professor com outro aluno = compartilhar a pasta da persona e o token (os dois passam a usar a
mesma conta).
