// Tela "Seguidos no MangaDex": os mangás que você segue na sua conta, com botão para
// baixar (em português, se já existir no MangaDex) ou baixar e traduzir.
import { api, esc } from "./dados.js";
import { esqueletoGrade } from "./esqueleto.js";
import { htmlPaginas, paginaAtual, POR_PAGINA } from "./paginas.js";

const STATUS = ["Todos", "Lendo", "Planejo ler", "Em pausa", "Relendo", "Completo", "Abandonado"];
let filtroStatus = "Todos";
const CONSULTA_MS = 2000;   // enquanto a atualização está na fila, relê o resultado

const COMO_CONFIGURAR = `
  <div class="vazio" style="text-align:left">
    <p><strong>Conecte sua conta do MangaDex</strong></p>
    <ol>
      <li>No MangaDex, abra <em>Settings → API Clients</em> e crie um <em>Personal client</em>.
        Ele pode ficar “pendente” até a equipe do MangaDex aprovar.</li>
      <li>Na pasta do programa, copie <code>mangadex_conta.exemplo.txt</code> para
        <code>mangadex_conta.txt</code> e preencha usuário, senha, client_id e client_secret.</li>
      <li>Volte aqui e clique em Atualizar. Esse arquivo fica só no seu computador.</li>
    </ol>
  </div>`;

function cartao(m) {
  let acao;
  if (m.local) {
    acao = `<a class="botao contorno mini" href="#/manga/${encodeURIComponent(m.local)}">Abrir</a>`;
  } else if (m.na_fila) {
    acao = `<span class="selo parcial">Na fila…</span>`;
  } else {
    acao = `<button class="botao primario mini" data-baixar="${esc(m.mangadex_id)}">Baixar</button>`;
  }
  return `<div class="cartao">
    <a class="capa" href="${m.local ? `#/manga/${encodeURIComponent(m.local)}`
    : `#/obra/mangadex/${encodeURIComponent(m.mangadex_id)}`}" title="Abrir">${m.capa_url
        ? `<img src="${esc(m.capa_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}</a>
    <div class="titulo">${esc(m.titulo)}</div>
    <div class="sub">${esc(m.leitura || "Sem status")}${m.status ? ` · ${esc(m.status)}` : ""}</div>
    ${m.fora_da_conta ? `<span class="selo nada">Não está mais na conta</span>` : ""}
    <div class="acao-cartao">${acao}</div>
  </div>`;
}

export async function telaMangaDex(busca, atualizar) {
  const dados = await api.paginaSeguidos({
    pagina: paginaAtual("mangadex", JSON.stringify([busca, filtroStatus])), por_pagina: POR_PAGINA, busca,
    leitura: filtroStatus === "Todos" ? "" : filtroStatus, atualizar: atualizar ? 1 : "",
  });
  const topo = `<div class="titulo-tela"><h2 class="secao">Seguidos no MangaDex</h2>
    ${dados.configurado ? `<button class="botao contorno mini" id="atualizar-md">Atualizar</button>` : ""}</div>`;
  if (!dados.configurado && !dados.total_geral) return topo + COMO_CONFIGURAR;
  const aviso = dados.erro ? `<p class="vazio">${esc(dados.erro)}</p>` : "";
  const chips = STATUS.map((s) => {
    const n = s === "Todos" ? dados.total_geral : dados.contagens[s] || 0;
    return `<button class="chip ${s === filtroStatus ? "ligado" : ""}" data-status="${s}">${s} <span class="num">${n}</span></button>`;
  }).join("");
  const andamento = dados.sincronizando
    ? `<p class="sub-tela" data-sincronizando role="status">Atualizando em segundo plano…</p>` : "";
  if (dados.sincronizando && !dados.total_geral) return topo + andamento + esqueletoGrade();
  return `${topo}${andamento}${aviso}<div class="chips">${chips}</div>` + (dados.mangas.length
    ? `<div class="grade">${dados.mangas.map(cartao).join("")}</div>${htmlPaginas("mangadex", dados)}`
    : `<p class="vazio">Nenhum mangá aqui.</p>`);
}

export function ligarMangaDex(raiz, redesenhar) {
  const esperando = raiz.querySelector("[data-sincronizando]");
  const consultar = () => setTimeout(async () => {
    if (!esperando.isConnected) return;
    try {
      await redesenhar();
    } catch (erro) {
      console.error(erro);   // servidor fora por um instante: tenta de novo
      consultar();
    }
  }, CONSULTA_MS);
  if (esperando) consultar();
  raiz.querySelector("#atualizar-md")?.addEventListener("click", () => redesenhar(true));
  raiz.querySelectorAll("[data-status]").forEach((b) => b.addEventListener("click", () => {
    filtroStatus = b.dataset.status;
    redesenhar();
  }));
  raiz.querySelectorAll("[data-baixar]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    b.textContent = "Iniciando…";
    try {
      const r = await api.baixar(b.dataset.baixar);
      b.replaceWith(Object.assign(document.createElement("span"), {
        className: r.ok ? "selo parcial" : "selo nada", textContent: r.mensagem,
      }));
    } catch (erro) {
      b.disabled = false;
      b.textContent = "Tentar de novo";
      console.error(erro);
    }
  }));
}
