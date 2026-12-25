// Página de uma obra que ainda está só no site: o mesmo desenho e as mesmas funções da página da
// Biblioteca (ler, favoritar, listas, lidos, ordem e parecidos), com "Baixar" no lugar de "Traduzir".
import { api, esc, historico, lidos } from "./dados.js";
import { confirmar } from "./dialogo.js";
import { esqueletoGrade } from "./esqueleto.js";
import { acao, baixar, cartao, imagemDoHost } from "./hosts.js";
import { abrirMenuLista, listas } from "./listas.js";
import { guardarSite, idSite } from "./sites.js";

const PARECIDOS_MAXIMO = 12;
let maisNovosPrimeiro = true;
let abaAberta = { id: "", aba: "capitulos" };   // redesenhar a página não volta para "Capítulos"
let atual = null;                               // { id, obra } da página desenhada

const caminho = (...partes) => partes.map(encodeURIComponent).join("/");

function tagGenero(host, { nome, chave }) {
  return chave ? `<a class="tag" href="#/genero/${caminho(host, chave, nome)}">${esc(nome)}</a>`
    : `<span class="tag">${esc(nome)}</span>`;
}

function linhaCap(endereco, nome, indice, lido, parou) {
  const rotulo = lido ? "Marcar como não lido" : "Marcar como lido";
  return `<div class="cap ${lido ? "lido" : ""}">
    <button class="olho" data-lido="${esc(nome)}" title="${rotulo}" aria-label="${rotulo}">${lido ? "✔" : "○"}</button>
    <a class="nome" href="${endereco(indice, parou?.pagina)}">${esc(nome)}${
  parou ? `<span class="onde">parou na pág. ${parou.pagina + 1}</span>` : ""}</a>
  </div>`;
}

export async function telaObraHost(host, obraId) {
  const obra = await api.obraDoHost(host, obraId);
  if (obra.erro) return `<p class="vazio">${esc(obra.erro)}</p>`;
  const id = idSite(host, obraId);
  atual = { id, obra };
  const endereco = (i, pagina = 0) => `#/online/${caminho(host, obraId)}/${i}/${pagina + 1}`;
  const h = historico.de(id);
  const lidosAqui = lidos.de(id);
  const caps = obra.capitulos.map((nome, indice) => ({ nome, indice }));
  const parou = h && caps.find((c) => c.nome === h.cap);
  const favorito = listas.tem("favoritos", id);
  const tudoLido = caps.length > 0 && caps.every((c) => lidosAqui.has(c.nome));
  const aba = abaAberta.id === id ? abaAberta.aba : "capitulos";
  const temParecidos = obra.tags.some((t) => t.chave);
  const status = obra.status ? `<span class="tag status">● ${esc(obra.status)}</span>` : "";
  const generos = obra.tags.map((t) => tagGenero(host, t)).join("");
  const botaoLer = parou
    ? `<a class="botao primario" href="${endereco(parou.indice, h.pagina)}">▷ Continuar · ${esc(h.cap)}</a>`
    : caps.length ? `<a class="botao primario" href="${endereco(0)}">▷ Começar a ler</a>` : "";
  const bloco = (titulo, html) => (html ? `<h3>${titulo}</h3><div class="tags">${html}</div>` : "");
  const ficha = bloco("Gêneros", generos) + bloco("Status", status) + bloco("Site", `<span class="tag">${esc(obra.host)}</span>`);
  const botaoAba = (nome, rotulo) => `<button role="tab" data-aba="${nome}" aria-selected="${aba === nome}"
    class="${aba === nome ? "ligado" : ""}">${rotulo}</button>`;
  const lista = (maisNovosPrimeiro ? [...caps].reverse() : caps)
    .map((c) => linhaCap(endereco, c.nome, c.indice, lidosAqui.has(c.nome), parou?.indice === c.indice ? h : null))
    .join("");
  return `
    <section class="obra" aria-labelledby="titulo-obra">
      <div class="fundo-capa" style="background-image:url('${esc(obra.capa.replace(/['()\\]/g, (c) => `%${c.charCodeAt(0).toString(16)}`))}')"></div>
      <div class="obra-topo">
        <div class="capa">${imagemDoHost(obra)}</div>
        <div class="obra-dados">
          <h1 id="titulo-obra">${esc(obra.titulo)}</h1>
          <div class="original">No ${esc(obra.host)}</div>
          <div class="acoes">
            ${botaoLer}
            <button class="botao contorno quadrado ${favorito ? "ligado" : ""}" id="favoritar"
              aria-pressed="${favorito}" title="${favorito ? "Tirar dos favoritos" : "Favoritar"}"
              aria-label="Favoritar">${favorito ? "★" : "☆"}</button>
            <button class="botao contorno" id="abrir-listas" aria-haspopup="dialog" aria-expanded="false">
              ☰ Adicionar à lista</button>
            ${acao(obra, "contorno")}
          </div>
          <div class="tags">${generos}${status}</div>
        </div>
      </div>
      ${obra.descricao ? `<p class="descricao">${esc(obra.descricao)}</p>` : ""}
    </section>
    <div class="abas" role="tablist">
      ${botaoAba("capitulos", `Capítulos <span class="num">${caps.length}</span>`)}
      ${temParecidos ? botaoAba("parecidos", "Parecidos") : ""}
    </div>
    <div class="obra-corpo" data-painel="capitulos" ${aba === "capitulos" ? "" : "hidden"}>
      <aside class="ficha">${ficha}</aside>
      <div>
        ${caps.length ? `<div class="barra-caps">
          <button class="botao contorno mini" id="ordem-caps">
            ${maisNovosPrimeiro ? "↓ Mais novos primeiro" : "↑ Mais antigos primeiro"}</button>
          <button class="botao contorno mini" id="marcar-tudo" data-lido-tudo="${tudoLido ? "" : "1"}">
            ${tudoLido ? "Desmarcar todos" : "✔✔ Marcar todos como lidos"}</button>
        </div>
        <div class="capitulos">${lista}</div>` : `<p class="vazio">O site não lista capítulos dessa obra.</p>`}
      </div>
    </div>
    ${temParecidos ? `<div id="parecidos" data-painel="parecidos" ${aba === "parecidos" ? "" : "hidden"}>${
    aba === "parecidos" ? esqueletoGrade(6) : ""}</div>` : ""}`;
}

// Parecidos: outras obras do primeiro gênero, no mesmo site. Só consulta quando a aba é aberta.
async function completarParecidos(raiz, host, obraId) {
  const alvo = raiz.querySelector("#parecidos");
  if (!alvo || alvo.hidden) return;
  const genero = atual.obra.tags.find((t) => t.chave);
  try {
    const dados = await api.generoDoHost(host, genero.chave, 1);
    const obras = dados.obras.filter((o) => o.id !== obraId).slice(0, PARECIDOS_MAXIMO);
    alvo.innerHTML = dados.erro ? `<p class="vazio">${esc(dados.erro)}</p>`
      : obras.length ? `<h2 class="secao">Mais de ${esc(genero.nome)}</h2>
          <div class="grade">${obras.map((o) => cartao(o, host)).join("")}</div>`
        : `<p class="vazio">Nada parecido por aqui ainda.</p>`;
  } catch (erro) {
    console.error(erro);
    alvo.innerHTML = `<p class="vazio">Não deu para buscar os parecidos.</p>`;
  }
}

export function ligarObraHost(raiz, host, obraId, redesenhar) {
  if (!raiz.querySelector("#favoritar")) return;   // a página veio com erro
  const { id, obra } = atual;
  const guardar = () => guardarSite(id, obra);
  const clicar = (seletor, funcao) => raiz.querySelector(seletor)?.addEventListener("click", funcao);
  completarParecidos(raiz, host, obraId);
  // onclick: o raiz é o mesmo entre um desenho e outro, e não pode acumular ouvintes
  raiz.onclick = (e) => {
    const botao = e.target.closest("[data-obra]");
    if (botao) baixar(botao, host);
  };
  clicar("#favoritar", () => {
    guardar();
    listas.alternar("favoritos", id);
    redesenhar();
  });
  clicar("#abrir-listas", (e) => {
    guardar();
    abrirMenuLista(e.currentTarget, id, redesenhar);
  });
  clicar("#ordem-caps", () => {
    maisNovosPrimeiro = !maisNovosPrimeiro;
    redesenhar();
  });
  clicar("#marcar-tudo", async (e) => {
    const marcar = Boolean(e.currentTarget.dataset.lidoTudo);
    const sim = await confirmar({   // não há como desfazer
      titulo: marcar ? "Marcar todos os capítulos como lidos?" : "Desmarcar todos os capítulos?",
      mensagem: "Isso não pode ser desfeito.",
      botao: marcar ? "Marcar todos" : "Desmarcar todos",
    });
    if (!sim) return;
    lidos.definir(id, obra.capitulos, marcar);
    redesenhar();
  });
  raiz.querySelectorAll("[data-aba]").forEach((b) => b.addEventListener("click", () => {
    abaAberta = { id, aba: b.dataset.aba };
    redesenhar();
  }));
  raiz.querySelectorAll("[data-lido]").forEach((b) => b.addEventListener("click", () => {
    lidos.alternar(id, b.dataset.lido);
    redesenhar();
  }));
}
