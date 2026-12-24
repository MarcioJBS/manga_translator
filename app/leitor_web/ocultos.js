// Aba escondida: não aparece no menu; abre com 5 cliques seguidos no nome do app.
// Lista os mangás baixados para ocultar ou mostrar de novo.
import { api, esc, urlCapa } from "./dados.js";

export function contadorDeCliques(necessarios, janelaMs) {
  let cliques = [];
  return (agora) => {
    cliques = [...cliques.filter((quando) => agora - quando < janelaMs), agora];
    if (cliques.length < necessarios) return false;
    cliques = [];
    return true;
  };
}

function linha(m) {
  return `<div class="linha">
    ${m.capa ? `<img src="${urlCapa(m.capa)}" alt="" loading="lazy">` : `<div class="sem-capa"></div>`}
    <div class="meio">
      <a class="titulo" href="#/manga/${encodeURIComponent(m.id)}">${esc(m.titulo)}</a>
      <div class="sub">${m.oculto ? "Oculto" : "Visível"}</div>
    </div>
    <button class="botao mini ${m.oculto ? "primario" : "contorno"}" data-ocultar="${esc(m.id)}"
      data-oculto="${m.oculto ? "" : "1"}">${m.oculto ? "Mostrar" : "Ocultar"}</button>
  </div>`;
}

export async function telaOcultos(busca) {
  const termo = busca.toLowerCase();
  const mangas = (await api.ocultos())
    .filter((m) => `${m.titulo} ${m.titulo_original}`.toLowerCase().includes(termo))
    .sort((a, b) => Number(b.oculto) - Number(a.oculto));
  return `<h2 class="secao">Ocultos</h2>
    <p class="sub-tela">Mangás ocultos somem das outras telas. Os arquivos continuam no computador.</p>
    <p class="vazio" id="erro-ocultos" role="alert" hidden></p>
    ${mangas.length ? `<div class="linhas">${mangas.map(linha).join("")}</div>`
      : `<p class="vazio">Nenhum mangá aqui.</p>`}`;
}

export function ligarOcultos(raiz, depoisDeMudar) {
  raiz.querySelectorAll("[data-ocultar]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    try {
      await api.ocultar(b.dataset.ocultar, Boolean(b.dataset.oculto));
      await depoisDeMudar();
    } catch (erro) {
      console.error(erro);
      b.disabled = false;
      const aviso = raiz.querySelector("#erro-ocultos");
      aviso.textContent = "Não deu para salvar. O Tobi Manga's ainda está aberto?";
      aviso.hidden = false;
    }
  }));
}
