// Renderiza fórmulas (.math) com o KaTeX local, na carga e após trocas do HTMX.
(function () {
  function renderizar(raiz) {
    if (!window.katex) return;
    (raiz || document).querySelectorAll(".math:not([data-ok])").forEach(function (el) {
      var tex = el.textContent;
      el.setAttribute("data-ok", "1");
      try {
        window.katex.render(tex, el, { displayMode: el.classList.contains("block"), throwOnError: true });
      } catch (e) {
        // TeX inválido: mostra o código-fonte com marcação de erro, sem quebrar a página.
        el.textContent = tex;
        el.classList.add("math-erro");
        el.title = "Fórmula inválida: " + e.message;
      }
    });
  }
  document.addEventListener("DOMContentLoaded", function () { renderizar(document); });
  document.addEventListener("htmx:afterSwap", function (ev) { renderizar(ev.target); });
  window.renderizarFormulas = renderizar;

  // Fecha o menu ao tocar fora dele.
  document.addEventListener("click", function (ev) {
    document.querySelectorAll("details.menu[open]").forEach(function (d) {
      if (!d.contains(ev.target)) d.removeAttribute("open");
    });
  });
  // Esc fecha o menu e devolve o foco ao botão que o abriu.
  document.addEventListener("keydown", function (ev) {
    if (ev.key !== "Escape") return;
    document.querySelectorAll("details.menu[open]").forEach(function (d) {
      d.removeAttribute("open");
      d.querySelector("summary").focus();
    });
  });
})();

// Cronômetro do simulado (o prazo real é do servidor; aqui é só a exibição).
(function () {
  var el = document.querySelector(".cronometro[data-restante]");
  if (!el) return;
  var fim = Date.now() + parseInt(el.getAttribute("data-restante"), 10) * 1000;
  var relogio = el.querySelector("[data-relogio]");
  function dois(n) { return (n < 10 ? "0" : "") + n; }
  function tique() {
    var s = Math.max(0, Math.round((fim - Date.now()) / 1000));
    relogio.textContent = dois(Math.floor(s / 3600)) + ":" + dois(Math.floor((s % 3600) / 60)) + ":" + dois(s % 60);
    el.classList.toggle("urgente", s <= 300);
    if (s <= 0) { window.location.reload(); return; }
    setTimeout(tique, 1000);
  }
  tique();
})();

// Tempo gasto por questão nas sessões abertas.
(function () {
  var form = document.querySelector("form[data-cronometrar]");
  if (!form) return;
  var inicio = Date.now();
  form.addEventListener("submit", function () {
    var campo = form.querySelector("input[name=tempo_gasto_s]");
    if (campo) campo.value = Math.round((Date.now() - inicio) / 1000);
  });
})();

// Botões que mostram e escondem um painel (ex.: "Meu comentário" na correção).
document.addEventListener("click", function (ev) {
  var botao = ev.target.closest("[data-alternar]");
  if (!botao) return;
  var painel = document.getElementById(botao.getAttribute("data-alternar"));
  if (!painel) return;
  var abrir = painel.hidden;
  painel.hidden = !abrir;
  botao.setAttribute("aria-expanded", abrir ? "true" : "false");
  if (abrir && window.renderizarFormulas) window.renderizarFormulas(painel);
});

// No celular, as abas do edital rolam na horizontal: mostra a aba atual.
(function () {
  var ativa = document.querySelector(".abas [aria-current]");
  if (ativa && ativa.parentNode.scrollWidth > ativa.parentNode.clientWidth) {
    ativa.parentNode.scrollLeft = ativa.offsetLeft - 16;
  }
})();

// Estatísticas: o período muda ao escolher; "Personalizado…" só mostra as datas (sem JS, ficam sempre visíveis).
(function () {
  var form = document.querySelector("form[data-periodo]");
  if (!form) return;
  var select = form.querySelector("select[name=periodo]");
  var datas = form.querySelector("[data-personalizado]");
  function mostrar() {
    var ligado = select.value === "personalizado";
    datas.hidden = !ligado;
    datas.querySelectorAll("input").forEach(function (i) { i.disabled = !ligado; });
  }
  mostrar();
  select.addEventListener("change", function () {
    mostrar();
    if (select.value === "personalizado") form.querySelector("input[name=de]").focus();
    else form.submit();
  });
})();
