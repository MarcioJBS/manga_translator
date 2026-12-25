// Leitura direto do site, sem baixar: as páginas em cascata, com o capítulo anterior e o próximo.
import { api, esc } from "./dados.js";

export async function telaOnline(host, id, cap) {
  const indice = Number(cap);
  const dados = await api.capituloOnline(host, id, indice);
  const obra = `#/obra/${encodeURIComponent(host)}/${encodeURIComponent(id)}`;
  if (dados.erro) {
    return `<p class="vazio">${esc(dados.erro)}</p><a class="botao contorno mini" href="${obra}">← Voltar à obra</a>`;
  }
  const endereco = (i) => `#/online/${encodeURIComponent(host)}/${encodeURIComponent(id)}/${i}`;
  const passo = (i, texto) => `<a class="botao contorno mini ${i < 0 || i >= dados.capitulos.length ? "apagada" : ""}"
    href="${endereco(i)}">${texto}</a>`;
  const opcoes = dados.capitulos.map((nome, i) =>
    `<option value="${endereco(i)}" ${i === indice ? "selected" : ""}>${esc(nome)}</option>`).join("");
  const barra = `<div class="online-barra">
    ${passo(indice - 1, "← Anterior")}
    <select aria-label="Escolher capítulo">${opcoes}</select>
    ${passo(indice + 1, "Próximo →")}
  </div>`;
  const imagem = (n) => `<img src="/img-online/${encodeURIComponent(host)}?id=${encodeURIComponent(id)}&cap=${indice}&n=${n}"
    alt="Página ${n + 1}" loading="lazy">`;
  return `<div class="titulo-tela"><h2 class="secao"><a href="${obra}">${esc(dados.titulo)}</a></h2></div>
    ${barra}
    <div class="online">${Array.from({ length: dados.paginas }, (_, n) => imagem(n)).join("")}</div>
    ${barra}`;
}

export function ligarOnline(raiz) {
  raiz.querySelectorAll(".online-barra select").forEach((s) =>
    s.addEventListener("change", () => { location.hash = s.value; }));
  raiz.querySelectorAll(".online img").forEach((img) => {
    const pronta = () => img.classList.add("pronta");
    img.addEventListener("load", pronta, { once: true });
    img.addEventListener("error", () => { img.alt += " (não carregou)"; }, { once: true });
  });
}
