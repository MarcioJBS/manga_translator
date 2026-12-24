// Telas fora do leitor: Início, Biblioteca, Histórico e a página de cada mangá.
import { api, biblioteca, esc, haQuanto, historico, lidos, urlCapa } from "./dados.js";
import { esqueletoGrade, esqueletoLinhas } from "./esqueleto.js";
import { aplicarFiltros, htmlFiltros, htmlRecomendacoes } from "./extras.js";

const linkLer = (id, cap, pagina = 0) =>
  `#/ler/${encodeURIComponent(id)}/${encodeURIComponent(cap)}/${pagina + 1}`;
const linkObra = (id) => `#/manga/${encodeURIComponent(id)}`;

function capa(m) {
  return m.capa ? `<img src="${urlCapa(m.capa)}" alt="" loading="lazy">` : "";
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
    ${m.capa ? `<img src="${urlCapa(m.capa)}" alt="" loading="lazy">` : ""}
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

function historicoMangaDexHtml(md, mangas, busca) {
  const linhasMd = linhasMangaDex(md.itens, mangas, busca);
  return (md.erro ? `<p class="vazio">${esc(md.erro)}</p>` : "")
    + (linhasMd ? `<div class="linhas">${linhasMd}</div>`
      : `<p class="vazio">Nada ainda. Conecte a conta em “Seguidos no MangaDex” e o histórico é salvo aqui.</p>`);
}

let ultimoHistoricoMd = "";   // redesenhar (ao buscar) não pisca a parte do MangaDex

// O que é local aparece na hora; a parte do MangaDex (que sincroniza pela internet) chega depois.
export async function telaHistorico(busca) {
  const mangas = await api.mangas();
  const itens = comHistorico(filtrar(mangas, busca));
  const html = `<h2 class="secao">Lido aqui</h2>` + (itens.length
    ? `<div class="linhas">${itens.map(({ m, h }) => linhaHistorico(m, h)).join("")}</div>`
    : `<p class="vazio">Você ainda não leu nenhum capítulo no app.</p>`)
    + `<h2 class="secao">Lido no MangaDex <span class="num" style="color:var(--apagado);font-size:13px">cópia salva no seu computador</span></h2>`
    + `<div id="historico-md">${ultimoHistoricoMd || esqueletoLinhas(3)}</div>`;
  const completar = async (raiz) => {
    const alvo = raiz.querySelector("#historico-md");
    try {
      const md = await api.historicoMangaDex(true).catch((erro) => ({ itens: [], erro: erro.message }));
      ultimoHistoricoMd = historicoMangaDexHtml(md, mangas, busca);
      alvo.innerHTML = ultimoHistoricoMd;
    } catch (erro) {
      console.error(erro);
      alvo.innerHTML = `<p class="vazio">Não deu para mostrar o histórico do MangaDex.</p>`;
    }
  };
  return { html, completar };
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

const faltaTraduzir = (c) => !c.solta && c.total > c.traduzidas;

function janelaTraduzir(faltam) {
  if (!faltam.length) return "";
  return `<dialog id="janela-traduzir">
    <form method="dialog" id="form-traduzir">
      <h3>Traduzir com o Gemini</h3>
      <p class="campo-rotulo">Escolha os capítulos. A tradução gasta a cota das suas chaves.</p>
      <label class="opcao"><input type="checkbox" id="marcar-todos"> <b>Marcar todos (${faltam.length})</b></label>
      <div class="lista-escolha">${faltam.map((c) => `<label class="opcao">
        <input type="checkbox" name="cap" value="${esc(c.nome)}">
        ${esc(c.nome)} <span class="num">${c.total - c.traduzidas} págs</span></label>`).join("")}</div>
      <p class="aviso-janela" id="aviso-traduzir" role="alert"></p>
      <div class="acoes-janela">
        <button type="button" class="botao contorno" id="cancelar-traduzir">Cancelar</button>
        <button type="submit" class="botao primario" id="enviar-traduzir">Traduzir</button>
      </div>
    </form>
  </dialog>`;
}

function ligarTraduzir(raiz, id) {
  const janela = raiz.querySelector("#janela-traduzir");
  if (!janela) return;
  const aviso = raiz.querySelector("#aviso-traduzir");
  const enviar = raiz.querySelector("#enviar-traduzir");
  const caixas = [...janela.querySelectorAll("input[name=cap]")];
  raiz.querySelector("#abrir-traduzir").addEventListener("click", () => {
    raiz.querySelector("#form-traduzir").reset();
    aviso.textContent = "";
    janela.showModal();
  });
  raiz.querySelector("#cancelar-traduzir").addEventListener("click", () => janela.close());
  raiz.querySelector("#marcar-todos").addEventListener("change", (e) =>
    caixas.forEach((c) => { c.checked = e.target.checked; }));
  raiz.querySelector("#form-traduzir").addEventListener("submit", async (evento) => {
    evento.preventDefault();
    enviar.disabled = true;
    try {
      const resposta = await api.traduzir(id, caixas.filter((c) => c.checked).map((c) => c.value));
      if (resposta.ok) {
        janela.close();
        location.hash = `#/downloads/${encodeURIComponent(resposta.id)}`;
      } else {
        aviso.textContent = resposta.mensagem;
      }
    } catch (erro) {
      console.error(erro);
      aviso.textContent = "O Tobi Manga's não respondeu. Ele ainda está aberto?";
    } finally {
      enviar.disabled = false;
    }
  });
}

const parecidosVistos = new Map();   // redesenhar a página não pisca os Parecidos

async function completarParecidos(raiz, id) {
  const alvo = raiz.querySelector("#parecidos");
  if (!alvo) return;
  try {
    const html = await htmlRecomendacoes(await api.manga(id));
    parecidosVistos.set(id, html);
    alvo.innerHTML = html;
  } catch (erro) {
    console.error(erro);
    alvo.innerHTML = "";
  }
}

export async function telaManga(id) {
  const m = await api.manga(id);
  const h = historico.de(m.id);
  const lidosAqui = lidos.de(m.id);
  const primeiro = m.capitulos.find((c) => c.total);
  const naBib = biblioteca.tem(m.id);
  const faltam = m.capitulos.filter(faltaTraduzir);
  const botaoLer = h
    ? `<a class="botao primario" href="${linkLer(m.id, h.cap, h.pagina)}">Continuar · ${esc(h.cap)}</a>`
    : primeiro ? `<a class="botao primario" href="${linkLer(m.id, primeiro.nome)}">Começar a ler</a>` : "";
  return `
    <section class="obra" aria-labelledby="titulo-obra">
      <div class="fundo-capa" style="background-image:url('${m.capa ? urlCapa(m.capa) : ""}')"></div>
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
        ${faltam.length ? `<button class="botao contorno" id="abrir-traduzir">Traduzir</button>` : ""}
      </div>
      ${m.descricao ? `<p class="descricao">${esc(m.descricao)}</p>` : ""}
    </section>
    <h2 class="secao">Capítulos <span class="num" style="color:var(--apagado);font-size:14px">${m.capitulos.length}</span></h2>
    <div class="capitulos">
      ${m.capitulos.map((c) => linhaCap(m, c, lidosAqui.has(c.nome), h)).join("")}
    </div>
    ${janelaTraduzir(faltam)}
    ${m.tags.length
      ? `<div id="parecidos">${parecidosVistos.get(m.id)
          ?? `<h2 class="secao">Parecidos</h2>${esqueletoGrade(6)}`}</div>`
      : ""}`;
}

// Cliques da página do mangá (biblioteca e marcar como lido) sem recarregar dados.
export function ligarManga(raiz, id, redesenhar) {
  ligarTraduzir(raiz, id);
  completarParecidos(raiz, id);
  raiz.querySelector("#alternar-bib")?.addEventListener("click", () => {
    biblioteca.alternar(id);
    redesenhar();
  });
  raiz.querySelectorAll("[data-lido]").forEach((b) => b.addEventListener("click", (e) => {
    lidos.alternar(id, b.dataset.lido);
    redesenhar();
  }));
}
