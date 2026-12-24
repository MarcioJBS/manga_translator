// Rodar: node --test tests/debounce.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { debounce } from "../app/leitor_web/debounce.js";

test("só a última chamada da rajada roda, depois da pausa", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const vistos = [];
  const f = debounce((v) => vistos.push(v), 300);
  f("n"); t.mock.timers.tick(100); f("na"); t.mock.timers.tick(299);
  assert.deepEqual(vistos, []);
  t.mock.timers.tick(1);
  assert.deepEqual(vistos, ["na"]);
});

test("cancelar impede a chamada pendente", (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  const vistos = [];
  const f = debounce((v) => vistos.push(v), 300);
  f("x"); f.cancelar(); t.mock.timers.tick(500);
  assert.deepEqual(vistos, []);
});
