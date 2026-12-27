/* Harness do v88h (Toqi 8107258051): roda o esperarPedido REAL de
   zeus-app-fix.js fora do navegador, com fetch falso.

   O trecho e recortado do proprio arquivo (nao ha copia da logica). Os
   prazos sao encolhidos so para o teste rodar rapido: a logica e a
   mesma que roda no aparelho. Saida: um JSON por cenario em stdout. */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ARQ = path.join(__dirname, '..', 'zeus-app-fix.js');

function trecho() {
  const src = fs.readFileSync(ARQ, 'utf8');
  const fim = 'window.__zeusFixEsperarPedido=esperarPedido;';
  const i = src.indexOf('var PEDIDO_PRAZO_MS=');
  const j = src.indexOf(fim, i);
  if (i < 0 || j < 0) throw new Error('bloco de esperarPedido nao encontrado');
  let t = src.slice(i, j + fim.length);
  t = t.replace('PEDIDO_TETO_MS=30000', 'PEDIDO_TETO_MS=600')
       .replace('PEDIDO_INTERVALO_MS=350', 'PEDIDO_INTERVALO_MS=40')
       .replace('PEDIDO_TETO_POLL_MS=4500', 'PEDIDO_TETO_POLL_MS=200');
  if (t.indexOf('PEDIDO_TETO_MS=600') < 0) throw new Error('prazos do teste nao aplicados');
  return t;
}

function rodar(cfg) {
  return new Promise(function (resolve) {
    const logs = {
      entregues: [], desistencias: [], abortes: 0, jsonIniciados: 0,
      descartes: 0, corpoResolvido: 0, corpoErro: 0
    };
    const sandbox = {
      window: {}, console: console, setTimeout: setTimeout,
      clearTimeout: clearTimeout, Promise: Promise, Date: Date,
      Math: Math, JSON: JSON
    };
    sandbox.url = function () { return 'https://zeus.teste'; };
    sandbox.token = function () { return 'tok-teste'; };
    sandbox.sessao = function () { return 'sid-teste'; };
    sandbox.seguro = function (_nome, fn) { try { fn(); } catch (e) {} };
    sandbox.status = function () {};
    sandbox.reparearUmaVez = function () {};
    if (cfg.comAbortController) {
      sandbox.AbortController = function () {
        const self = this;
        this.signal = { aborted: false, onabort: null };
        this.abort = function () {
          self.signal.aborted = true;
          logs.abortes++;
        };
      };
    }
    sandbox.fetch = function (u, opts) {
      const alvo = String(u);
      if (alvo.indexOf('/conversa/descartar') >= 0) {
        logs.descartes++;
        return Promise.resolve({
          ok: true, status: 200, json: function () { return Promise.resolve({}); }
        });
      }
      if (cfg.modo === 'transporte') {
        return Promise.reject(new TypeError('Failed to fetch'));
      }
      if (cfg.modo === 'normal') {
        return Promise.resolve({
          ok: true, status: 200,
          json: function () {
            logs.jsonIniciados++;
            return Promise.resolve({ final: true, resposta: 'oi', request_state: 'completed' });
          }
        });
      }
      /* corpo pendurado ou atrasado: headers chegam JA, corpo nao */
      const espera = cfg.modo === 'corpoAtrasado' ? 900 : null;
      return Promise.resolve({
        ok: true, status: 200,
        json: function () {
          logs.jsonIniciados++;
          if (espera === null) return new Promise(function () {});
          return new Promise(function (res) {
            setTimeout(function () {
              logs.corpoResolvido++;
              res({ final: true, resposta: 'tarde', request_state: 'completed' });
            }, espera);
          });
        }
      });
    };

    vm.runInNewContext(trecho(), sandbox);
    const inicio = Date.now();
    let terminou = false;
    function fim(tipo, dado) {
      if (terminou) return;
      terminou = true;
      if (tipo === 'entregar') logs.entregues.push(dado);
      else logs.desistencias.push(dado);
      resolve({
        modo: cfg.modo, comAbortController: !!cfg.comAbortController,
        elapsedMs: Date.now() - inicio, logs: logs,
        entregues: logs.entregues.length, desistencias: logs.desistencias.length,
        desistencia: logs.desistencias.length ? logs.desistencias[0] : null
      });
    }
    try {
      sandbox.window.__zeusFixEsperarPedido(
        'pid-1', 'texto', null,
        function (d) { fim('entregar', d); },
        function (d) { fim('desistir', d); },
        'turno-1');
    } catch (e) {
      fim('desistir', { erro: String(e && e.message || e) });
    }
  });
}

(async function () {
  const cenarios = [
    { modo: 'corpoPendurado', comAbortController: true },
    { modo: 'corpoPendurado', comAbortController: false },
    { modo: 'corpoAtrasado', comAbortController: true },
    { modo: 'normal', comAbortController: true },
    { modo: 'transporte', comAbortController: true }
  ];
  const saida = [];
  for (const c of cenarios) saida.push(await rodar(c));
  process.stdout.write(JSON.stringify(saida));
  process.exit(0);
}());
