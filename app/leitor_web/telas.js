// Telas fora do leitor: Início, Biblioteca, Histórico e a página de cada mangá.
import { api, biblioteca, esc, haQuanto, historico, lidos, urlImagem } from "./dados.js";
import { aplicarFiltros, htmlFiltros, htmlRecomendacoes } from "./extras.js";

const linkLer = (id, cap, pagina = 0) =>
  `#/ler/${encodeURIComponent(id)}/${encodeURIComponent(cap)}/${pagina + 1}`;
const linkObra = (id) => `#/manga/${encodeURIComponent(id)}`;

function capa(m) {
  return m.capa ? `<img src="${urlImagem(m.capa)}" alt="" loading="lazy">` : "";
}

function progressoTraducao(m) {
  const total = m.capitulos.reduce((s, c) => s + c.total, 0);
  const feitas = m.capitulos.reduce((s, c) => s + c.traduzidas, 0);
  return { total, feitas, pct: total ? Math.round((100 * feitas) / total) : 0 };
}

function cartao(m) {
  const p = progressoTraducao(m);
  const caps = m.capitulos.filter((c) => c.traduzidas > 0).length;
  return `<a class="cartao" href="${linkObra(m.id)}">
    <div class="capa">${capa(m)}</div>
    <div class="titulo">${esc(m.titulo)}</div>
    <div class="sub"><span class="num">${caps}/${m.capitulos.length}</span> caps traduzidos</div>
    <div class="barra" title="${p.pct}% das páginas traduzidas"><i style="width:${p.pct}%"></i></div>
  </a>`;
}

function linhaHistorico(m, h) {
  return `<a class="linha" href="${linkLer(m.id, h.cap, h.pagina)}">
    ${m.capa ? `<img src="${urlImagem(m.capa)}" alt="" loading="lazy">` : ""}
    <div class="meio">
      <div class="titulo">${esc(m.titulo)}</div>
      <div class="sub">${esc(h.cap)} · página <span class="num">${h.pagina + 1}/${h.total}</span></div>
      <div class="barra"><i style="width:${Math.round((100 * (h.pagina + 1)) / h.total)}%"></i></div>
    </div>
    <span class="quando">${haQuanto(h.quando)}</span>
  </a>`;
}

function comHistorico(mangas) {
  const hist = historico.todos();
  return mangas
    .filter((m) => hist[m.id])
    .map((m) => ({ m, h: hist[m.id] }))
    .sort((a, b) => b.h.quando - a.h.quando);
}

const filtrar = (mangas, busca) =>
  mangas.filter((m) => `${m.titulo} ${m.titulo_original}`.toLowerCase().includes(busca.toLowerCase()));

export async function telaInicio(busca) {
  const todas = filtrar(await api.mangas(), busca);
  if (!todas.length) {
    return busca
      ? `<p class="vazio">Nada encontrado para “${esc(busca)}”.</p>`
      : `<p class="vazio">Nenhum mangá em capitulos_baixados ainda.</p>`;
  }
  const continuar = comHistorico(todas).slice(0, 4);
  const mangas = aplicarFiltros(todas);
  return `
    ${continuar.length ? `<h2 class="secao">Continuar lendo</h2>
      <div class="linhas">${continuar.map(({ m, h }) => linhaHistorico(m, h)).join("")}</div>` : ""}
    <h2 class="secao">Todos os mangás</h2>
    ${htmlFiltros(todas)}
    ${mangas.length ? `<div class="grade">${mangas.map(cartao).join("")}</div>`
      : `<p class="vazio">Nenhum mangá com esses filtros.</p>`}`;
}

export async function telaBiblioteca(busca) {
  const ids = new Set(biblioteca.ids());
  const mangas = filtrar(await api.mangas(), busca).filter((m) => ids.has(m.id));
  return `<h2 class="secao">Biblioteca</h2>` + (mangas.length
    ? `<div class="grade">${mangas.map(cartao).join("")}</div>`
    : `<p class="vazio">Sua biblioteca está vazia. Na página de um mangá, clique em “Adicionar à biblioteca”.</p>`);
}

const dataCurta = (iso) => (iso ? new Date(iso).toLocaleDateString("pt-BR") : "");

// Uma linha por mangá: a leitura mais recente no MangaDex e quantos capítulos ao todo.
function linhasMangaDex(itens, mangas, busca) {
  const locais = new Map(mangas.filter((m) => m.mangadex_id).map((m) => [m.mangadex_id, m.id]));
  const porManga = new Map();
  for (const h of itens) {
    const chave = h.manga_id || h.capitulo_id;
    const atual = porManga.get(chave);
    porManga.set(chave, atual ? { ...atual, total: atual.total + 1 } : { ...h, total: 1 });
  }
  return [...porManga.values()]
    .filter((h) => (h.manga_titulo || "").toLowerCase().includes(busca.toLowerCase()))
    .map((h) => {
      const local = locais.get(h.manga_id);
      const link = local ? linkObra(local) : `https://mangadex.org/title/${esc(h.manga_id)}`;
      return `<a class="linha" href="${link}" ${local ? "" : 'target="_blank" rel="noopener"'}>
        ${h.capa_url ? `<img src="${esc(h.capa_url)}" alt="" loading="lazy">` : ""}
        <div class="meio">
          <div class="titulo">${esc(h.manga_titulo || "Mangá removido do MangaDex")}</div>
          <div class="sub">Último: Cap ${esc(h.numero || "?")}${h.titulo_cap ? ` · ${esc(h.titulo_cap)}` : ""}
            · <span class="num">${h.total}</span> cap(s) lidos${local ? " · <span style=\"color:var(--verde)\">baixado</span>" : ""}</div>
        </div>
        <span class="quando">${dataCurta(h.lido_em)}</span>
      </a>`;
    }).join("");
}

export async function telaHistorico(busca) {
  const mangas = await api.mangas();
  const itens = comHistorico(filtrar(mangas, busca));
  const md = await api.historicoMangaDex(true).catch((erro) => ({ itens: [], erro: erro.message }));
  const linhasMd = linhasMangaDex(md.itens, mangas, busca);
  return `<h2 class="secao">Lido aqui</h2>` + (itens.length
    ? `<div class="linhas">${itens.map(({ m, h }) => linhaHistorico(m, h)).join("")}</div>`
    : `<p class="vazio">Você ainda não leu nenhum capítulo no app.</p>`)
    + `<h2 class="secao">Lido no MangaDex <span class="num" style="color:var(--apagado);font-size:13px">cópia salva no seu computador</span></h2>`
    + (md.erro ? `<p class="vazio">${esc(md.erro)}</p>` : "")
    + (linhasMd ? `<div class="linhas">${linhasMd}</div>`
      : `<p class="vazio">Nada ainda. Conecte a conta em “Seguidos no MangaDex” e o histórico é salvo aqui.</p>`);
}

function seloCap(c) {
  if (c.traduzidas === c.total && c.total) return `<span class="selo pronto">Traduzido</span>`;
  if (c.traduzidas) return `<span class="selo parcial">Traduzindo <span class="num">${c.traduzidas}/${c.total}</span></span>`;
  return `<span class="selo nada">Só original</span>`;
}

function linhaCap(m, c, lido, h) {
  const aqui = h && h.cap === c.nome;
  return `<div class="cap ${lido ? "lido" : ""}">
    <button class="olho" data-lido="${esc(c.nome)}" title="${lido ? "Marcar como não lido" : "Marcar como lido"}"
      aria-label="${lido ? "Marcar como não lido" : "Marcar como lido"}">${lido ? "✔" : "○"}</button>
    <a class="nome" href="${linkLer(m.id, c.nome, aqui ? h.pagina : 0)}">${esc(c.nome)}${aqui ? `<span class="onde">parou na pág. ${h.pagina + 1}</span>` : ""}</a>
    ${seloCap(c)}
    <span class="paginas num">${c.total} págs</span>
  </div>`;
}

export async function telaManga(id) {
  const m = await api.manga(id);
  const h = historico.de(m.id);
  const lidosAqui = lidos.de(m.id);
  const primeiro = m.capitulos.find((c) => c.total);
  const naBib = biblioteca.tem(m.id);
  const botaoLer = h
    ? `<a class="botao primario" href="${linkLer(m.id, h.cap, h.pagina)}">Continuar · ${esc(h.cap)}</a>`
    : primeiro ? `<a class="botao primario" href="${linkLer(m.id, primeiro.nome)}">Começar a ler</a>` : "";
  return `
    <section class="obra" aria-labelledby="titulo-obra">
      <div class="fundo-capa" style="background-image:url('${m.capa ? urlImagem(m.capa) : ""}')"></div>
      <div class="obra-topo">
        <div class="capa">${capa(m)}</div>
        <div>
          <h1 id="titulo-obra">${esc(m.titulo)}</h1>
          ${m.titulo_original ? `<div class="original">${esc(m.titulo_original)}</div>` : ""}
          ${m.autor ? `<div class="autor">${esc(m.autor)}</div>` : ""}
        </div>
      </div>
      <div class="tags">
        ${m.status ? `<span class="tag status">${esc(m.status)}</span>` : ""}
        ${m.tags.map((t) => `<span class="tag">${esc(t)}</span>`).join("")}
      </div>
      <div class="acoes">
        ${botaoLer}
        <button class="botao contorno ${naBib ? "ligado" : ""}" id="alternar-bib">
          ${naBib ? "✔ Na biblioteca" : "+ Adicionar à biblioteca"}</button>
      </div>
      ${m.descricao ? `<p class="descricao">${esc(m.descricao)}</p>` : ""}
    </section>
    <h2 class="secao">Capítulos <span class="num" style="color:var(--apagado);font-size:14px">${m.capitulos.length}</span></h2>
    <div class="capitulos">
      ${m.capitulos.map((c) => linhaCap(m, c, lidosAqui.has(c.nome), h)).join("")}
    </div>
    ${await htmlRecomendacoes(m)}`;
}

// Cliques da página do mangá (biblioteca e marcar como lido) sem recarregar dados.
export function ligarManga(raiz, id, redesenhar) {
  raiz.querySelector("#alternar-bib")?.addEventListener("click", () => {
    biblioteca.alternar(id);
    redesenhar();
  });
  raiz.querySelectorAll("[data-lido]").forEach((b) => b.addEventListener("click", (e) => {
    lidos.alternar(id, b.dataset.lido);
    redesenhar();
  }));
}
