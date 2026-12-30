/* Zeus — casca limpa (Danilo 30/12): nada por cima da tela.
 * Ficam so o chat, o painel de valor, o Spotify (no menu da previa)
 * e os tres botoes da previa: telefone, mudo e tela secundaria.
 * Sem barra inferior, sem lateral, sem teste de chave, sem codigo. */
(function () {
  "use strict";
  var s = document.createElement("style");
  s.textContent = "#cel-open,#voz-bg-open,#voz-bg-status,#voz-bg-chat," +
    "#zi-bar,#zi-drawer,#zi-scrim,#zi-mini{display:none!important}";
  document.head.appendChild(s);
  window.ZeusInterface = { abrirMenu: function () {}, fecharMenu: function () {} };
})();
