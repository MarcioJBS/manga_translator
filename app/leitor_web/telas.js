// Telas fora do leitor: Biblioteca, Histórico e a página de cada mangá.
import { avisar, confirmar } from "./dialogo.js";
import { api, esc, haQuanto, historico, lidos, urlCapa } from "./dados.js";
import { esqueletoGrade, esqueletoLinhas } from "./esqueleto.js";
import { filtrarPor, htmlFiltros, htmlRecomendacoes, parametrosFiltros, temFiltro } from "./extras.js";
import { htmlPaginas, ligarPaginas, paginaAtual, POR_PAGINA } from "./paginas.js";
import { abrirMenuLista, listas } from "./listas.js";
import { ehSite, linkSite, sitesVisiveis } from "./sites.js";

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
  return `<div class="cartao">
    <a class="cartao-link" href="${linkObra(m.id)}">
      <div class="capa">${capa(m)}</div>
      <div class="titulo">${esc(m.titulo)}</div>
    </a>
    <div class="sub-linha">
      <div class="sub"><span class="num">${caps}/${m.capitulos.length}</span> caps traduzidos</div>
      <button type="button" class="pontos" data-menu="${esc(m.id)}" aria-haspopup="dialog" aria-expanded="false"
        title="Adicionar a uma lista" aria-label="Adicionar ${esc(m.titulo)} a uma lista">•••</button>
    </div>
    <div class="barra" title="${p.pct}% das páginas traduzidas"><i style="width:${p.pct}%"></i></div>
  </div>`;
}

// Obra de site guardada numa lista: abre a página dela no site.
function cartaoSite(s) {
  return `<div class="cartao">
    <a class="cartao-link" href="${linkSite(s.id)}">
      <div class="capa">${s.capa ? `<img src="${esc(s.capa)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : ""}</div>
      <div class="titulo">${esc(s.titulo)}</div>
    </a>
    <div class="sub-linha">
      <div class="sub">No ${esc(s.host)}</div>
      <button type="button" class="pontos" data-menu="${esc(s.id)}" aria-haspopup="dialog" aria-expanded="false"
        title="Adicionar a uma lista" aria-label="Adicionar ${esc(s.titulo)} a uma lista">•••</button>
    </div>
  </div>`;
}

async function ocultar(botao, aoOcultar) {
  const titulo = botao.closest(".cartao").querySelector(".titulo").textContent;
  const sim = await confirmar({
    titulo: `Ocultar “${titulo}”?`,
    mensagem: "Para mostrar de novo, clique 5 vezes em TOBI MANGA'S.",
    botao: "Ocultar",
  });
  if (!sim) return;
  try {
    await api.ocultar(botao.dataset.menu, true);
  } catch (erro) {
    console.error(erro);
    avisar("Não deu para ocultar. O Tobi Manga's ainda está aberto?");
    return;
  }
  await aoOcultar();
}

export function ligarCartoes(raiz, aoMudar, aoOcultar) {
  raiz.querySelectorAll("[data-menu]").forEach((b) =>
    b.addEventListener("click", () => abrirMenuLista(b, b.dataset.menu, aoMudar,
      ehSite(b.dataset.menu) ? undefined : () => ocultar(b, aoOcultar))));   // ocultar é da pasta baixada
}

function linhaHistorico(m, h) {
  const site = ehSite(m.id);   // lido direto do site: volta para a página da obra
  const imagem = !m.capa ? "" : `<img src="${site ? esc(m.capa) : urlCapa(m.capa)}" alt="" loading="lazy"
    referrerpolicy="no-referrer">`;
  return `<a class="linha" href="${site ? linkSite(m.id) : linkLer(m.id, h.cap, h.pagina)}">
    ${imagem}
    <div class="meio">
      <div class="titulo">${esc(m.titulo)}</div>
      <div class="sub">${esc(h.cap)} · página <span class="num">${h.pagina + 1}/${h.total}</span></div>
      <div class="barra"><i style="width:${Math.round((100 * (h.pagina + 1)) / h.total)}%"></i></div>
    </div>
    <span class="quando">${haQuanto(h.quando)}</span>
  </a>`;
}

const LOTE_DE_IDS = 100;   // o máximo de itens que o servidor devolve de uma vez

// Os mangás lidos no app, do mais recente ao mais antigo. Pede em lotes para não deixar nenhum de fora.
async function comHistorico(busca) {
  const hist = historico.todos();
  const ids = Object.keys(hist).filter((id) => !ehSite(id));
  const lotes = Array.from({ length: Math.ceil(ids.length / LOTE_DE_IDS) },
    (_, i) => ids.slice(i * LOTE_DE_IDS, (i + 1) * LOTE_DE_IDS));
  const [sites, ...respostas] = await Promise.all([sitesVisiveis(Object.keys(hist), busca), ...lotes.map((id) =>
    api.paginaMangas({ pagina: 1, por_pagina: LOTE_DE_IDS, busca, id }))]);
  return [...respostas.flatMap((r) => r.itens), ...sites]
    .map((m) => ({ m, h: hist[m.id] })).sort((a, b) => b.h.quando - a.h.quando);
}

let listaNaTela = "todos";   // qual aba da Biblioteca está aberta

// A aba "Todos": o que está no computador, com o "Continuar lendo" e a busca avançada.
async function abaTodos(busca) {
  const filtros = parametrosFiltros();
  const pagina = paginaAtual("biblioteca", JSON.stringify([busca, filtros]));
  const [dados, recentes] = await Promise.all([
    api.paginaMangas({ pagina, por_pagina: POR_PAGINA, busca, ...filtros }),
    comHistorico(busca),
  ]);
  if (!dados.encontrados) {
    return { corpo: busca
      ? `<p class="vazio">Nada encontrado para “${esc(busca)}”.</p>`
      : `<p class="vazio">Nenhum mangá em capitulos_baixados ainda. Baixe um pelo Início.</p>` };
  }
  // com filtro a tela é um resultado de busca: o "Continuar lendo" (que não é filtrado) sai
  const continuar = dados.pagina === 1 && !temFiltro() ? recentes.slice(0, 4) : [];
  return {
    antes: continuar.length ? `<h2 class="secao">Continuar lendo</h2>
      <div class="linhas">${continuar.map(({ m, h }) => linhaHistorico(m, h)).join("")}</div>` : "",
    corpo: `${htmlFiltros(dados)}
      ${dados.itens.length ? `<div class="grade">${dados.itens.map(cartao).join("")}</div>`
        : `<p class="vazio">Nenhum mangá com esses filtros.</p>`}
      ${htmlPaginas("biblioteca", dados)}`,
  };
}

async function abaLista(lista, busca) {
  const ids = lista.mangas.filter((id) => !ehSite(id));   // sem ids o servidor devolveria todos: nem pergunta
  const [dados, sites] = await Promise.all([ids.length
    ? api.paginaMangas({ pagina: paginaAtual("biblioteca", JSON.stringify([busca, lista.id])),
      por_pagina: POR_PAGINA, busca, id: ids })
    : { itens: [], paginas: 1 }, sitesVisiveis(lista.mangas, busca)]);
  const cartoes = [...((dados.pagina ?? 1) === 1 ? sites.map(cartaoSite) : []), ...dados.itens.map(cartao)];
  if (cartoes.length) {
    return { corpo: `<div class="grade">${cartoes.join("")}</div>${htmlPaginas("biblioteca", dados)}` };
  }
  return { corpo: `<p class="vazio">${busca && lista.mangas.length ? `Nada encontrado para “${esc(busca)}”.`
    : "Nenhum mangá nesta lista. Use os três pontos embaixo da capa."}</p>` };
}

export async function telaBiblioteca(busca) {
  const grupos = [{ id: "todos", nome: "Todos" }, ...listas.todas()];
  const atual = grupos.find((g) => g.id === listaNaTela) ?? grupos[0];
  listaNaTela = atual.id;
  const { antes = "", corpo } = atual.id === "todos" ? await abaTodos(busca) : await abaLista(atual, busca);
  const chips = grupos.map((g) => `<button class="chip ${g.id === atual.id ? "ligado" : ""}"
    data-aba-lista="${esc(g.id)}">${esc(g.nome)}</button>`).join("");
  return `${antes}
    <div class="titulo-tela"><h2 class="secao">Biblioteca</h2>
      ${atual.propria ? `<button class="botao contorno mini" id="excluir-lista">Excluir lista</button>` : ""}</div>
    <div class="chips">${chips}</div>${corpo}`;
}

export function ligarBiblioteca(raiz, redesenhar, aoOcultar) {
  ligarCartoes(raiz, redesenhar, aoOcultar);
  raiz.querySelectorAll("[data-aba-lista]").forEach((b) => b.addEventListener("click", () => {
    listaNaTela = b.dataset.abaLista;
    redesenhar();
  }));
  raiz.querySelector("#excluir-lista")?.addEventListener("click", async () => {
    const lista = listaNaTela;
    const sim = await confirmar({
      titulo: "Excluir esta lista?",
      mensagem: "Os mangás continuam no computador.",
      botao: "Excluir",
    });
    if (!sim) return;
    listas.excluir(lista);
    redesenhar();
  });
}

const dataCurta = (iso) => (iso ? new Date(iso).toLocaleDateString("pt-BR") : "");

// Uma linha por mangá: a leitura mais recente no MangaDex e quantos capítulos ao todo.
function linhasMangaDex(itens) {
  const porManga = new Map();
  for (const h of itens) {
    const chave = h.manga_id || h.capitulo_id;
    const atual = porManga.get(chave);
    porManga.set(chave, atual ? { ...atual, total: atual.total + 1 } : { ...h, total: 1 });
  }
  return [...porManga.values()]
    .map((h) => {
      const { local } = h;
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

function historicoMangaDexHtml(md) {
  const linhasMd = linhasMangaDex(md.itens);
  return (md.sincronizando ? `<p class="sub-tela" role="status">Sincronizando em segundo plano…</p>` : "")
    + (md.erro ? `<p class="vazio">${esc(md.erro)}</p>` : "")
    + (linhasMd ? `<div class="linhas">${linhasMd}</div>${htmlPaginas("historico", md)}`
      : `<p class="vazio">Nada ainda. Conecte a conta em “Seguidos no MangaDex” e o histórico é salvo aqui.</p>`);
}

const CONSULTA_MS = 2000;     // enquanto sincroniza na fila, relê o resultado
let ultimoHistoricoMd = "";   // redesenhar (ao buscar) não pisca a parte do MangaDex

// O que é local aparece na hora; a parte do MangaDex (que sincroniza pela internet) chega depois.
export async function telaHistorico(busca) {
  const pedirMangaDex = (sincronizar) => api.historicoMangaDex(sincronizar,
    { pagina: paginaAtual("historico", busca), por_pagina: POR_PAGINA, busca })
    .catch((erro) => ({ itens: [], paginas: 1, erro: erro.message }));
  let adiantado = pedirMangaDex(true);   // sai junto com o histórico local
  const itens = await comHistorico(busca);
  const html = `<h2 class="secao">Lido aqui</h2>` + (itens.length
    ? `<div class="linhas">${itens.map(({ m, h }) => linhaHistorico(m, h)).join("")}</div>`
    : `<p class="vazio">Você ainda não leu nenhum capítulo no app.</p>`)
    + `<h2 class="secao">Lido no MangaDex <span class="num" style="color:var(--apagado);font-size:13px">cópia salva no seu computador</span></h2>`
    + `<div id="historico-md">${ultimoHistoricoMd || esqueletoLinhas(3)}</div>`;
  let vez = 0;   // cliques seguidos nas páginas: só o último desenha
  const completar = async (raiz, sincronizar = true) => {
    const alvo = raiz.querySelector("#historico-md");
    const meu = ++vez;
    ligarPaginas(alvo, () => completar(raiz, false));   // os botões da cópia guardada já respondem
    try {
      const pedido = adiantado || pedirMangaDex(sincronizar);
      adiantado = null;
      const md = await pedido;
      if (meu !== vez) return;
      ultimoHistoricoMd = historicoMangaDexHtml(md);
      alvo.innerHTML = ultimoHistoricoMd;
      ligarPaginas(alvo, () => completar(raiz, false));
      if (md.sincronizando) {
        setTimeout(() => { if (alvo.isConnected && meu === vez) completar(raiz, false); }, CONSULTA_MS);
      }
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

// Depois de ocultar um mangá, o que foi guardado para não piscar ainda o mostraria.
export function esquecerTelas() {
  ultimoHistoricoMd = "";
  parecidosVistos.clear();
}

async function completarParecidos(raiz, id) {
  const alvo = raiz.querySelector("#parecidos");
  if (!alvo) return;
  try {
    const html = await htmlRecomendacoes(await api.manga(id))
      || `<p class="vazio">Nada parecido por aqui ainda.</p>`;
    parecidosVistos.set(id, html);
    alvo.innerHTML = html;
  } catch (erro) {
    console.error(erro);
    alvo.innerHTML = "";
  }
}

let maisNovosPrimeiro = true;                  // ordem da lista de capítulos
let abaDaObra = { id: "", aba: "capitulos" };  // redesenhar a página não volta para "Capítulos"

const autoresDe = (m) => String(m.autor || "").split(",").map((a) => a.trim()).filter(Boolean);

// Um gênero, autor ou status que leva à Biblioteca filtrada por ele.
function botaoFiltro(tipo, valor, classe = "tag", rotulo = valor) {
  return `<button type="button" class="${classe}" data-filtrar="${tipo}" data-valor="${esc(valor)}"
    title="Ver os mangás da Biblioteca: ${esc(valor)}">${esc(rotulo)}</button>`;
}

function fichaDaObra(m) {
  const bloco = (titulo, itens) => (itens.length ? `<h3>${titulo}</h3><div class="tags">${itens.join("")}</div>` : "");
  return bloco("Autor", autoresDe(m).map((a) => botaoFiltro("autor", a)))
    + bloco("Gêneros", m.tags.map((t) => botaoFiltro("tag", t)))
    + bloco("Status", m.status ? [botaoFiltro("status", m.status)] : [])
    + bloco("Ano", [m.ano].filter(Boolean).map((a) => `<span class="tag">${esc(a)}</span>`));
}

export async function telaManga(id) {
  const m = await api.manga(id);
  const h = historico.de(m.id);
  const lidosAqui = lidos.de(m.id);
  const primeiro = m.capitulos.find((c) => c.total);
  const favorito = listas.tem("favoritos", m.id);
  const faltam = m.capitulos.filter(faltaTraduzir);
  const aba = abaDaObra.id === m.id && m.tags.length ? abaDaObra.aba : "capitulos";
  const caps = maisNovosPrimeiro ? [...m.capitulos].reverse() : m.capitulos;
  const tudoLido = m.capitulos.length > 0 && m.capitulos.every((c) => lidosAqui.has(c.nome));
  const ficha = fichaDaObra(m);
  const botaoLer = h
    ? `<a class="botao primario" href="${linkLer(m.id, h.cap, h.pagina)}">▷ Continuar · ${esc(h.cap)}</a>`
    : primeiro ? `<a class="botao primario" href="${linkLer(m.id, primeiro.nome)}">▷ Começar a ler</a>` : "";
  const botaoAba = (nome, rotulo) => `<button role="tab" data-aba="${nome}" aria-selected="${aba === nome}"
    class="${aba === nome ? "ligado" : ""}">${rotulo}</button>`;
  return `
    <section class="obra" aria-labelledby="titulo-obra">
      <div class="fundo-capa" style="background-image:url('${m.capa ? urlCapa(m.capa) : ""}')"></div>
      <div class="obra-topo">
        <div class="capa">${capa(m)}</div>
        <div class="obra-dados">
          <h1 id="titulo-obra">${esc(m.titulo)}</h1>
          ${m.titulo_original ? `<div class="original">${esc(m.titulo_original)}</div>` : ""}
          ${m.autor ? `<div class="autor">${autoresDe(m).map((a) => botaoFiltro("autor", a, "link-autor")).join(", ")}</div>` : ""}
          <div class="acoes">
            ${botaoLer}
            <button class="botao contorno quadrado ${favorito ? "ligado" : ""}" id="favoritar"
              aria-pressed="${favorito}" title="${favorito ? "Tirar dos favoritos" : "Favoritar"}"
              aria-label="Favoritar">${favorito ? "★" : "☆"}</button>
            <button class="botao contorno" id="abrir-listas" aria-haspopup="dialog" aria-expanded="false">
              ☰ Adicionar à lista</button>
            ${faltam.length ? `<button class="botao contorno" id="abrir-traduzir">Traduzir</button>` : ""}
          </div>
          <div class="tags">
            ${m.tags.map((t) => botaoFiltro("tag", t)).join("")}
            ${m.status ? botaoFiltro("status", m.status, "tag status", `● ${[m.ano, m.status].filter(Boolean).join(" · ")}`)
              : m.ano ? `<span class="tag status">● ${esc(m.ano)}</span>` : ""}
          </div>
        </div>
      </div>
      ${m.descricao ? `<p class="descricao">${esc(m.descricao)}</p>` : ""}
    </section>
    <div class="abas" role="tablist">
      ${botaoAba("capitulos", `Capítulos <span class="num">${m.capitulos.length}</span>`)}
      ${m.tags.length ? botaoAba("parecidos", "Parecidos") : ""}
    </div>
    <div class="obra-corpo ${ficha ? "" : "sem-ficha"}" data-painel="capitulos" ${aba === "capitulos" ? "" : "hidden"}>
      ${ficha ? `<aside class="ficha">${ficha}</aside>` : ""}
      <div>
        <div class="barra-caps">
          <button class="botao contorno mini" id="ordem-caps">
            ${maisNovosPrimeiro ? "↓ Mais novos primeiro" : "↑ Mais antigos primeiro"}</button>
          <button class="botao contorno mini" id="marcar-tudo" data-lido-tudo="${tudoLido ? "" : "1"}">
            ${tudoLido ? "Desmarcar todos" : "✔✔ Marcar todos como lidos"}</button>
        </div>
        <div class="capitulos">
          ${caps.map((c) => linhaCap(m, c, lidosAqui.has(c.nome), h)).join("")}
        </div>
      </div>
    </div>
    ${m.tags.length
      ? `<div id="parecidos" data-painel="parecidos" ${aba === "parecidos" ? "" : "hidden"}>${
        parecidosVistos.get(m.id) ?? esqueletoGrade(6)}</div>`
      : ""}
    ${janelaTraduzir(faltam)}`;
}

// Cliques da página do mangá (listas, ordem e lidos) sem recarregar dados.
export function ligarManga(raiz, id, redesenhar) {
  ligarTraduzir(raiz, id);
  completarParecidos(raiz, id);
  const clicar = (seletor, acao) => raiz.querySelector(seletor)?.addEventListener("click", acao);
  clicar("#favoritar", () => {
    listas.alternar("favoritos", id);
    redesenhar();
  });
  clicar("#abrir-listas", (e) => abrirMenuLista(e.currentTarget, id, redesenhar));
  clicar("#ordem-caps", () => {
    maisNovosPrimeiro = !maisNovosPrimeiro;
    redesenhar();
  });
  clicar("#marcar-tudo", async (e) => {
    const marcar = Boolean(e.currentTarget.dataset.lidoTudo);
    // não há como desfazer: quem tinha lido só uma parte perderia a marcação
    const sim = await confirmar({
      titulo: marcar ? "Marcar todos os capítulos como lidos?" : "Desmarcar todos os capítulos?",
      mensagem: "Isso não pode ser desfeito.",
      botao: marcar ? "Marcar todos" : "Desmarcar todos",
    });
    if (!sim) return;
    const m = await api.manga(id);
    lidos.definir(id, m.capitulos.map((c) => c.nome), marcar);
    redesenhar();
  });
  raiz.querySelectorAll("[data-filtrar]").forEach((b) => b.addEventListener("click", () => {
    filtrarPor(b.dataset.filtrar, b.dataset.valor);
    listaNaTela = "todos";
    document.getElementById("busca").value = "";   // um texto esquecido esconderia resultados
    location.hash = "#/biblioteca";
  }));
  raiz.querySelectorAll("[data-aba]").forEach((b) => b.addEventListener("click", () => {
    abaDaObra = { id, aba: b.dataset.aba };
    redesenhar();
  }));
  raiz.querySelectorAll("[data-lido]").forEach((b) => b.addEventListener("click", () => {
    lidos.alternar(id, b.dataset.lido);
    redesenhar();
  }));
}
