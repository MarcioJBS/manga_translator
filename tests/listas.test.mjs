import test from "node:test";
import assert from "node:assert/strict";
import { listas } from "../app/leitor_web/listas.js";

const guardado = new Map();
globalThis.localStorage = {
  getItem: (chave) => guardado.get(chave) ?? null,
  setItem: (chave, valor) => guardado.set(chave, valor),
};

test("começa com Favoritos e Ler depois, vazias", () => {
  guardado.clear();

  assert.deepEqual(listas.todas().map((l) => [l.nome, l.mangas]), [["Favoritos", []], ["Ler depois", []]]);
});

test("alternar põe e tira o mangá só da lista escolhida", () => {
  guardado.clear();

  listas.alternar("favoritos", "A");
  listas.alternar("depois", "A");
  listas.alternar("depois", "A");

  assert.equal(listas.tem("favoritos", "A"), true);
  assert.equal(listas.tem("depois", "A"), false);
});

test("lista própria: cria, não duplica pelo nome, guarda mangás e é excluída", () => {
  guardado.clear();

  const id = listas.criar("  Terror  ");
  const repetida = listas.criar("terror");
  listas.alternar(id, "A");

  assert.equal(repetida, id);
  assert.deepEqual(listas.todas().at(-1), { id, nome: "Terror", mangas: ["A"], propria: true });
  listas.excluir(id);
  assert.equal(listas.todas().length, 2);
});

test("nome vazio não cria lista, e as fixas não são excluídas", () => {
  guardado.clear();

  assert.equal(listas.criar("   "), null);
  listas.excluir("favoritos");

  assert.equal(listas.todas().length, 2);
});

test("dado salvo com formato errado não quebra", () => {
  guardado.clear();
  guardado.set("leitor.listas", JSON.stringify({ favoritos: "x", proprias: [null, { id: 1 }] }));

  assert.deepEqual(listas.todas().map((l) => l.mangas), [[], []]);
});
