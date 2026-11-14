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
})();
