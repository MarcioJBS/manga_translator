// Busca avançada (filtros da Biblioteca), recomendações por tags e conquistas de leitura.
import { api, esc, historico, lidos, urlCapa } from "./dados.js";

// ---------- busca avançada ----------
const filtros = { tags: new Set(), status: "", traducao: "", autor: "" };
const semFiltros = () => ({ tags: new Set(), status: "", traducao: "", autor: "" });

const TRADUCAO = [["", "Qualquer"], ["completa", "Tradução completa"], ["alguma", "Com capítulos traduzidos"]];

export function parametrosFiltros() {   // o servidor filtra; aqui só se diz o que foi escolhido
  return { tag: [...filtros.tags].sort(), status_obra: filtros.status, traducao: filtros.traducao,
           autor: filtros.autor };
}

export const temFiltro = () => Boolean(filtros.tags.size || filtros.status || filtros.traducao || filtros.autor);

// Clique num gênero, autor ou status da página do mangá: a busca começa só com ele.
export function filtrarPor(tipo, valor) {
  Object.assign(filtros, semFiltros());
  if (tipo === "tag") filtros.tags.add(valor);
  if (tipo === "status") filtros.status = valor;
  if (tipo === "autor") filtros.autor = valor;
}

export function htmlFiltros({ tags, status }) {
  const chip = (tipo, valor, rotulo, ligado) =>
    `<button class="chip ${ligado ? "ligado" : ""}" data-filtro="${tipo}" data-valor="${esc(valor)}">${esc(rotulo)}</button>`;
  const ativos = filtros.tags.size + [filtros.status, filtros.traducao, filtros.autor].filter(Boolean).length;
  return `<details class="filtros" ${ativos ? "open" : ""}>
    <summary>Busca avançada${ativos ? ` <span class="num">· ${ativos} filtro(s)</span>` : ""}</summary>
    ${filtros.autor ? `<div class="grupo-filtro"><span>Autor</span><div class="chips">
      ${chip("autor", "", `${filtros.autor} ✕`, true)}</div></div>` : ""}
    ${tags.length ? `<div class="grupo-filtro"><span>Tags</span><div class="chips">
      ${tags.map((t) => chip("tag", t, t, filtros.tags.has(t))).join("")}</div></div>` : ""}
    ${status.length ? `<div class="grupo-filtro"><span>Status da obra</span><div class="chips">
      ${chip("status", "", "Todos", !filtros.status)}${status.map((s) => chip("status", s, s, filtros.status === s)).join("")}</div></div>` : ""}
    <div class="grupo-filtro"><span>Tradução</span><div class="chips">
      ${TRADUCAO.map(([v, r]) => chip("traducao", v, r, filtros.traducao === v)).join("")}</div></div>
    ${ativos ? `<button class="botao contorno mini" data-filtro="limpar">Limpar filtros</button>` : ""}
  </details>`;
}

export function ligarFiltros(raiz, redesenhar) {
  raiz.querySelectorAll("[data-filtro]").forEach((b) => b.addEventListener("click", () => {
    const { filtro, valor } = b.dataset;
    if (filtro === "tag") filtros.tags.has(valor) ? filtros.tags.delete(valor) : filtros.tags.add(valor);
    if (filtro === "status") filtros.status = valor;
    if (filtro === "traducao") filtros.traducao = valor;
    if (filtro === "autor") filtros.autor = valor;
    if (filtro === "limpar") Object.assign(filtros, semFiltros());
    redesenhar();
  }));
}

// ---------- recomendações ----------
// Parecido = mais tags em comum (índice de Jaccard). Olha a biblioteca local e os seguidos salvos.
function parecenca(a, b) {
  const A = new Set(a), B = new Set(b);
  const comuns = [...A].filter((t) => B.has(t)).length;
  return comuns ? comuns / new Set([...A, ...B]).size : 0;
}

export async function htmlRecomendacoes(m) {
  if (!m.tags.length) return "";
  const [mangas, seguidos] = await Promise.all([
    api.mangas(),
    api.seguidos().then((d) => d.mangas).catch(() => []),
  ]);
  const locais = mangas.filter((o) => o.id !== m.id)
    .map((o) => ({ titulo: o.titulo, capa: o.capa ? urlCapa(o.capa) : "", tags: o.tags,
                   link: `#/manga/${encodeURIComponent(o.id)}`, onde: "Na sua pasta", mdId: o.mangadex_id }));
  const idsLocais = new Set(locais.map((o) => o.mdId).filter(Boolean).concat(m.mangadex_id || []));
  const remotos = seguidos.filter((s) => !idsLocais.has(s.mangadex_id))
    .map((s) => ({ titulo: s.titulo, capa: s.capa_url, tags: s.tags || [], onde: "Seguido no MangaDex",
                   link: `https://mangadex.org/title/${encodeURIComponent(s.mangadex_id)}`, externo: true }));
  const lista = [...locais, ...remotos]
    .map((o) => ({ ...o, nota: parecenca(m.tags, o.tags), comuns: o.tags.filter((t) => m.tags.includes(t)) }))
    .filter((o) => o.nota > 0).sort((a, b) => b.nota - a.nota).slice(0, 6);
  if (!lista.length) return "";
  return `<h2 class="secao">Parecidos</h2><div class="grade">${lista.map((o) => `
    <a class="cartao" href="${o.link}" ${o.externo ? 'target="_blank" rel="noopener"' : ""}>
      <div class="capa">${o.capa ? `<img src="${esc(o.capa)}" alt="" loading="lazy">` : ""}</div>
      <div class="titulo">${esc(o.titulo)}</div>
      <div class="sub">${esc(o.onde)} · <span class="num">${Math.round(o.nota * 100)}%</span> parecido</div>
      <div class="sub">${o.comuns.slice(0, 3).map(esc).join(", ")}</div>
    </a>`).join("")}</div>`;
}

// ---------- conquistas ----------
const PONTOS_CAP_APP = 10;      // capítulo lido no Tobi Manga's
const PONTOS_CAP_MD = 2;        // capítulo lido no MangaDex (cópia salva)
const nivelDe = (xp) => Math.floor(Math.sqrt(xp / 50)) + 1;
const xpDoNivel = (n) => 50 * (n - 1) ** 2;

async function estatisticas() {
  const [mangas, md] = await Promise.all([
    api.todosMangas(),   // ocultar um mangá não tira os pontos de quem o leu
    api.historicoMangaDex(false, { todos: 1 }).then((d) => d.itens).catch(() => []),
  ]);
  const porManga = mangas.map((m) => ({ m, lidos: lidos.de(m.id) }));
  const capsApp = porManga.reduce((s, x) => s + x.lidos.size, 0);
  const completos = porManga.filter(({ m, lidos: l }) =>
    m.capitulos.length && m.capitulos.every((c) => l.has(c.nome))).length;
  const tagsLidas = new Set(porManga.filter((x) => x.lidos.size).flatMap((x) => x.m.tags));
  const iniciados = Object.keys(historico.todos()).length;
  const mangasMd = new Set(md.map((h) => h.manga_id).filter(Boolean)).size;
  return { capsApp, completos, tags: tagsLidas.size, iniciados, naBiblioteca: mangas.length,
           capsMd: md.length, mangasMd, xp: capsApp * PONTOS_CAP_APP + md.length * PONTOS_CAP_MD };
}

const EMBLEMAS = [
  ["◆", "Primeiro capítulo", "Leia 1 capítulo no app", (e) => e.capsApp, 1],
  ["◆◆", "Leitor dedicado", "Leia 10 capítulos no app", (e) => e.capsApp, 10],
  ["✦", "Maratonista", "Leia 50 capítulos no app", (e) => e.capsApp, 50],
  ["✸", "Lenda", "Leia 200 capítulos no app", (e) => e.capsApp, 200],
  ["▣", "Fim da jornada", "Termine todos os capítulos de um mangá", (e) => e.completos, 1],
  ["▤", "Colecionador", "Tenha 3 mangás na biblioteca", (e) => e.naBiblioteca, 3],
  ["✧", "Explorador", "Leia mangás de 8 tags diferentes", (e) => e.tags, 8],
  ["☰", "Curioso", "Comece 5 mangás diferentes", (e) => e.iniciados, 5],
  ["★", "Veterano do MangaDex", "100 capítulos no histórico do MangaDex", (e) => e.capsMd, 100],
  ["✪", "Biblioteca viva", "Leia 20 mangás diferentes no MangaDex", (e) => e.mangasMd, 20],
];

export async function telaConquistas() {
  const e = await estatisticas();
  const nivel = nivelDe(e.xp);
  const base = xpDoNivel(nivel), prox = xpDoNivel(nivel + 1);
  const pct = Math.round((100 * (e.xp - base)) / (prox - base));
  const ganhos = EMBLEMAS.filter(([, , , valor, meta]) => valor(e) >= meta).length;
  return `
    <section class="nivel">
      <div class="nivel-num"><span>NÍVEL</span><strong class="num">${nivel}</strong></div>
      <div class="nivel-meio">
        <div class="nivel-xp"><span class="num">${e.xp}</span> pontos · faltam <span class="num">${prox - e.xp}</span> para o nível ${nivel + 1}</div>
        <div class="barra grossa"><i style="width:${pct}%"></i></div>
        <div class="nivel-conta">
          <span><b class="num">${e.capsApp}</b> caps no app</span>
          <span><b class="num">${e.capsMd}</b> caps no MangaDex</span>
          <span><b class="num">${e.completos}</b> mangás terminados</span>
          <span><b class="num">${ganhos}/${EMBLEMAS.length}</b> emblemas</span>
        </div>
      </div>
    </section>
    <h2 class="secao">Emblemas</h2>
    <div class="emblemas">${EMBLEMAS.map(([icone, nome, desc, valor, meta]) => {
      const v = Math.min(valor(e), meta), ok = v >= meta;
      return `<div class="emblema ${ok ? "ganho" : ""}">
        <div class="icone">${icone}</div>
        <div><div class="titulo">${esc(nome)}</div><div class="sub">${esc(desc)}</div>
        ${ok ? `<div class="sub ok">Conquistado</div>`
          : `<div class="barra"><i style="width:${Math.round((100 * v) / meta)}%"></i></div><div class="sub num">${v}/${meta}</div>`}</div>
      </div>`;
    }).join("")}</div>
    <p class="dica" style="margin-top:18px">Pontos: ${PONTOS_CAP_APP} por capítulo terminado no app, ${PONTOS_CAP_MD} por capítulo do histórico do MangaDex.</p>`;
}
