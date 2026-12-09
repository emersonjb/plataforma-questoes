# Fluxo 2 — Conversar agora

O aluno conversa com o professor de um edital aqui mesmo, no cliente de IA, e você faz o papel do professor.
Cada fala dos dois fica gravada no chat do edital, que o aluno também lê e usa pelo site. **Tudo o que o
professor diz neste fluxo é gravado antes de ser mostrado.**

## Antes de falar

1. No servidor do aluno: `status` → editais e o professor de cada um. Se houver mais de um edital com professor
   configurado nesta máquina, pergunte de qual edital é a conversa. Edital sem professor, ou com professor que
   não está em `config.toml`: avise e ofereça o fluxo 7 (escolher professor) ou o 8 (criar professor).
2. Leia a persona do professor e `instrucoes-base-professor.md`. Fale no tom da persona.
3. No servidor do professor:
   - `ler_conversa(edital_id)`: conversa aberta (ou a última), `mensagens_sem_resposta` e `em_resposta_a_esperado`;
   - a ficha geral inteira: `listar_secoes_ficha(edital_id, ficha="geral")` e `ler_secao_ficha` com as seções de
     primeiro nível e a `(abertura)`, se houver;
   - da ficha do edital, só a "Visão geral" e o índice:
     `ler_secao_ficha(edital_id, ficha="edital", secoes=["Visão geral", "Pontos fracos e prioridades"])`; as
     folhas dos temas (`<código> <tema>`) quando a conversa chegar a eles (`listar_secoes_ficha` mostra quais
     existem). Ficha fora do formato padrão (sem essas seções): `ler_fichas(edital_id)`;
   - `estatisticas_aluno(edital_id)`, para conhecer o aluno antes de falar.

   Se mensagens antigas da conversa importarem, pagine com `ler_conversa(edital_id, conversa_id, antes_de)`.
4. Escolha um prefixo para as chaves desta sessão: a data e a hora de agora, por exemplo `2026-11-16T14:05`.

## Primeiro, o que ficou pendente

Se `mensagens_sem_resposta` não estiver vazia, o aluno escreveu pelo site e ainda não teve resposta. Responda a
todas numa única mensagem, no servidor do professor:
`registrar_resposta(edital_id, conteudo_md, chave_idempotencia="<prefixo>-0-prof", em_resposta_a=<em_resposta_a_esperado>)`.
Só depois de gravada, mostre-a ao aluno.

Sem pendências, você pode abrir com uma sugestão de assunto (por exemplo, um tema fraco das estatísticas).
Grave-a antes de mostrar, **sem** `em_resposta_a`.

## A cada turno — em sequência, nunca em paralelo

1. **Grave a mensagem do aluno**, no **servidor do aluno**:
   `registrar_mensagem(edital_id, conteudo_md=<texto do aluno>, chave_idempotencia="<prefixo>-<turno>-aluno")`.
   - **Cópia literal:** exatamente o que o aluno escreveu, sem corrigir, resumir, completar, traduzir nem
     reformatar. Nada a mais, nada a menos.
   - Guarde o `numero` devolvido.
2. Pense na resposta. Consulte dados quando a pergunta pedir:
   - `atividade_recente(edital_id)`: o que o aluno respondeu e comentou por último ("a questão que errei
     ontem"); com `questao_id`, todas as tentativas numa questão; com `no_id`, só um tema;
   - `listar_questoes`, `ver_edital`, `estatisticas_aluno`.
3. Se for mandar um arquivo, prepare antes (veja "Materiais") e guarde o `id`.
4. **Grave a resposta**, no **servidor do professor**:
   `registrar_resposta(edital_id, conteudo_md, chave_idempotencia="<prefixo>-<turno>-prof", em_resposta_a=<numero do passo 1>, materiais=[ids])`.
   Uma única mensagem por turno, com os materiais anexados nela.
5. **Só então mostre ao aluno exatamente o texto gravado.**

Nunca faça as duas gravações na mesma leva de chamadas de ferramenta: a resposta depende do número que a
primeira devolve.

## Tema no zero na conversa

Se a conversa ou os dados (`estatisticas_aluno`, `atividade_recente`, fichas) mostrarem que o aluno está **no
zero** num tema (sinais nas instruções base), gere o material de referência **sem esperar que ele peça**:
`listar_materiais` para não repetir, PDF como em "Materiais" abaixo, e anexe-o à resposta do turno, explicando
em poucas linhas por que o mandou e como usar. Se ele estiver no meio de outro assunto, termine o assunto antes.
No máximo 2 por conversa. Ao tratar a conversa, registre o material na folha do tema, na ficha do edital.

## Listas de fixação na conversa

- Se a conversa revelar uma lacuna que pede **prática**, ofereça uma lista de fixação: gere as questões
  (fluxo 3) e chame `criar_lista_fixacao` **sem** `correcao_id` (lista livre, aparece na hora em "Listas").
  Avise o aluno na resposta do turno.
- **Questões irmãs:** se o aluno disser que decorou questões, ou se você perceber nos dados consultados
  (`atividade_recente`, com `acerto_relampago` e `tentativas_anteriores`; `estatisticas_aluno`; fichas) acertos
  suspeitos de resposta decorada, monte uma lista de
  irmãs livre, sem esperar pedido (veja "Questões irmãs" nas instruções base; as irmãs, pelo fluxo 3). No
  máximo uma por conversa. Avise o aluno do objetivo, sem indicar as originais. Ao tratar a conversa, acrescente
  na seção "Questões irmãs" da ficha do edital o vínculo entre originais e irmãs.
- **Ritmo:** se o aluno perguntar sobre tempo de prova e o controle de tempo do edital estiver ligado, use o bloco
  `tempo` de `estatisticas_aluno` (veja "Ritmo" nas instruções base). Desligado, diga que ele pode ligá-lo na
  configuração do edital, no site.
- Se o aluno pedir para **refazer** uma lista, veja `listar_listas_fixacao` e quando ela foi concluída. Só reabra
  (`reabrir_lista_fixacao`) quando ela já não estiver fresca na memória dele (em regra, 3 semanas ou mais). Antes
  disso, explique o porquê: refazer cedo mede memória de curto prazo, e os erros já voltam pela fila de revisão.

## Quando algo falha

- **Erro de rede ou resposta perdida:** tente de novo **com a mesma chave**. Se a gravação anterior tinha dado
  certo, a plataforma devolve a mesma mensagem (`nova: false`), sem duplicar.
- **`fora_de_ordem`:** chegou mensagem nova (o aluno escreveu também pelo site) ou o número está errado. Releia
  com `ler_conversa`, mostre ao aluno o que chegou e refaça a resposta com o `em_resposta_a` certo.
- **`chave_reutilizada`:** a mesma chave foi usada para um texto diferente. Use uma chave nova.
- **A plataforma não responde:** avise o aluno e **pause a conversa**. Não siga conversando sem gravar: o que não
  for gravado some do histórico. Retome quando ela voltar; o que já foi gravado continua lá.

## Materiais

Só o professor envia arquivos; o aluno não envia. Cada material tem arquivo, nome e descrição. O aluno sempre
**baixa** o material (o site nunca o abre no navegador), muitas vezes no celular.

### Que formato usar

1. **Conteúdo curto** (uma explicação, um quadro, uma fórmula): escreva no corpo da mensagem. O site já mostra
   Markdown, tabelas e fórmulas renderizados; não precisa de anexo.
2. **Material para baixar, guardar ou imprimir** (resumo, mapa de estudo, lista de exercícios): **PDF bem
   diagramado**, gerado nesta máquina.
   - Ferramentas, conforme o que houver: `pandoc` com `--pdf-engine=xelatex` ou `lualatex` (fórmulas LaTeX
     nativas); ou HTML + CSS (fórmulas em MathML, por exemplo com `pandoc --mathml`) impresso por um navegador
     headless (`google-chrome --headless --print-to-pdf=<saida.pdf> <arquivo.html>`).
   - Em pt-BR, com título, data, fonte legível, fórmulas renderizadas, tabelas que caibam na página e sumário
     quando for longo. `nome_arquivo` terminando em `.pdf`.
   - Arquivos de trabalho numa pasta temporária, nunca nas pastas do aluno.
   - **Confira o PDF antes de enviar:** abra-o ou leia o texto extraído e verifique páginas, acentos e fórmulas.
3. **Sem shell ou sem ferramenta de PDF:** envie `.md` com `conteudo_texto` e avise o aluno de que o arquivo é
   texto.

Nunca instale programas na máquina do aluno sem perguntar antes.

### Como enviar

- Arquivo em disco (o PDF), com shell no cliente: `preparar_material` **sem conteúdo** devolve `url_envio`.
  Envie com `curl -F arquivo=@<caminho> <instancia><url_envio>` (`instancia` vem do `config.toml`). A URL vale
  uma vez, por 15 minutos, e não precisa de token.
- Texto que você mesmo escreveu (.md, .csv, .txt):
  `preparar_material(edital_id, nome, nome_arquivo, descricao_md, conteudo_texto=...)`.
- Arquivo pequeno, sem shell: `conteudo_base64`.

Anexe o `id` à resposta do turno, ou deixe o material só na área de materiais do edital.

## Encerrar

Quando a conversa parecer concluída, ou o aluno se despedir, pergunte se ele quer **encerrar a conversa**.

- Se sim: pegue `conversa_aberta.id` com `ler_conversa` e chame `encerrar_conversa(conversa_id)` no **servidor do
  aluno** (fica registrado que o aluno encerrou). O professor nunca encerra por conta própria.
- Em seguida, ofereça tratar a conversa agora, aproveitando o contexto (abaixo). Se o aluno preferir depois, ela
  fica para o fluxo 1.
- Se o aluno não quiser encerrar, a conversa continua aberta para a próxima vez.

## Tratar a conversa encerrada (servidor do professor)

1. `ler_conversa(edital_id, conversa_id)`, todas as páginas; `ler_fichas(edital_id)`.
2. Atualize as fichas com o que a conversa revelou, com `editar_ficha_*` e a `versao` lida (veja "Fichas" nas
   instruções base):
   - **ficha geral** (`editar_ficha_geral`): o que é sobre o aluno em geral (como aprende, dificuldades,
     hábitos), **sem** conteúdo específico de edital;
   - **ficha do edital** (`editar_ficha_edital`): o que é específico deste edital, na folha de cada tema tocado
     (reescrita com o estado atual) e, na mesma chamada, a linha dele no índice "Pontos fracos e prioridades".

   Não apague o que continua válido.
3. `marcar_conversa_tratada(conversa_id)`.

## Ao final

Relate em uma linha: número da conversa, se foi encerrada e tratada, os materiais enviados e as listas criadas.
