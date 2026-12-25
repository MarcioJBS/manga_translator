// Obras de um gênero em um dos sites (abre pelos gêneros da página da obra).
import { api, esc } from "./dados.js";
import { baixar, cartao } from "./hosts.js";

export async function telaGenero(host, chave, nome, pagina = "1") {
  const numero = Math.max(1, Number(pagina) || 1);
  const dados = await api.generoDoHost(host, chave, numero);
  const endereco = (p) => `#/genero/${[host, chave, nome].map(encodeURIComponent).join("/")}/${p}`;
  const passo = (p, texto, pode) => (pode
    ? `<a class="botao contorno mini" href="${endereco(p)}">${texto}</a>` : "");
  const corpo = dados.erro ? `<p class="vazio">${esc(dados.erro)}</p>`
    : dados.obras.length ? `<div class="grade">${dados.obras.map((o) => cartao(o, host)).join("")}</div>`
      : `<p class="vazio">Nada encontrado nesta página.</p>`;
  return `<div class="titulo-tela"><h2 class="secao">${esc(nome)}</h2></div>
    <div id="obras-genero">${corpo}</div>
    <div class="paginas-host">
      ${passo(numero - 1, "← Anterior", numero > 1)}
      <span class="sub">Página ${numero}</span>
      ${passo(numero + 1, "Próxima →", dados.obras.length > 0)}
    </div>`;
}

export function ligarGenero(raiz, host) {
  raiz.querySelector("#obras-genero").addEventListener("click", (evento) => {
    const botao = evento.target.closest("[data-obra]");
    if (botao) baixar(botao, host);
  });
}
