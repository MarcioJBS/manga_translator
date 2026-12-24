// O leitor: página única ou cascata, português/original, painel lateral com capítulos.
import { ajustes, api, esc, historico, urlPagina } from "./dados.js";

const PRE_CARREGAR = 2;
const ROTULOS = {
  modo: [["pagina", "Página única"], ["cascata", "Cascata"]],
  direcao: [["ltr", "Esq → Dir"], ["rtl", "Dir → Esq"]],
  ajuste: [["largura", "Largura"], ["altura", "Altura"], ["original", "Original"]],
  idioma: [["pt", "Português"], ["original", "Original"]],
};

let estado = null;          // { m, ci, pagina, cfg }
let observador = null;
const raiz = () => document.getElementById("leitor");

const capAtual = () => estado.m.capitulos[estado.ci];
const linkObra = () => `#/manga/${encodeURIComponent(estado.m.id)}`;

function atualizarEndereco() {
  const { m, pagina } = estado;
  const hash = `#/ler/${encodeURIComponent(m.id)}/${encodeURIComponent(capAtual().nome)}/${pagina + 1}`;
  history.replaceState(null, "", hash);
  historico.marcar(m.id, capAtual().nome, pagina, capAtual().total);
}

function img(p, i) {
  const { m, cfg } = estado;
  return `<img src="${urlPagina(m.id, capAtual().nome, p, cfg.idioma)}" data-i="${i}"
    alt="Página ${i + 1}" ${cfg.modo === "cascata" && i > 3 ? 'loading="lazy"' : ""}>`;
}

function htmlPaginas() {
  const { cfg, pagina } = estado;
  const paginas = capAtual().paginas;
  if (!paginas.length) return `<p class="vazio">Este capítulo não tem páginas.</p>`;
  if (cfg.modo === "cascata") return paginas.map(img).join("");
  const p = paginas[pagina];
  const aviso = cfg.idioma === "pt" && !p.traduzida
    ? `<div class="aviso-pagina">Página ainda não traduzida · mostrando o original</div>` : "";
  return aviso + img(p, pagina);
}

function opcoes(campo) {
  return `<div class="opcoes" role="group">${ROTULOS[campo].map(([v, r]) =>
    `<button data-campo="${campo}" data-valor="${v}" class="${estado.cfg[campo] === v ? "ligado" : ""}">${r}</button>`,
  ).join("")}</div>`;
}

function htmlPainel() {
  const { m, ci, pagina } = estado;
  const cap = capAtual();
  const caps = m.capitulos.map((c, i) =>
    `<option value="${i}" ${i === ci ? "selected" : ""}>${esc(c.nome)}${c.traduzidas < c.total ? ` (${c.traduzidas}/${c.total})` : ""}</option>`).join("");
  const pags = cap.paginas.map((p, i) =>
    `<option value="${i}" ${i === pagina ? "selected" : ""}>Página ${i + 1}${p.traduzida ? "" : " · original"}</option>`).join("");
  return `
    <div><a class="volta" href="${linkObra()}">← ${esc(m.titulo)}</a></div>
    <div class="grupo"><span>Capítulo</span>
      <div class="navega">
        <button data-acao="cap-ant" aria-label="Capítulo anterior" ${ci === 0 ? "disabled" : ""}>‹</button>
        <select id="sel-cap" aria-label="Escolher capítulo">${caps}</select>
        <button data-acao="cap-prox" aria-label="Próximo capítulo" ${ci === m.capitulos.length - 1 ? "disabled" : ""}>›</button>
      </div></div>
    <div class="grupo"><span>Página</span>
      <div class="navega">
        <button data-acao="ant" aria-label="Página anterior">‹</button>
        <select id="sel-pag" aria-label="Escolher página">${pags}</select>
        <button data-acao="prox" aria-label="Próxima página">›</button>
      </div></div>
    <div class="grupo"><span>Idioma <small>(T)</small></span>${opcoes("idioma")}</div>
    <div class="grupo"><span>Modo de leitura</span>${opcoes("modo")}</div>
    <div class="grupo"><span>Direção</span>${opcoes("direcao")}</div>
    <div class="grupo"><span>Ajuste da página</span>${opcoes("ajuste")}</div>
    <p class="dica">← → ou A D mudam de página · clique nas bordas da página · M esconde este painel · F tela cheia · Esc volta</p>`;
}

function htmlProgresso() {
  const { pagina } = estado;
  return capAtual().paginas.map((p, i) =>
    `<button data-ir="${i}" title="Página ${i + 1}" aria-label="Ir para a página ${i + 1}"
      class="${i === pagina ? "atual" : i < pagina ? "feita" : !p.traduzida ? "falta" : ""}"></button>`).join("");
}

function desenhar(rolarPara = true) {
  const { m, cfg, pagina } = estado;
  const cap = capAtual();
  const el = raiz();
  el.classList.toggle("sem-painel", !cfg.painel);
  el.innerHTML = `
    <div class="palco" id="palco">
      <div class="leitor-topo">
        <a href="${linkObra()}" aria-label="Voltar">←</a>
        <span class="titulo">${esc(m.titulo)}<small>${esc(cap.nome)} · pág. <span class="num" id="num-pag">${pagina + 1}/${cap.total}</span></small></span>
        <span class="espaco"></span>
        <button data-acao="idioma">${cfg.idioma === "pt" ? "PT" : "Original"}</button>
        <button data-acao="painel">${cfg.painel ? "Esconder painel" : "Painel"}</button>
      </div>
      ${cfg.modo === "pagina" ? `<div class="zona esq" data-acao="esq"></div><div class="zona dir" data-acao="dir"></div>` : ""}
      <div class="paginas-leitor ajuste-${cfg.ajuste} ${cfg.modo === "cascata" ? "cascata" : ""}" id="paginas">${htmlPaginas()}</div>
      <nav class="progresso" aria-label="Páginas do capítulo">${htmlProgresso()}</nav>
    </div>
    <aside class="painel" aria-label="Opções de leitura">${htmlPainel()}</aside>`;
  if (cfg.modo === "cascata") {
    vigiarCascata();
    if (rolarPara) el.querySelector(`img[data-i="${pagina}"]`)?.scrollIntoView();
  } else {
    document.getElementById("palco").scrollTop = 0;
    preCarregar();
  }
  atualizarEndereco();
}

function preCarregar() {
  const { m, cfg, pagina } = estado;
  capAtual().paginas.slice(pagina + 1, pagina + 1 + PRE_CARREGAR).forEach((p) => {
    new Image().src = urlPagina(m.id, capAtual().nome, p, cfg.idioma);
  });
}

// Na cascata, a página "atual" é a que ocupa o meio da tela.
function vigiarCascata() {
  observador?.disconnect();
  observador = new IntersectionObserver((itens) => {
    const vis = itens.find((i) => i.isIntersecting);
    if (!vis) return;
    estado = { ...estado, pagina: Number(vis.target.dataset.i) };
    const cap = capAtual();
    document.getElementById("num-pag").textContent = `${estado.pagina + 1}/${cap.total}`;
    document.querySelector(".progresso").innerHTML = htmlProgresso();
    const sel = document.getElementById("sel-pag");
    if (sel) sel.value = String(estado.pagina);
    atualizarEndereco();
  }, { root: document.getElementById("palco"), rootMargin: "-50% 0px -50% 0px" });
  raiz().querySelectorAll("#paginas img").forEach((i) => observador.observe(i));
}

function irCap(ci, pagina = 0) {
  if (ci < 0 || ci >= estado.m.capitulos.length) return;
  const total = estado.m.capitulos[ci].total;
  estado = { ...estado, ci, pagina: pagina < 0 ? Math.max(0, total - 1) : Math.min(pagina, Math.max(0, total - 1)) };
  desenhar();
}

function irPagina(p) {
  const total = capAtual().total;
  if (p >= total) return irCap(estado.ci + 1, 0);
  if (p < 0) return irCap(estado.ci - 1, -1);
  estado = { ...estado, pagina: p };
  desenhar();
}

const avancar = () => irPagina(estado.pagina + 1);
const voltar = () => irPagina(estado.pagina - 1);

function mudar(campo, valor) {
  estado = { ...estado, cfg: ajustes.mudar(campo, valor) };
  desenhar();
}

function aoClicar(e) {
  const alvo = e.target.closest("[data-acao],[data-campo],[data-ir]");
  if (!alvo) return;
  if (alvo.dataset.campo) return mudar(alvo.dataset.campo, alvo.dataset.valor);
  if (alvo.dataset.ir) return irPagina(Number(alvo.dataset.ir));
  const rtl = estado.cfg.direcao === "rtl";
  const acoes = {
    "cap-ant": () => irCap(estado.ci - 1),
    "cap-prox": () => irCap(estado.ci + 1),
    ant: voltar,
    prox: avancar,
    esq: rtl ? avancar : voltar,
    dir: rtl ? voltar : avancar,
    idioma: () => mudar("idioma", estado.cfg.idioma === "pt" ? "original" : "pt"),
    painel: () => mudar("painel", !estado.cfg.painel),
  };
  acoes[alvo.dataset.acao]?.();
}

function aoMudarSelect(e) {
  if (e.target.id === "sel-cap") irCap(Number(e.target.value));
  if (e.target.id === "sel-pag") irPagina(Number(e.target.value));
}

function aoTeclar(e) {
  if (!estado || raiz().hidden || e.target.matches("input, select")) return;
  const rtl = estado.cfg.direcao === "rtl";
  const cascata = estado.cfg.modo === "cascata";
  const tecla = e.key.toLowerCase();
  if ((tecla === "arrowright" || tecla === "d") && !cascata) return rtl ? voltar() : avancar();
  if ((tecla === "arrowleft" || tecla === "a") && !cascata) return rtl ? avancar() : voltar();
  if (tecla === "t") return mudar("idioma", estado.cfg.idioma === "pt" ? "original" : "pt");
  if (tecla === "m") return mudar("painel", !estado.cfg.painel);
  if (tecla === "f") {
    return document.fullscreenElement ? document.exitFullscreen() : raiz().requestFullscreen?.();
  }
  if (tecla === "escape" && !document.fullscreenElement) location.hash = linkObra();
}

let ligado = false;
function ligarEventos() {
  if (ligado) return;
  ligado = true;
  raiz().addEventListener("click", aoClicar);
  raiz().addEventListener("change", aoMudarSelect);
  document.addEventListener("keydown", aoTeclar);
}

export async function abrirLeitor(mangaId, nomeCap, numPagina, aindaAtual = () => true) {
  const m = await api.manga(mangaId);
  if (!aindaAtual()) return;   // você já saiu: não abre o leitor por cima da outra tela
  const ci = Math.max(0, m.capitulos.findIndex((c) => c.nome === nomeCap));
  const total = m.capitulos[ci]?.total || 0;
  const pagina = Math.min(Math.max(0, (numPagina || 1) - 1), Math.max(0, total - 1));
  estado = { m, ci, pagina, cfg: ajustes.ler() };
  ligarEventos();
  raiz().hidden = false;
  document.body.style.overflow = "hidden";
  desenhar();
  raiz().querySelector(".palco")?.focus();
}

export function fecharLeitor() {
  observador?.disconnect();
  observador = null;
  estado = null;
  const el = raiz();
  el.hidden = true;
  el.innerHTML = "";
  document.body.style.overflow = "";
}
