// Início: escolhe um site, vê o que saiu por último ou busca pelo nome, e baixa a obra.
import { gruposSeguidos } from "./aparencia.js";
import { api, esc } from "./dados.js";
import { debounce } from "./debounce.js";
import { esqueletoGrade } from "./esqueleto.js";
import { filtrosAtuais, ligarFiltro, quantosFiltros } from "./filtro.js";

let hostAtual = "";
let termo = "";
let pagina = 1;
const ESPERA_BUSCA_MS = 600;   // maior que a do topo: cada busca consulta um site na internet
const LETRAS_MINIMO = 3;
let pedido = 0;   // só o pedido mais recente desenha o resultado

export async function telaHosts() {
  const hosts = await api.hosts();
  if (!hosts.some((h) => h.codigo === hostAtual)) hostAtual = hosts[0]?.codigo || "";
  const meus = gruposSeguidos();   // os grupos que você segue vêm primeiro
  const ordenados = [...hosts].sort((a, b) => meus.includes(b.codigo) - meus.includes(a.codigo));
  const opcoes = ordenados.map((h) =>
    `<button type="button" class="${h.codigo === hostAtual ? "ligado" : ""}" data-host="${esc(h.codigo)}">${esc(h.nome)}</button>`)
    .join("");
  const nome = hosts.find((h) => h.codigo === hostAtual)?.nome || "";
  return `<div class="titulo-tela"><h2 class="secao">Início</h2>
      <div class="menu-host">
        <h2 class="secao"><button type="button" id="abrir-hosts" aria-expanded="false" aria-controls="lista-hosts">Host</button></h2>
        <div class="lista-host" id="lista-hosts">${opcoes}</div>
      </div></div>
    <form class="busca-host" id="form-host" role="search">
      <input class="campo" id="busca-host" type="search" value="${esc(termo)}" autocomplete="off"
        placeholder="Buscar no ${esc(nome)}…" aria-label="Buscar no ${esc(nome)}">
      <button type="submit" class="botao primario">Buscar</button>
      <button type="button" class="botao contorno" id="abrir-filtro" aria-expanded="false"
        aria-controls="painel-filtro">${rotuloFiltro()}</button>
    </form>
    <div class="painel-filtro" id="painel-filtro" hidden></div>
    <div id="resultado-host" aria-live="polite"></div>`;
}

const rotuloFiltro = () => `Filtro${quantosFiltros() ? ` (${quantosFiltros()})` : ""}`;
const filtrosDoHost = () => (hostAtual === "mangadex" ? filtrosAtuais() : {});

export function acao(obra, botao = "primario mini") {
  if (obra.local) return `<a class="botao contorno mini" href="#/manga/${encodeURIComponent(obra.local)}">Abrir</a>`;
  if (obra.na_fila) return `<a class="selo parcial" href="#/downloads">Na fila…</a>`;
  return `<button class="botao ${botao}" data-obra="${esc(obra.id)}">Baixar</button>`;
}

export const imagemDoHost = (obra) => (obra.capa
  ? `<img src="${esc(obra.capa)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : "");

// Baixada abre a página local; as outras, a página montada com o que o site informa.
export const linkDaObra = (host, obra) => (obra.local
  ? `#/manga/${encodeURIComponent(obra.local)}`
  : `#/obra/${encodeURIComponent(host)}/${encodeURIComponent(obra.id)}`);

export function cartao(obra, host = hostAtual) {
  return `<div class="cartao">
    <a class="cartao-link" href="${linkDaObra(host, obra)}">
      <div class="capa">${imagemDoHost(obra)}</div>
      <div class="titulo">${esc(obra.titulo)}</div>
      ${obra.tipo ? `<div class="sub">${esc(obra.tipo)}</div>` : ""}
    </a>
    <div class="acao-cartao">${acao(obra)}</div>
  </div>`;
}

function resultado(dados) {
  const corpo = dados.erro ? `<p class="vazio">${esc(dados.erro)}</p>`
    : dados.obras.length ? `<div class="grade">${dados.obras.map((o) => cartao(o)).join("")}</div>`
      : `<p class="vazio">Nada encontrado${termo ? ` para “${esc(termo)}”` : ""}.</p>`;
  const paginas = `<div class="paginas-host">
      <button class="botao contorno mini" data-passo="-1" ${pagina <= 1 ? "disabled" : ""}>← Anterior</button>
      <span class="sub">Página ${pagina}</span>
      <button class="botao contorno mini" data-passo="1" ${dados.obras.length ? "" : "disabled"}>Próxima →</button>
    </div>`;
  return corpo + paginas;
}

async function carregar(alvo) {
  const meu = ++pedido;
  alvo.innerHTML = esqueletoGrade();
  let dados;
  try {
    dados = await api.catalogo(hostAtual, pagina, termo, filtrosDoHost());
  } catch (erro) {
    console.error(erro);
    dados = { obras: [], erro: "O Tobi Manga's não respondeu. Ele ainda está aberto?" };
  }
  if (meu === pedido && alvo.isConnected) alvo.innerHTML = resultado(dados);
}

export async function baixar(botao, host) {
  botao.disabled = true;
  botao.textContent = "Iniciando…";
  try {
    const r = await api.baixarDoHost(host, botao.dataset.obra);
    const aviso = document.createElement(r.ok ? "a" : "span");
    aviso.className = r.ok ? "selo parcial" : "selo nada";
    aviso.textContent = r.mensagem;
    if (r.ok) aviso.href = `#/downloads/${encodeURIComponent(r.id)}`;
    botao.replaceWith(aviso);
  } catch (erro) {
    console.error(erro);
    botao.disabled = false;
    botao.textContent = "Tentar de novo";
  }
}

export function ligarHosts(raiz) {
  const alvo = raiz.querySelector("#resultado-host");
  const campo = raiz.querySelector("#busca-host");
  const buscarNoSite = () => {
    termo = campo.value.trim();
    pagina = 1;
    carregar(alvo);
  };
  const aoDigitar = debounce(() => {
    const novo = campo.value.trim();
    if (!campo.isConnected || novo === termo) return;
    if (!novo || novo.length >= LETRAS_MINIMO) buscarNoSite();
  }, ESPERA_BUSCA_MS);
  campo.addEventListener("input", aoDigitar);
  const menu = raiz.querySelector(".menu-host");
  const botaoMenu = raiz.querySelector("#abrir-hosts");
  const abrirMenu = (aberto) => {
    menu.classList.toggle("aberto", aberto);
    botaoMenu.setAttribute("aria-expanded", String(aberto));
  };
  botaoMenu.addEventListener("click", () => abrirMenu(!menu.classList.contains("aberto")));
  // clicar fora (ou sair com Tab) tira o foco do menu: fecha
  menu.addEventListener("focusout", (evento) => {
    if (!menu.contains(evento.relatedTarget)) abrirMenu(false);
  });
  menu.addEventListener("keydown", (evento) => {
    if (evento.key !== "Escape") return;
    abrirMenu(false);
    botaoMenu.focus();
  });
  raiz.querySelectorAll("[data-host]").forEach((b) => b.addEventListener("click", () => {
    hostAtual = b.dataset.host;
    pagina = 1;
    raiz.querySelectorAll("[data-host]").forEach((o) => o.classList.toggle("ligado", o === b));
    campo.placeholder = `Buscar no ${b.textContent}…`;
    campo.setAttribute("aria-label", `Buscar no ${b.textContent}`);
    abrirMenu(false);
    painel.hidden = true;
    botaoFiltro.setAttribute("aria-expanded", "false");
    carregar(alvo);
  }));
  const painel = raiz.querySelector("#painel-filtro");
  const botaoFiltro = raiz.querySelector("#abrir-filtro");
  const aplicar = () => {
    painel.hidden = true;
    botaoFiltro.setAttribute("aria-expanded", "false");
    botaoFiltro.textContent = rotuloFiltro();
    pagina = 1;
    carregar(alvo);
  };
  botaoFiltro.addEventListener("click", () => {
    painel.hidden = !painel.hidden;
    botaoFiltro.setAttribute("aria-expanded", String(!painel.hidden));
    if (painel.hidden) return;
    if (hostAtual !== "mangadex") {   // os filtros são os da busca avançada do MangaDex
      raiz.querySelector('[data-host="mangadex"]')?.click();
      painel.hidden = false;
      botaoFiltro.setAttribute("aria-expanded", "true");
    }
    ligarFiltro(painel, aplicar);
  });
  raiz.querySelector("#form-host").addEventListener("submit", (evento) => {
    evento.preventDefault();
    aoDigitar.cancelar();   // Enter busca na hora
    buscarNoSite();
  });
  alvo.addEventListener("click", (evento) => {
    const passo = evento.target.closest("[data-passo]");
    if (passo) {
      pagina += Number(passo.dataset.passo);
      carregar(alvo);
      return;
    }
    const obra = evento.target.closest("[data-obra]");
    if (obra) baixar(obra, hostAtual);
  });
  carregar(alvo);
}
