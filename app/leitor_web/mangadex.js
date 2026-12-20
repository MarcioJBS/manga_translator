// Tela "Seguidos no MangaDex": os mangás que você segue na sua conta, com botão para
// baixar (em português, se já existir no MangaDex) ou baixar e traduzir.
import { api, esc } from "./dados.js";

const STATUS = ["Todos", "Lendo", "Planejo ler", "Em pausa", "Relendo", "Completo", "Abandonado"];
let filtroStatus = "Todos";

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
    <a class="capa" href="https://mangadex.org/title/${esc(m.mangadex_id)}" target="_blank" rel="noopener"
      title="Abrir no MangaDex">${m.capa_url
        ? `<img src="${esc(m.capa_url)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}</a>
    <div class="titulo">${esc(m.titulo)}</div>
    <div class="sub">${esc(m.leitura || "Sem status")}${m.status ? ` · ${esc(m.status)}` : ""}</div>
    ${m.fora_da_conta ? `<span class="selo nada">Não está mais na conta</span>` : ""}
    <div class="acao-cartao">${acao}</div>
  </div>`;
}

export async function telaMangaDex(busca, atualizar) {
  const dados = await api.seguidos(atualizar);
  const topo = `<div class="titulo-tela"><h2 class="secao">Seguidos no MangaDex</h2>
    ${dados.configurado ? `<button class="botao contorno mini" id="atualizar-md">Atualizar</button>` : ""}</div>`;
  if (!dados.configurado && !dados.mangas.length) return topo + COMO_CONFIGURAR;
  const aviso = dados.erro ? `<p class="vazio">${esc(dados.erro)}</p>` : "";
  const termo = busca.toLowerCase();
  const lista = dados.mangas
    .filter((m) => filtroStatus === "Todos" || m.leitura === filtroStatus)
    .filter((m) => `${m.titulo} ${m.titulo_original}`.toLowerCase().includes(termo));
  const chips = STATUS.map((s) => {
    const n = s === "Todos" ? dados.mangas.length : dados.mangas.filter((m) => m.leitura === s).length;
    return `<button class="chip ${s === filtroStatus ? "ligado" : ""}" data-status="${s}">${s} <span class="num">${n}</span></button>`;
  }).join("");
  return `${topo}${aviso}<div class="chips">${chips}</div>` + (lista.length
    ? `<div class="grade">${lista.map(cartao).join("")}</div>`
    : `<p class="vazio">Nenhum mangá aqui.</p>`);
}

export function ligarMangaDex(raiz, redesenhar) {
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
