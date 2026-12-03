---
name: Concursos
description: Caderno de erros bem cuidado. Trilho azul-tinta para navegar, papel branco para trabalhar e o marca-texto como sistema de estado.
colors:
  tinta: "#16233b"
  tinta-forte: "#0d1628"
  tinta-texto: "#ffffff"
  trilho-realce: "#22355a"
  trilho-texto: "#dbe3f2"
  trilho-titulo: "#8d9bb8"
  caneta: "#2350b8"
  caneta-fundo: "#f1f5fd"
  voce: "#6a46c2"
  voce-fundo: "#f5f0ff"
  ok: "#1d7a45"
  erro: "#c2364a"
  aviso: "#8a6200"
  g-amarelo: "#ffe14d"
  g-verde: "#8ee69a"
  g-rosa: "#ffa3b3"
  g-lilas: "#d3c0ff"
  g-texto: "#1e2329"
  chao: "#f6f7f9"
  papel: "#ffffff"
  papel-2: "#f8f9fb"
  pauta: "#e2e6ed"
  pauta-forte: "#c7cdd8"
  grafite: "#1e2329"
  fraco: "#5d6673"
typography:
  display:
    fontFamily: "Atkinson Hyperlegible Next, Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "2.5rem"
    fontWeight: 650
    lineHeight: "3rem"
    letterSpacing: "-0.022em"
  numeral:
    fontFamily: "Atkinson Hyperlegible Next, Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "2rem"
    fontWeight: 650
    lineHeight: "2.5rem"
    letterSpacing: "-0.02em"
    fontFeature: "tnum"
  headline:
    fontFamily: "Atkinson Hyperlegible Next, Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 650
    lineHeight: "1.5rem"
    letterSpacing: "-0.012em"
  title:
    fontFamily: "Atkinson Hyperlegible Next, Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "1.05rem"
    fontWeight: 650
    lineHeight: "1.5rem"
  body:
    fontFamily: "Atkinson Hyperlegible Next, Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: "1.5rem"
  reading:
    fontFamily: "Literata, Georgia, Times New Roman, serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: "1.75rem"
  reading-margin:
    fontFamily: "Literata, Georgia, Times New Roman, serif"
    fontSize: "0.95rem"
    fontWeight: 400
    lineHeight: "1.5rem"
  label:
    fontFamily: "Atkinson Hyperlegible Next, Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "0.85rem"
    fontWeight: 650
    lineHeight: "1.25rem"
  small:
    fontFamily: "Atkinson Hyperlegible Next, Atkinson Hyperlegible, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: "1.25rem"
  mono:
    fontFamily: "JetBrains Mono, ui-monospace, SF Mono, Menlo, Consolas, monospace"
    fontSize: "0.88em"
    fontWeight: 400
  wordmark:
    fontFamily: "Literata, Georgia, serif"
    fontSize: "1.2rem"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.01em"
rounded:
  raio: "10px"
  raio-p: "7px"
  caixa: "4px"
  pilula: "999px"
  grifo: ".55em .2em .65em .25em"
spacing:
  e1: "0.25rem"
  e2: "0.5rem"
  e3: "0.75rem"
  e4: "1rem"
  e5: "1.5rem"
  e6: "2.5rem"
  pauta: "1.5rem"
  toque: "44px"
  medida: "68ch"
components:
  button-primary:
    backgroundColor: "{colors.tinta}"
    textColor: "{colors.tinta-texto}"
    typography: "{typography.body}"
    rounded: "{rounded.raio-p}"
    padding: "0 1.15rem"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.tinta-forte}"
  button-primary-grande:
    backgroundColor: "{colors.tinta}"
    textColor: "{colors.tinta-texto}"
    rounded: "{rounded.raio-p}"
    padding: "0 1.4rem"
    height: "52px"
  button-secondary:
    backgroundColor: "{colors.papel}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.raio-p}"
    padding: "0 1.15rem"
    height: "44px"
  button-secondary-hover:
    backgroundColor: "{colors.papel-2}"
  button-discreto:
    backgroundColor: "transparent"
    textColor: "{colors.tinta}"
    rounded: "{rounded.raio-p}"
    padding: "0 .6rem"
    height: "44px"
  button-voce:
    backgroundColor: "{colors.voce-fundo}"
    textColor: "{colors.voce}"
    rounded: "{rounded.raio-p}"
    padding: "0 1.15rem"
    height: "44px"
  button-voce-aberto:
    backgroundColor: "{colors.voce}"
    textColor: "{colors.papel}"
  input:
    backgroundColor: "{colors.papel}"
    textColor: "{colors.grafite}"
    rounded: "{rounded.raio-p}"
    padding: ".55rem .8rem"
    height: "44px"
  alternativa:
    backgroundColor: "{colors.papel}"
    textColor: "{colors.grafite}"
    typography: "{typography.reading}"
    rounded: "{rounded.raio}"
    padding: ".75rem .95rem"
    height: "56px"
  alternativa-escolhida:
    backgroundColor: "{colors.voce-fundo}"
    textColor: "{colors.grafite}"
  cartao:
    backgroundColor: "{colors.papel}"
    textColor: "{colors.grafite}"
    rounded: "{rounded.raio}"
    padding: "1.25rem 1.5rem"
  voz-aluno:
    backgroundColor: "{colors.voce-fundo}"
    textColor: "{colors.grafite}"
    typography: "{typography.reading}"
    rounded: "{rounded.raio}"
    padding: ".85rem 1.05rem .95rem"
  voz-professor:
    backgroundColor: "{colors.caneta-fundo}"
    textColor: "{colors.grafite}"
    typography: "{typography.reading}"
    rounded: "{rounded.raio}"
    padding: ".85rem 1.05rem .95rem"
  tarefa:
    backgroundColor: "{colors.papel}"
    textColor: "{colors.grafite}"
    padding: "1rem 1.25rem"
    height: "72px"
  selo:
    backgroundColor: "transparent"
    textColor: "{colors.fraco}"
    rounded: "{rounded.pilula}"
    padding: "0 .5rem"
  contador:
    backgroundColor: "{colors.g-amarelo}"
    textColor: "{colors.tinta}"
    rounded: "{rounded.pilula}"
    padding: "0 .45rem"
  trilho-link:
    backgroundColor: "{colors.tinta}"
    textColor: "{colors.trilho-texto}"
    rounded: "{rounded.raio-p}"
    padding: "0 .6rem"
    height: "38px"
  trilho-link-ativo:
    backgroundColor: "{colors.trilho-realce}"
    textColor: "{colors.tinta-texto}"
---

# Design System: Concursos

## Overview

**Creative North Star: "O Caderno de Erros"**

O estudo como um caderno de erros bem cuidado. Um trilho azul-tinta à esquerda é o lugar de navegar; o papel branco, sobre um chão frio levemente acinzentado, é o lugar de trabalhar; e o marca-texto é o sistema de estado. O que está pendente, o que deu certo, o que deu errado e o que é a voz do aluno aparecem como grifos inclinados, de bordas irregulares, por cima do texto, como num caderno de verdade. A interface recusa tanto o painel de cartões com métricas, que é o padrão da categoria, quanto o caderno creme com serifa, que seria o oposto previsível.

A densidade é de ferramenta de leitura: uma coluna de medida fixa (até 45rem, texto de leitura a 68ch) e, quando a página pede, uma margem à direita que carrega placar, tema, origem, sumário ou a régua do ciclo. A largura extra da tela vai para a margem e nunca para alongar a linha. Tudo corre numa pauta de 24 px: a altura de linha da interface é 1.5rem e os títulos, números e espaçamentos são múltiplos ou metades dela.

A cor é escassa e tem significado. O azul-tinta pertence ao que se aperta e ao trilho. O verde, o rosa e o amarelo são grifos de estado. O lilás é sempre o aluno e a caneta azul é sempre o professor, nas mesmas formas em todas as telas. O estado nunca depende só da cor: o erro também é riscado, a dúvida também é tracejada, a tarefa feita também tem a caixa marcada e o texto riscado.

**Key Characteristics:**
- Trilho tinta fixo de 240 px no computador; barra tinta no topo com menu no celular.
- Papel branco com bordas de pauta finas (1px) sobre chão frio; quase sem sombra.
- Grifo de marca-texto como linguagem de estado: amarelo pendente ou dúvida, verde acerto, rosa erro (riscado), lilás a voz do aluno.
- Atkinson Hyperlegible Next na interface, Literata na leitura, JetBrains Mono no código.
- Pauta de 24 px como ritmo vertical único.
- Coluna de medida fixa; a largura que sobra vira margem.
- Modo escuro completo por `prefers-color-scheme`, com grifos translúcidos.

## Colors

Uma paleta fria e contida de grafite e papel, com um azul-tinta para a ação e quatro marca-textos cujos significados são compromisso de marca.

### Primary
- **Azul-Tinta** (tinta): o trilho de navegação, a barra do topo no celular e tudo que se aperta: botão primário cheio, contorno e texto do botão secundário, links, a caixa das tarefas, o cursor de texto e o `accent-color` de caixas e rádios. Também traça as medidas finas que o aluno lê como progresso (barra de progresso da sessão, régua do ciclo e o marco "hoje", barra de volume nas estatísticas).
- **Tinta Funda** (tinta-forte): o hover do botão primário.
- **Realce do Trilho** (trilho-realce): fundo do item ativo e do hover no trilho e no menu do celular. Os tons do trilho (trilho-texto para os links, trilho-titulo para os nomes de grupo e o botão Sair) só existem dentro dele.

### Secondary
- **Caneta Azul** (caneta): a voz do professor. Rótulo e borda das falas do professor, a mensagem geral da correção, o rótulo do professor na margem do Início. O fundo da caneta (caneta-fundo) é o papel em que o professor escreve. A caneta também colore o anel de foco (a 70%) e o brilho do campo em foco (a 25%), um uso utilitário que não carrega a voz.

### Tertiary
- **Lilás do Aluno** (voce, voce-fundo, g-lilas): a voz do aluno. A alternativa que o aluno escolheu, a fala "Você escreveu", o botão "Meu comentário", as questões respondidas no mapa do simulado, a mensagem do aluno na conversa e o grifo lilás de "perguntas abertas" que o aluno deve responder.

### Os marca-textos (estado)
- **Amarelo Marca-Texto** (g-amarelo): pendente ou dúvida. Grifo padrão de "o que falta" nas tarefas do dia, revisões vencidas, a dúvida marcada antes do gabarito, o contador do trilho, o ponto de pendência do menu, a seleção de texto e o símbolo do caderno na marca.
- **Verde Acerto** (g-verde, com ok para traços e texto): acerto. Faixa de resultado, selo "gabarito", letra da alternativa correta, linhas que entraram no histórico das fichas, barras de desempenho alto.
- **Rosa Erro** (g-rosa, com erro para traços e texto): erro. Faixa de resultado, letra da alternativa errada, linhas que saíram, alerta de erro, cronômetro urgente, botão de perigo. Palavras de erro grifadas em rosa também são riscadas.
- **Âmbar de Aviso** (aviso): o texto e o traço tracejado da questão duvidosa no mapa, barra de desempenho médio, borda do alerta de aviso.

### Neutral
- **Chão Frio** (chao): fundo da página, atrás do papel.
- **Papel** (papel): cartões, tarefas, alternativas, campos, tabelas.
- **Papel Sombreado** (papel-2): cartão dentro de cartão, texto-base, blocos de código, cabeçalho de tabela, hover de linhas e de botões secundários.
- **Pauta** (pauta): todas as linhas finas de 1px: bordas de cartão, divisões de lista, a borda da margem, a trilha das barras.
- **Pauta Forte** (pauta-forte): bordas de campos e das letras das alternativas, contorno de selos neutros, tracejados.
- **Grafite** (grafite): texto principal e títulos.
- **Fraco** (fraco): texto secundário, datas, origem, legendas.

### Modo escuro
O modo escuro troca os mesmos tokens sob `prefers-color-scheme: dark`, sem classes extras. O chão vai a #101317 e o papel a #171b20. A tinta se inverte para um azul-claro (#c9d6f2) com texto escuro (#0d1628), então o botão primário fica claro sobre o papel escuro. O trilho e o topo passam a #1a2943, com realce #263a60. Os grifos viram translúcidos (o amarelo a 30%, o verde a 26%, o rosa a 28%, o lilás a 30%) com texto quase branco, para que o grifo continue sendo uma camada sobre o texto e não um bloco aceso. Caneta, lilás, ok e erro ganham versões claras (#8fb1f5, #c3aefc, #74d193, #ff8f9f). Os valores completos estão no sidecar.

### Named Rules
**The Ink Is For Pressing Rule.** Superfície cheia ou texto em azul-tinta quer dizer que dá para apertar: botões, links, a caixa da tarefa. Títulos, números e rótulos ficam em grafite. A exceção são os traços finos de medida (barra de progresso, régua do ciclo), que são tinta porque são o risco da caneta de quem está fazendo, nunca superfícies.

**The Fixed Meanings Rule.** Verde é acerto, vermelho/rosa é erro, lilás é a voz do aluno, azul-caneta é o professor. Nenhuma dessas cores serve para outra coisa, nem para decorar.

**The Grifo Is Never A Button Rule.** O grifo marca palavras e números; nunca é a superfície de um controle. Ele pode aparecer como texto dentro de uma linha clicável (a tarefa "Fazer 6 listas de fixação"), mas nunca como fundo de botão, e um botão nunca é amarelo.

## Typography

**Display Font:** Atkinson Hyperlegible Next (com system-ui)
**Body Font:** Atkinson Hyperlegible Next na interface; Literata (com Georgia) na leitura
**Label/Mono Font:** JetBrains Mono (com ui-monospace) para código e comandos

**Character:** Uma sans de legibilidade máxima, de formas abertas e algarismos inconfundíveis, conduz a interface; uma serifa de livro, quente e calma, carrega tudo o que se lê com atenção. A divisão é por função, não por hierarquia: quem fala (enunciado, alternativas, professor, aluno) fala em Literata.

As três famílias são servidas do próprio servidor (`static/vendor/fonts`, woff2 variáveis, latin e latin-ext, `font-display: swap`), sem nenhuma chamada externa.

### Hierarchy
- **Display** (650, 2.5rem/3rem no computador e 2rem/2.5rem no celular, -0.022em): o h1 da página, um por tela ("Olá, Emerson", "Correção do ciclo 9").
- **Numeral** (650, 2rem/2.5rem, algarismos tabulares, -0.02em): números grandes do edital e das estatísticas. Na margem da sessão, o placar usa 1.5rem/2rem.
- **Headline** (650, 1.25rem/1.5rem, -0.012em): h2 de seção ("Para hoje", "Meus editais"), com 3rem acima.
- **Title** (650, 1.05rem/1.5rem): h3 e os títulos da margem (0.95rem).
- **Body** (400, 1rem/1.5rem): toda a interface. Peso 500 em links de navegação e abas, 600 a 650 para ênfase.
- **Reading** (Literata 400, 1.0625rem/1.75rem, até 68ch): enunciado, mensagem geral do professor. Alternativas e falas usam Literata a 1rem com 1.6 a 1.65rem de entrelinha; a margem usa Literata 0.95rem/1.5rem.
- **Label** (650, 0.85rem/1.25rem): rótulo das vozes ("Prof. Marcus", "Você escreveu"), precedido de um ponto na cor da voz.
- **Small** (400, 0.875rem/1.25rem): origem da questão, ajuda dos campos, detalhes das tarefas, datas.
- **Mono** (JetBrains Mono, 0.88em): código em linha e em bloco, comandos dentro de alternativas, campos Markdown.
- **Wordmark** (Literata 600, 1.2rem): só a marca "Concursos" ao lado do símbolo do caderno.

### Named Rules
**The Who Speaks Reads In Serif Rule.** Enunciado, texto-base, alternativas, falas do aluno e do professor, mensagem geral e citações na margem são Literata. Botões, rótulos, números, tabelas e navegação são Atkinson. Um rótulo dentro de uma área de leitura volta para Atkinson.

**The Tabular Numbers Rule.** Todo número que se compara (contadores, placar, números do edital, tabelas, mapa do simulado) usa algarismos tabulares.

## Layout

**Pauta.** A unidade é 1.5rem (24 px), a altura de linha do corpo. Títulos usam 1.5rem, 2.5rem e 3rem de entrelinha; espaços derivam da escala e1 a e6 (0.25, 0.5, 0.75, 1, 1.5, 2.5rem). Entre blocos grandes da coluna, 2.5rem; entre seções da margem, 1.5rem com uma linha de pauta.

**Casca no computador (a partir de 64rem).** O corpo vira uma grade de duas colunas: trilho fixo de 240 px, tinta, com a marca, os grupos Praticar / Acompanhar / Organizar, contadores amarelos e a conta no pé (empurrada para baixo). O conteúdo tem padding de 2.5rem por 3.5rem e fica alinhado à esquerda, não centralizado.

**Coluna e margem.** Sem margem, a coluna vai até 68rem. Com margem, a grade é `minmax(0, 45rem)` mais 18.5rem, com 3.5rem entre elas: a coluna de leitura nunca passa de 720 px. A margem fica grudada (sticky) a 2.5rem do topo, começa 4.5rem abaixo para alinhar com o primeiro bloco depois do título, tem uma linha de pauta à esquerda e rola sozinha se for longa.

**Celular.** Uma barra tinta de 56 px no topo (sticky) com a marca e o botão do menu; o menu abre um painel tinta de até 18rem com os mesmos grupos e contadores, e um ponto amarelo no botão avisa que há pendências. A margem desce para depois da coluna, separada por uma linha de pauta, ou sobe para antes (`margem-antes`), ou some quando a página já repete o conteúdo na coluna (`margem-so-desktop`, como o sumário da correção). Padding lateral de 1rem; abaixo de 30rem os atalhos ocupam a largura toda e o texto "Continuar/Fazer" das tarefas vira só a seta.

**Alvos de toque.** Mínimo de 44 px em tudo que se aperta no celular; no computador os botões comuns descem para 40 px, os grandes ficam em 52 px.

**Pontos de quebra:** 30rem (celular estreito), 40rem (grades de duas e quatro colunas, cartão com mais padding), 48rem (h1 maior, abas sem sangria), 64rem (trilho e margem).

## Elevation & Depth

O sistema é plano. A profundidade vem do papel sobre o chão e das linhas de pauta de 1px, não de sombras. Cartão dentro de cartão troca o papel pelo papel sombreado e perde a borda. A única sombra existe para o que flutua de verdade: o painel do menu no celular.

### Shadow Vocabulary
- **Sombra Alta** (`box-shadow: 0 12px 32px rgb(13 22 40 / .18)`; no escuro `rgb(0 0 0 / .5)`): só o painel do menu que abre sobre o conteúdo.

### Named Rules
**The Paper Not Plastic Rule.** Cartões, tarefas, alternativas e campos não têm sombra. Separar é com pauta (1px) ou trocando papel por papel sombreado.

## Shapes

Cantos levemente arredondados e consistentes: 10px nas folhas (cartões, tarefas, alternativas, vozes, alertas, tabelas) e 7px nos controles (botões, campos, itens do trilho, sumário, mapa). Pílula só para selos, contadores e barras. A caixa da tarefa tem 4px e borda de 2px tinta; a letra da alternativa é um círculo de 2rem. Bordas de controle são de 1.5px (botões, campos, alternativas); bordas de folha, de 1px.

O grifo é a única forma irregular: cantos assimétricos (`.55em .2em .65em .25em`), um gradiente a 100 graus que deixa a ponta direita esmaecer como tinta acabando, e `box-decoration-break: clone` para quebrar bem entre linhas. O marcador do item ativo no trilho é um quadradinho amarelo inclinado -8 graus, a mesma mão. Setas e chevrons são desenhados (SVG de traço ou bordas em CSS), nunca caracteres.

## Components

### Buttons
Firmes e quietos: tinta cheia para a ação principal, contorno tinta para o resto.
- **Shape:** cantos de 7px, borda de 1.5px, altura de 44px (40px no computador; 52px no grande).
- **Primary:** fundo tinta, texto branco, Atkinson 650 a 1rem, padding 0 1.15rem, ícone de traço à esquerda quando houver ("Estudar" com o triângulo de play).
- **Hover / Focus:** hover escurece para tinta funda; pressionado desce 1px; foco com anel de 3px na caneta a 70%, afastado 2px.
- **Secundário:** papel com borda e texto tinta; um número dentro fica em fraco, peso 500 ("Revisar erros 80"), nunca grifado.
- **Discreto:** sem fundo nem borda, texto tinta, para ações de linha ("Pré-visualizar").
- **Voz do aluno:** fundo lilás claro, borda e texto lilás; aberto, vira lilás cheio. Usado só para revelar o que o aluno escreveu.
- **Perigo:** transparente, texto e borda em erro.
- **Desabilitado:** opacidade 0.45.

### Selos e contadores
- **Selo neutro:** pílula com contorno pauta-forte, texto fraco a 0.8rem ("sua resposta").
- **Selo de estado:** o mesmo selo sem contorno e com grifo (verde "gabarito", rosa "anulada" riscado, amarelo "duvidosa", "em elaboração").
- **Contador do trilho:** pílula amarela cheia com número tinta, 700 a 0.78rem, tabular. Conta o que espera o aluno.

### Cards / Containers
- **Corner Style:** 10px.
- **Background:** papel; cartão interno em papel sombreado sem borda.
- **Shadow Strategy:** nenhuma (ver Elevation & Depth).
- **Border:** 1px pauta.
- **Internal Padding:** 1rem no celular, 1.25rem por 1.5rem a partir de 40rem.
- Na correção, os comentários por questão não ficam em cartões: são seções da coluna separadas por pauta, com 1.5rem acima.

### Inputs / Fields
- **Style:** papel, borda de 1.5px pauta-forte, 7px, altura mínima de 44px, padding 0.55rem 0.8rem.
- **Focus:** borda tinta e um brilho de 3px na caneta a 25%; hover escurece a borda para fraco.
- **Caixas e rádios:** 1.25rem, `accent-color` tinta.
- **Dúvida:** a opção "duvidosa" ganha um grifo amarelo a 55% quando marcada.

### Navigation
- **Trilho (computador):** fundo tinta, links de 38px em 500, texto trilho-texto; hover e ativo em trilho-realce com texto branco; o ativo vai a 650 e ganha o quadradinho amarelo inclinado. Nomes de grupo em 0.8rem, trilho-titulo. Conta no pé, separada por uma linha branca a 12%.
- **Topo e menu (celular):** barra tinta de 56px, marca à esquerda, botão de menu (três traços) à direita com ponto amarelo de pendência.
- **Abas:** texto fraco 500, altura de 44px; a ativa vai a grafite 650 com um sublinhado amarelo de 3px. No celular rolam na horizontal com as bordas esmaecidas.
- **Voltar:** link tinta com chevron desenhado acima do h1. A linha de contexto acima do título (o edital, o tipo de sessão) é uma trilha de volta, em fraco a 0.9rem, com link para o pai.

### Tarefas do dia (assinatura)
Uma folha de papel com linhas de pauta, uma tarefa por linha de 72px: caixa tinta de 1.25rem, o texto da tarefa a 1.05rem com o número ou objeto que importa grifado ("Fazer **6 listas de fixação**"), detalhe em fraco embaixo e, à direita, o verbo em tinta com chevron. A tarefa feita tem a caixa cheia em tinta com o visto, o texto riscado em fraco e o verbo apagado. A linha inteira é o link; o grifo é só texto dentro dela.

### Faixa de resultado e alternativas
- **Faixa:** uma linha no topo da questão respondida, separada por pauta: círculo de 1.75rem com o ícone desenhado (visto, x, traço, reticências) no fundo do grifo do estado, a palavra grifada ("Acerto" verde, "Erro" rosa e riscado) e um extra à direita em fraco ("Questão 2").
- **Alternativa:** folha de 56px de altura mínima, borda 1.5px pauta, letra num círculo de 2rem, texto em Literata. Escolhida, vira lilás (borda, fundo e letra cheia), porque a escolha é a voz do aluno. No gabarito, a correta tem letra verde e borda ok; a errada tem letra rosa, borda erro e texto riscado.

### Vozes
Borda inteira de 1px na cor da voz a cerca de 26–30%, fundo da voz, 10px, até 68ch. Rótulo em Label com um ponto na cor da voz. Aluno: lilás ("Você escreveu", texto com quebras preservadas). Professor: caneta azul. A mensagem geral da correção é a voz do professor em tamanho de leitura (1.0625rem/1.75rem) com mais respiro (1.25rem por 1.5rem). Na conversa, as mesmas cores em balões, professor à esquerda e aluno à direita, com o canto do lado de quem fala em 3px.

### Medidas
Barra de progresso da sessão de 4px em tinta sobre pauta; régua do ciclo com a parte feita em tinta e um marco vertical "hoje"; barras de desempenho em pílula de 0.5rem (verde, âmbar, rosa por faixa; tinta para volume); barra de confiança em quatro segmentos (acerto convicto, acerto duvidoso, erro duvidoso, erro convicto).

## Do's and Don'ts

### Do:
- **Do** usar azul-tinta (#16233b) só para o que se aperta, para o trilho e para os traços finos de medida.
- **Do** grifar a palavra ou o número que importa numa frase, com a cor do estado: amarelo pendente ou dúvida, verde acerto, rosa erro, lilás o aluno.
- **Do** repetir o estado pela forma: erro riscado, dúvida tracejada no mapa, tarefa feita com caixa marcada e texto riscado.
- **Do** deixar sem risco todo número grifado em rosa (contagem de erros, placar): risca-se a palavra, nunca o número.
- **Do** falar em Literata quando alguém fala (enunciado, alternativas, aluno, professor) e manter a interface em Atkinson Hyperlegible Next.
- **Do** manter a coluna de leitura até 45rem (texto a 68ch) e mandar a largura extra para a margem de 18.5rem.
- **Do** manter o ritmo na pauta de 24 px e na escala e1 a e6.
- **Do** desenhar ícones e chevrons como SVG de traço que herdam a cor do texto.
- **Do** garantir 44px de alvo de toque no celular.

### Don't:
- **Don't** pôr um grifo como fundo de botão, nem fazer um botão amarelo, verde ou rosa.
- **Don't** usar verde, rosa/vermelho, lilás ou azul-caneta fora dos seus significados.
- **Don't** riscar números.
- **Don't** pintar títulos, números ou rótulos em azul-tinta: quem não se aperta fica em grafite.
- **Don't** usar faixa lateral colorida para as vozes: a borda é inteira.
- **Don't** pôr sombra em cartões, tarefas, alternativas ou campos.
- **Don't** montar a página como painel de cartões com métricas, nem como caderno creme com serifa em tudo.
- **Don't** carregar fontes ou scripts de fora: tudo vem do próprio servidor.
