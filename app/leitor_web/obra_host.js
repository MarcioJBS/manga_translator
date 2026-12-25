// Página de uma obra que ainda está só no site: capa, descrição, capítulos e o botão de baixar.
import { api, esc } from "./dados.js";
import { acao, baixar, imagemDoHost } from "./hosts.js";


export async function telaObraHost(host, id) {
  const obra = await api.obraDoHost(host, id);
  if (obra.erro) return `<p class="vazio">${esc(obra.erro)}</p>`;
  const caminho = (...partes) => partes.map(encodeURIComponent).join("/");
  const tags = obra.tags.map(({ nome, chave }) => (chave
    ? `<a class="tag" href="#/genero/${caminho(host, chave, nome)}">${esc(nome)}</a>`
    : `<span class="tag">${esc(nome)}</span>`)).join("")
    + (obra.status ? `<span class="tag status">● ${esc(obra.status)}</span>` : "");
  return `
    <section class="obra" aria-labelledby="titulo-obra">
      <div class="obra-topo">
        <div class="capa">${imagemDoHost(obra)}</div>
        <div class="obra-dados">
          <h1 id="titulo-obra">${esc(obra.titulo)}</h1>
          <div class="original">No ${esc(obra.host)}</div>
          <div class="acoes">${acao(obra)}</div>
          <div class="tags">${tags}</div>
        </div>
      </div>
      ${obra.descricao ? `<p class="descricao">${esc(obra.descricao)}</p>` : ""}
    </section>
    <h2 class="secao">Capítulos <span class="num">${obra.capitulos.length}</span></h2>
    ${obra.capitulos.length
      ? `<div class="capitulos">${[...obra.capitulos].reverse()
        .map((nome, i) => `<a class="cap-site" href="#/online/${caminho(host, id)}/${obra.capitulos.length - 1 - i}">
          ${esc(nome)}</a>`).join("")}</div>`
      : `<p class="vazio">O site não lista capítulos dessa obra.</p>`}`;
}

export function ligarObraHost(raiz, host) {
  const botao = raiz.querySelector("[data-obra]");
  botao?.addEventListener("click", () => baixar(botao, host));
}
