// Pedidos repetidos ao servidor local. Rodar: node --test tests/dados.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { api } from "../app/leitor_web/dados.js";

let chamadas = [];
let falhar = false;
globalThis.fetch = async (url) => {
  chamadas.push(url);
  if (falhar) throw new TypeError("servidor fechado");
  return { ok: true, json: async () => [] };
};
const zerar = () => { chamadas = []; falhar = false; api.esquecer(); };

test("dois pedidos iguais ao mesmo tempo viram um só", async () => {
  zerar();
  await Promise.all([api.novidades(), api.novidades()]);
  assert.equal(chamadas.length, 1);
});

test("depois que o pedido termina, o próximo consulta de novo", async () => {
  zerar();
  await api.downloads();
  await api.downloads();
  assert.equal(chamadas.length, 2);
});

test("a lista de mangás é reaproveitada por alguns segundos", async () => {
  zerar();
  await api.mangas();
  await api.mangas();
  assert.equal(chamadas.length, 1);
  api.esquecer();
  await api.mangas();
  assert.equal(chamadas.length, 2);
});

test("pedido que falhou não fica guardado", async () => {
  zerar();
  falhar = true;
  await assert.rejects(api.mangas());
  falhar = false;
  await api.mangas();
  assert.equal(chamadas.length, 2);
});

test("esquecer não reaproveita um pedido que já estava a caminho", async () => {
  zerar();
  const antigo = api.mangas();
  api.esquecer();
  await Promise.all([antigo, api.mangas()]);
  assert.equal(chamadas.length, 2);
});
