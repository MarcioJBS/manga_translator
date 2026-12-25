// O leitor: página única ou cascata, português/original, painel lateral com capítulos.
import { ajustes, api, esc, historico, urlPagina } from "./dados.js";
import { guardarSite, idSite } from "./sites.js";

const PRE_CARREGAR = 2;
const TOPO_VISIVEL_MS = 3000;   // depois disso a barra de cima sai da frente da página
const FAIXA_DO_TOPO = 70;       // levar o ponteiro até aqui traz a barra de volta
const ROTULOS = {
  modo: [["pagina", "Página única"], ["cascata", "Cascata"]],
  ajuste: [["largura", "Largura"], ["altura", "Altura"], ["original", "Original"]],
  idioma: [["pt", "Português"], ["original", "Original"]],
};

let estado = null;          // { m, ci, pagina, cfg }
let observador = null;
const raiz = () => document.getElementById("leitor");

const capAtual = () => estado.m.capitulos[estado.ci];
const linkObra = () => estado.fonte.linkObra;

function atualizarEndereco() {
  const { m, fonte, ci, pagina } = estado;
  history.replaceState(null, "", fonte.endereco(ci, capAtual(), pagina));
  if (capAtual().total) historico.marcar(m.id, capAtual().nome, pagina, capAtual().total);
}

function img(p, i) {
  const { fonte, ci, cfg } = estado;
  return `<img src="${fonte.url(ci, capAtual(), p, cfg.idioma)}" data-i="${i}"
    alt="Página ${i + 1}" ${cfg.modo === "cascata" && i > 3 ? 'loading="lazy"' : ""}>`;
}

function htmlPaginas() {
  const { cfg, pagina } = estado;
  const paginas = capAtual().paginas;
  if (!paginas.length) return `<p class="vazio">${esc(capAtual().erro || "Este capítulo não tem páginas.")}</p>`;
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
    ${estado.fonte.idiomas ? `<div class="grupo"><span>Idioma <small>(T)</small></span>${opcoes("idioma")}</div>` : ""}
    <div class="grupo"><span>Modo de leitura</span>${opcoes("modo")}</div>
    <div class="grupo"><span>Ajuste da página</span>${opcoes("ajuste")}</div>
    <p class="dica">← → ou A D mudam de página · clique na página avança, na borda esquerda volta · M esconde este painel · F tela cheia · Esc volta</p>`;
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
        ${estado.fonte.idiomas ? `<button data-acao="idioma">${cfg.idioma === "pt" ? "PT" : "Original"}</button>` : ""}
        <button data-acao="painel">${cfg.painel ? "Esconder painel" : "Painel"}</button>
      </div>
      ${cfg.modo === "pagina" ? `<div class="zona esq" data-acao="esq"></div><div class="zona dir" data-acao="dir"></div>` : ""}
      <div class="paginas-leitor ajuste-${cfg.ajuste} ${cfg.modo === "cascata" ? "cascata" : ""} ${
        estado.fonte.idiomas ? "" : "do-site"}" id="paginas">${htmlPaginas()}</div>
      <nav class="progresso" aria-label="Páginas do capítulo">${htmlProgresso()}</nav>
    </div>
    <aside class="painel" aria-label="Opções de leitura">${htmlPainel()}</aside>`;
  // imagem do site demora: até chegar, ela ocupa lugar para a cascata não saltar de página
  el.querySelectorAll("#paginas img").forEach((i) =>
    i.addEventListener("load", () => i.classList.add("pronta"), { once: true }));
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
  const { fonte, ci, cfg, pagina } = estado;
  capAtual().paginas.slice(pagina + 1, pagina + 1 + PRE_CARREGAR).forEach((p) => {
    new Image().src = fonte.url(ci, capAtual(), p, cfg.idioma);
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

const limitar = (pagina, total) =>
  (pagina < 0 ? Math.max(0, total - 1) : Math.min(pagina, Math.max(0, total - 1)));

let pedidoCap = 0;   // trocas seguidas de capítulo: só a última desenha

// Troca o capítulo depois de ter as páginas dele (no site, elas são buscadas na hora).
async function irCap(ci, pagina = 0) {
  if (ci < 0 || ci >= estado.m.capitulos.length) return;
  const meu = ++pedidoCap;
  const { fonte } = estado;
  const cap = await fonte.carregar(estado.m.capitulos[ci], ci);
  if (meu !== pedidoCap || estado?.fonte !== fonte) return;   // você trocou de novo ou saiu do leitor
  const capitulos = estado.m.capitulos.map((c, i) => (i === ci ? cap : c));
  estado = { ...estado, m: { ...estado.m, capitulos }, ci, pagina: limitar(pagina, cap.total) };
  desenhar();
}

function irPagina(p) {
  const total = capAtual().total;
  if (p >= total) return irCap(estado.ci + 1, 0);
  if (p < 0) return irCap(estado.ci - 1, -1);
  estado = { ...estado, pagina: p };
  desenhar();
}

// Na cascata, avançar é rolar até a página seguinte.
function avancar() {
  if (estado.cfg.modo !== "cascata") return irPagina(estado.pagina + 1);
  const proxima = raiz().querySelector(`#paginas img[data-i="${estado.pagina + 1}"]`);
  return proxima ? proxima.scrollIntoView({ behavior: "smooth" }) : irCap(estado.ci + 1);
}
const voltar = () => irPagina(estado.pagina - 1);

function mudar(campo, valor) {
  estado = { ...estado, cfg: ajustes.mudar(campo, valor) };
  desenhar();
}

function aoClicar(e) {
  const alvo = e.target.closest("[data-acao],[data-campo],[data-ir]");
  if (!alvo) return e.target.matches("#paginas img") ? avancar() : undefined;
  if (alvo.dataset.campo) return mudar(alvo.dataset.campo, alvo.dataset.valor);
  if (alvo.dataset.ir) return irPagina(Number(alvo.dataset.ir));
  const acoes = {
    "cap-ant": () => irCap(estado.ci - 1),
    "cap-prox": () => irCap(estado.ci + 1),
    ant: voltar,
    prox: avancar,
    esq: voltar,
    dir: avancar,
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
  const cascata = estado.cfg.modo === "cascata";
  const tecla = e.key.toLowerCase();
  if ((tecla === "arrowright" || tecla === "d") && !cascata) return avancar();
  if ((tecla === "arrowleft" || tecla === "a") && !cascata) return voltar();
  if (tecla === "t" && estado.fonte.idiomas) return mudar("idioma", estado.cfg.idioma === "pt" ? "original" : "pt");
  if (tecla === "m") return mudar("painel", !estado.cfg.painel);
  if (tecla === "f") {
    return document.fullscreenElement ? document.exitFullscreen() : raiz().requestFullscreen?.();
  }
  if (tecla === "escape" && !document.fullscreenElement) location.hash = linkObra();
}

// A classe fica no próprio leitor, que não é redesenhado: virar a página não traz a barra de volta.
let relogioTopo = 0;
function mostrarTopo() {
  raiz().classList.remove("topo-oculto");
  clearTimeout(relogioTopo);
  relogioTopo = setTimeout(() => {
    if (raiz().querySelector(".leitor-topo:hover")) return mostrarTopo();   // ainda em uso
    raiz().classList.add("topo-oculto");
  }, TOPO_VISIVEL_MS);
}
const aoApontar = (e) => { if (estado && e.clientY < FAIXA_DO_TOPO) mostrarTopo(); };

let ligado = false;
function ligarEventos() {
  if (ligado) return;
  ligado = true;
  raiz().addEventListener("click", aoClicar);
  raiz().addEventListener("change", aoMudarSelect);
  raiz().addEventListener("pointermove", aoApontar);
  raiz().addEventListener("pointerdown", aoApontar);
  document.addEventListener("keydown", aoTeclar);
}

function abrir(fonte, m, ci, numPagina) {
  const pagina = limitar(Math.max(0, (numPagina || 1) - 1), m.capitulos[ci]?.total || 0);
  const cfg = ajustes.ler();
  estado = { fonte, m, ci, pagina, cfg: fonte.idiomas ? cfg : { ...cfg, idioma: "original" } };
  ligarEventos();
  raiz().hidden = false;
  document.body.style.overflow = "hidden";
  desenhar();
  mostrarTopo();
  raiz().querySelector(".palco")?.focus();
}

// Capítulos do computador: as páginas já vêm com o mangá.
export async function abrirLeitor(mangaId, nomeCap, numPagina, aindaAtual = () => true) {
  const m = await api.manga(mangaId);
  if (!aindaAtual()) return;   // você já saiu: não abre o leitor por cima da outra tela
  const obra = encodeURIComponent(m.id);
  const fonte = {
    idiomas: true,
    linkObra: `#/manga/${obra}`,
    endereco: (ci, cap, pagina) => `#/ler/${obra}/${encodeURIComponent(cap.nome)}/${pagina + 1}`,
    url: (ci, cap, p, idioma) => urlPagina(m.id, cap.nome, p, idioma),
    carregar: async (cap) => cap,
  };
  abrir(fonte, m, Math.max(0, m.capitulos.findIndex((c) => c.nome === nomeCap)), numPagina);
}

// Capítulos lidos direto do site, sem baixar: mesmo leitor, só no idioma do site.
export async function abrirLeitorSite(host, obraId, indiceCap, numPagina, aindaAtual = () => true) {
  const dados = await api.capituloOnline(host, obraId, indiceCap);
  if (!aindaAtual()) return;
  if (dados.erro) throw new Error(dados.erro);
  const id = idSite(host, obraId);
  const obra = `${encodeURIComponent(host)}/${encodeURIComponent(obraId)}`;
  const comPaginas = (cap, quantas) => ({ ...cap, total: quantas, traduzidas: quantas, erro: "",
    paginas: Array.from({ length: quantas }, (_, n) => ({ n, traduzida: true })) });
  const vazios = dados.capitulos.map((nome) => ({ nome, total: 0, traduzidas: 0, paginas: [] }));
  const capitulos = vazios.map((c, i) => (i === indiceCap ? comPaginas(c, dados.paginas) : c));
  const fonte = {
    idiomas: false,
    linkObra: `#/obra/${obra}`,
    endereco: (ci, cap, pagina) => `#/online/${obra}/${ci}/${pagina + 1}`,
    url: (ci, cap, p) => `/img-online/${encodeURIComponent(host)}?id=${encodeURIComponent(obraId)}&cap=${ci}&n=${p.n}`,
    async carregar(cap, ci) {
      if (cap.total) return cap;
      try {
        const r = await api.capituloOnline(host, obraId, ci);
        return r.erro ? { ...cap, erro: r.erro } : comPaginas(cap, r.paginas);
      } catch (erro) {
        console.error(erro);
        return { ...cap, erro: "O Tobi Manga's não respondeu. Ele ainda está aberto?" };
      }
    },
  };
  // o histórico e os favoritos precisam do título e da capa para mostrar a obra depois
  const info = await api.obraDoHost(host, obraId);
  if (!aindaAtual()) return;
  if (!info.erro) guardarSite(id, info);
  abrir(fonte, { id, titulo: dados.titulo, capitulos }, indiceCap, numPagina);
}

export function fecharLeitor() {
  observador?.disconnect();
  observador = null;
  estado = null;
  clearTimeout(relogioTopo);
  const el = raiz();
  el.hidden = true;
  el.innerHTML = "";
  document.body.style.overflow = "";
}
