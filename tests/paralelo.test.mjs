// Pedidos que não dependem um do outro saem juntos. Rodar: node --test tests/paralelo.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { api } from "../app/leitor_web/dados.js";
import { htmlRecomendacoes, telaConquistas } from "../app/leitor_web/extras.js";
import { telaHistorico } from "../app/leitor_web/telas.js";

const MANGA = { id: "a", tags: ["acao"], capitulos: [] };
let pedidos = [];
let soltar;
globalThis.localStorage = { getItem: () => JSON.stringify({ a: { cap: "Cap 1", pagina: 0, total: 1, quando: 1 } }), setItem() {} };
globalThis.fetch = (url) => new Promise((resolver) => {
  pedidos.push(url);
  soltar.push(() => resolver({ ok: true, json: async () => (
    url.includes("?pagina") ? { itens: [], paginas: 1, mangas: [] }
      : url.includes("historico") ? { itens: [] }
        : url.includes("seguidos") ? { mangas: [] } : [] ) }));
});

// Começa a ação, não responde nada e devolve o que já tinha saído; depois libera tudo.
async function saidosJuntos(acao) {
  pedidos = []; soltar = []; api.esquecer();
  const andando = acao();
  await new Promise((r) => setImmediate(r));
  const saidos = [...pedidos];
  soltar.forEach((s) => s());
  await andando;
  return saidos;
}

test("Parecidos pede mangás e seguidos de uma vez", async () => {
  assert.equal((await saidosJuntos(() => htmlRecomendacoes(MANGA))).length, 2);
});

test("Conquistas pede mangás e histórico de uma vez", async () => {
  assert.equal((await saidosJuntos(() => telaConquistas())).length, 2);
});

test("Histórico pede o local e o MangaDex de uma vez", async () => {
  const saidos = await saidosJuntos(async () => {
    const { completar } = await telaHistorico("");
    const alvo = { isConnected: false, querySelectorAll: () => [], innerHTML: "" };
    await completar({ querySelector: () => alvo });
  });
  assert.equal(saidos.length, 2);
});
