// Obras de site (ainda não baixadas): o id usado em listas, histórico e lidos, e o título e a capa
// guardados para mostrá-las na Biblioteca sem consultar o site.
import { api } from "./dados.js";

const CHAVE = "leitor.sites";   // { "site:<host>:<obra>": { titulo, capa, host } }
const PREFIXO = "site:";
const LOTE = 50;                // o endereço do pedido tem limite de tamanho

export const idSite = (host, obra) => `${PREFIXO}${host}:${obra}`;
export const ehSite = (id) => String(id).startsWith(PREFIXO);

export function partesSite(id) {
  const resto = id.slice(PREFIXO.length);
  const corte = resto.indexOf(":");
  return { host: resto.slice(0, corte), obra: resto.slice(corte + 1) };
}

export const linkSite = (id) => {
  const { host, obra } = partesSite(id);
  return `#/obra/${encodeURIComponent(host)}/${encodeURIComponent(obra)}`;
};

function ler() {
  try {
    return JSON.parse(localStorage.getItem(CHAVE)) || {};
  } catch (erro) {
    console.warn("Obras de site salvas inválidas", erro);
    return {};
  }
}

export function guardarSite(id, { titulo, capa, host }) {
  try {
    localStorage.setItem(CHAVE, JSON.stringify({ ...ler(), [id]: { titulo, capa, host } }));
  } catch (erro) {
    console.warn("Não deu para guardar a obra do site", erro);
  }
}

// As obras guardadas entre estes ids, sem as ocultas (o servidor é quem sabe).
export async function sitesVisiveis(ids, busca = "") {
  const guardadas = ler();
  const termo = busca.trim().toLowerCase();
  const candidatas = ids.filter((id) => ehSite(id) && guardadas[id]?.titulo)
    .filter((id) => guardadas[id].titulo.toLowerCase().includes(termo));
  if (!candidatas.length) return [];
  const chave = (id) => `${partesSite(id).host}~${partesSite(id).obra}`;
  const lotes = Array.from({ length: Math.ceil(candidatas.length / LOTE) },
    (_, i) => candidatas.slice(i * LOTE, (i + 1) * LOTE));
  const respostas = await Promise.all(lotes.map((lote) =>
    api.visiveis(lote.map(chave), lote.map((id) => guardadas[id].titulo))));
  const liberadas = new Set(respostas.flat());
  return candidatas.filter((id) => liberadas.has(chave(id))).map((id) => ({ id, ...guardadas[id] }));
}
