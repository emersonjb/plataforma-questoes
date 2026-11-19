# Fluxo 3 — Gerar novas questões

1. Pergunte (ou deduza do pedido): **edital**, **temas** e **quantidade**.
   - Sugestão padrão de temas: os que têm menos questões no banco ou pior desempenho. Para sugerir, use, no
     servidor do professor, `ver_edital` (a árvore traz `questoes_subarvore` por tema) e `estatisticas_aluno`.
2. Leia a persona, `instrucoes-base-professor.md`, o `formato_prova` e as `observacoes_aluno_md` do edital
   (tipos de questão, número de alternativas, estilo da banca, temas a evitar).
3. Use `listar_questoes(edital_id, no_id)` para ver o que já existe no tema e **não repetir** enunciados.
4. **Calibre pela banca.** Leia questões reais do edital: `listar_questoes(edital_id, no_id, origem="prova_anterior")`,
   no tema e, se houver poucas, no edital todo. Sem provas anteriores no edital, procure da mesma banca em outros
   editais (`buscar_questoes(banca=...)`). Observe o nível de exigência, o tamanho dos enunciados e, sobretudo,
   **como as alternativas erradas são construídas**. Na falta de qualquer exemplo, use o que sabe da banca e
   aplique a regra de cautela abaixo.
5. Escreva as questões no formato do edital, seguindo "Qualidade das questões" abaixo:
   - `origem: "professor"`;
   - `nos`: ids dos temas (mais específicos possível);
   - múltipla escolha: uma única correta, distribuindo a letra do gabarito;
   - certo/errado: equilibre itens certos e errados;
   - discursiva: inclua `padrao_resposta_md`;
   - textos compartilhados: `criar_texto_base` e depois `texto_base_id`; imagens: `enviar_imagem`.
6. **Confira o lote antes de enviar** (veja "Conferência" abaixo) e reescreva o que falhar.
7. `criar_questoes` em lotes de até ~20 (tudo ou nada: se uma falhar, corrija e reenvie o lote).
8. Relate: quantas questões por tema e por tipo. Não mostre os gabaritos ao aluno, a menos que ele peça.
9. Se as questões nasceram de uma lacuna (pedido do aluno, conversa, correção), ofereça montar com elas uma
   **lista de fixação**: `criar_lista_fixacao(edital_id, titulo, descricao_md, questoes=[ids na ordem])`. Veja
   "Listas de fixação" nas instruções base. Irmãs vão numa lista de irmãs própria (veja "Questões irmãs" nas
   instruções base).

Não invente lei, súmula ou jurisprudência para sustentar um gabarito. Na dúvida, não crie a questão.

## Qualidade das questões

### Dificuldade: na dúvida, mais difícil

Mire no nível das questões reais da banca. Quando não der para saber ao certo, **erre para o lado mais
difícil**: uma questão mais fácil que a prova dá ao aluno uma segurança que ele não tem; uma mais difícil só
o prepara melhor.

Mais difícil quer dizer exigir mais do conteúdo: distinções finas, exceções, combinação de dispositivos,
aplicação a um caso concreto. **Não** quer dizer enunciado ambíguo, conteúdo fora do edital, detalhe
irrelevante decorado ou gabarito discutível. O gabarito continua tendo de ser indiscutível.

**Exceção: escada de uma lista de fixação.** Quando as questões são para uma lista, as primeiras podem ficar
abaixo do nível da banca, de propósito, para firmar o fundamento; as últimas chegam ao nível dela ou acima.
Fácil aqui é a escolha de degrau, nunca descuido: mesmo as primeiras seguem as regras de distratores e de
pistas abaixo.

### Distratores: no estilo da banca ou mais difíceis, nunca mais fáceis

As alternativas erradas (e os itens errados em certo/errado) devem **imitar ao máximo a forma como a banca
erra de propósito**: se ela troca prazos, inverte regra e exceção, atribui a competência ao órgão vizinho,
mistura dois institutos parecidos ou altera uma única palavra do texto legal, faça o mesmo. Se não puder
imitar com segurança, faça distratores **mais exigentes** que os dela, nunca mais fáceis.

- Cada distrator deve ser **plausível para quem estudou pela metade**: nasça de um erro típico ou de uma
  confusão real do tema, não do nada.
- Nada de alternativa absurda, fora do assunto, engraçada ou que se elimine por bom senso sem saber o
  conteúdo. Uma alternativa assim transforma a questão de cinco opções numa de quatro.
- Distratores errados por um detalhe, não por estarem obviamente errados no conjunto.

### Sem pistas na forma: a correta nunca é sistematicamente a mais longa

A resposta tem de depender do conteúdo, nunca da aparência das alternativas. A pista mais comum em questões
geradas é a **alternativa correta mais longa e mais cuidadosa** que as outras: ela ganha ressalvas e
detalhes para ficar exata, enquanto as erradas ficam curtas. Evite ativamente:

- **Comprimento:** escreva as alternativas com tamanho e nível de detalhe parecidos. Quando a correta precisar
  de uma ressalva, dê ressalvas equivalentes às erradas. Varie qual alternativa é a mais longa: no lote, a
  correta deve ser a mais longa **mais ou menos na proporção do acaso** (cerca de 1 em 5 com cinco
  alternativas, 1 em 4 com quatro), e às vezes deve ser a mais curta.
- **Precisão e cautela:** não deixe só a correta com "em regra", "salvo", "pode"; não deixe os absolutos
  ("sempre", "nunca", "exclusivamente") só nas erradas.
- **Eco do enunciado:** não faça só a correta repetir termos do enunciado.
- **Certo/errado:** o mesmo vale para itens. Itens certos não podem ser sistematicamente mais longos ou mais
  ressalvados que os errados, nem os errados os únicos com termos absolutos.

### Questões irmãs: o mesmo conceito, outra aparência

Quando as questões forem irmãs de uma original suspeita de resposta decorada (veja "Questões irmãs" nas
instruções base), leia a original completa (`atividade_recente(edital_id, questao_id=...)`) e identifique **o
conceito que ela cobra**. A irmã cobra esse mesmo conceito, mas não pode ser respondida por quem só lembra da
original:

- **Outra situação:** outro caso concreto, outros personagens, outros valores (numa conta, outro resultado).
- **Outra redação:** enunciado e alternativas escritos do zero, sem reaproveitar frases da original.
- **Outra letra no gabarito**, diferente da original.
- **No certo/errado, inverta:** se o item original era certo, faça uma versão errada por um detalhe, e
  vice-versa; ou cobre o mesmo ponto pelo lado oposto (a regra no lugar da exceção).
- **Distrator vira correta:** quando couber, um distrator da original vira a resposta certa num caso em que ele
  se aplica.
- Duas irmãs da mesma original devem diferir também entre si (ângulos diferentes do conceito).

**Paráfrase não é irmã:** trocar palavras mantendo caso, estrutura e gabarito ainda se responde de memória.
Irmãs ficam **no nível da banca ou acima, sem escada**: o objetivo é testar, não ensinar. `nos`: os mesmos
temas da original.

## Conferência

Antes de cada `criar_questoes`, revise o lote inteiro:

1. **Comprimento:** para cada questão de múltipla escolha, conte os caracteres das alternativas e veja se a
   correta é a mais longa. Se isso acontece bem mais que a proporção do acaso (ex.: em mais de 6 de 20
   questões com cinco alternativas), reescreva até equilibrar: encurte a correta ou enriqueça os distratores.
2. **Distratores:** para cada alternativa errada, diga a si mesmo que erro de estudo levaria alguém a marcá-la.
   Se não houver resposta, troque-a.
3. **Dificuldade:** compare com as questões reais lidas no passo 4. Se o lote ficou mais fácil, endureça-o
   (numa escada de fixação, confira que os últimos degraus chegam ao nível da banca).
4. **Gabarito:** a correta é a única correta, sem margem para recurso.
5. **Irmãs:** ponha cada uma ao lado da original e pergunte: quem só lembra da original acerta esta? Se sim, é
   paráfrase; reescreva com outra situação ou outra polaridade.
