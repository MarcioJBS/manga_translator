import test from "node:test";
import assert from "node:assert/strict";
import { contadorDeCliques } from "../app/leitor_web/ocultos.js";

test("abre só no quinto clique seguido", () => {
  const clicar = contadorDeCliques(5, 3000);

  const respostas = [0, 100, 200, 300, 400].map((quando) => clicar(quando));

  assert.deepEqual(respostas, [false, false, false, false, true]);
});

test("cliques espalhados no tempo não abrem", () => {
  const clicar = contadorDeCliques(5, 3000);

  const respostas = [0, 1000, 2000, 2900, 4000].map((quando) => clicar(quando));

  assert.equal(respostas.includes(true), false);
});

test("depois de abrir, a contagem recomeça", () => {
  const clicar = contadorDeCliques(2, 3000);
  clicar(0);
  clicar(1);

  assert.equal(clicar(2), false);
});
