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

// Tempo na questão (SPEC §6.14.2): conta só enquanto a aba está visível.
// Sessões aberta, de erros e de lista: vai com a resposta. Simulado: o tempo de cada visita é somado
// no servidor; vai no autosave, na navegação, no envio e, ao sair ou esconder a página, por sendBeacon.
(function () {
  var form = document.querySelector("form[data-cronometrar]");
  if (!form) return;
  var simulado = form.getAttribute("data-cronometrar") === "simulado";
  var acumulado = 0; // ms já contados desde o último envio
  var desde = document.hidden ? null : Date.now();
  function decorrido() { return acumulado + (desde !== null ? Date.now() - desde : 0); }
  function pausar() { if (desde !== null) { acumulado += Date.now() - desde; desde = null; } }
  // Simulado: entrega os segundos inteiros contados e guarda o resto para o próximo envio.
  var entregue = 0;
  function tomar() {
    var total = decorrido();
    var s = Math.floor(total / 1000);
    acumulado = total - s * 1000;
    if (desde !== null) desde = Date.now();
    entregue += s;
    return s;
  }
  function beacon() {
    var s = tomar();
    if (s < 1 || !navigator.sendBeacon) return;
    var dados = new FormData();
    dados.append("csrf", form.querySelector("input[name=csrf]").value);
    dados.append("questao_id", form.querySelector("input[name=questao_id]").value);
    dados.append("tempo_s", String(s));
    navigator.sendBeacon(form.getAttribute("data-tempo-url"), dados);
  }
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) { pausar(); if (simulado) beacon(); }
    else if (desde === null) desde = Date.now();
  });
  if (simulado) {
    window.addEventListener("pagehide", beacon);
    form.addEventListener("submit", function () { form.querySelector("input[name=tempo_s]").value = tomar(); });
    form.addEventListener("htmx:configRequest", function (ev) { ev.detail.parameters.tempo_s = tomar(); });
    var envio = document.querySelector("form[action$='/enviar'] input[name=tempo_s]");
    if (envio) envio.form.addEventListener("submit", function () { envio.value = tomar(); });
  } else {
    form.addEventListener("submit", function () {
      form.querySelector("input[name=tempo_gasto_s]").value = Math.round(decorrido() / 1000);
    });
  }

  // Cronômetro da questão (só com o controle de tempo ligado): grifo amarelo depois do alvo.
  var relogio = document.querySelector("[data-relogio-questao]");
  var ritmo = document.querySelector("[data-ritmo]");
  if (!relogio && !ritmo) return;
  var base = relogio ? parseInt(relogio.getAttribute("data-base") || "0", 10) : 0;
  var alvo = relogio ? parseInt(relogio.getAttribute("data-alvo") || "0", 10) : 0;
  var mostrador = relogio ? relogio.querySelector("[data-relogio]") : null;
  var carga = Date.now();
  function mmss(s) {
    var h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), r = s % 60;
    return (h ? h + ":" + (m < 10 ? "0" : "") : "") + m + ":" + (r < 10 ? "0" : "") + r;
  }
  function textoRitmo(folga) {
    if (Math.abs(folga) <= 60) return "no ritmo";
    return Math.floor(Math.abs(folga) / 60) + " min " + (folga > 0 ? "adiantado" : "atrasado");
  }
  function tique() {
    if (relogio) {
      var s = base + entregue + Math.floor(decorrido() / 1000);
      mostrador.textContent = mmss(s);
      relogio.classList.toggle("passou", alvo > 0 && s > alvo);
    }
    if (ritmo) {
      var folga = parseInt(ritmo.getAttribute("data-respondidas"), 10) * parseInt(ritmo.getAttribute("data-alvo"), 10)
        - (parseInt(ritmo.getAttribute("data-decorrido"), 10) + Math.floor((Date.now() - carga) / 1000));
      ritmo.textContent = textoRitmo(folga);
      ritmo.classList.toggle("atrasado", folga < -60);
    }
    setTimeout(tique, 1000);
  }
  // O autosave devolve quantas questões estão respondidas: o ritmo acompanha.
  document.addEventListener("htmx:afterSwap", function (ev) {
    var n = ev.target.querySelector && ev.target.querySelector("[data-respondidas]");
    if (n && ritmo) ritmo.setAttribute("data-respondidas", n.getAttribute("data-respondidas"));
  });
  tique();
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
