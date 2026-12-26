// Rotas pelo endereço (#/...): Início (hosts), Biblioteca, Histórico, mangá e leitor.
import "./aparencia.js";
import { ligarEntrar, ligarGrupos, ligarListas, ligarMenuUsuario, ligarPerfil, ligarSeguidos,
  telaEntrar, telaGrupos, telaListas, telaPerfil, telaSeguidos } from "./conta.js";
import { ligarConfig, telaConfig } from "./configuracoes.js";
import { api, esc } from "./dados.js";
import { abrirLeitor, abrirLeitorSite, fecharLeitor } from "./ler.js";
import { debounce } from "./debounce.js";
import { esqueletoTela } from "./esqueleto.js";
import { ligarPaginas } from "./paginas.js";
import { esquecerTelas, ligarBiblioteca, ligarManga, telaBiblioteca, telaHistorico, telaManga } from "./telas.js";
import { ligarMangaDex, telaMangaDex } from "./mangadex.js";
import { ligarFiltros, telaConquistas } from "./extras.js";
import { ligarDownload, ligarDownloads, telaDownload, telaDownloads } from "./downloads.js";
import { ligarHosts, telaHosts } from "./hosts.js";
import { ligarObraHost, telaObraHost } from "./obra_host.js";
import { ligarGenero, telaGenero } from "./genero.js";
import { acompanharNovidades, ligarNovidades, telaNovidades } from "./novidades.js";
import { contadorDeCliques, ligarOcultos, telaOcultos } from "./ocultos.js";

const conteudo = document.getElementById("conteudo");
const busca = document.getElementById("busca");

function rotaAtual() {
  const partes = location.hash.replace(/^#\/?/, "").split("/").map(decodeURIComponent);
  return { nome: partes[0] || "inicio", args: partes.slice(1) };
}

function marcarMenu(nome) {
  document.querySelectorAll(".lateral nav a").forEach((a) =>
    a.classList.toggle("ativo", a.dataset.rota === nome));
  document.body.classList.remove("menu-aberto");
}

const DA_CONTA = {
  entrar: [telaEntrar, ligarEntrar], perfil: [telaPerfil, ligarPerfil], seguidos: [telaSeguidos, ligarSeguidos],
  listas: [telaListas, ligarListas], grupos: [telaGrupos, ligarGrupos], config: [telaConfig, ligarConfig],
};
const ESPERA_BUSCA_MS = 300;
const SUGESTOES_MINIMO = 2;        // letras para começar a sugerir
const SUGESTOES_MAXIMO = 8;
const sugestoes = document.getElementById("sugestoes-busca");
let idPorTitulo = new Map();
const ATRASO_ESQUELETO_MS = 120;   // resposta mais rápida que isso não precisa de skeleton
let vez = 0;                       // só a navegação mais recente desenha na tela
let rotaDesenhada = null;          // redesenhar a mesma tela não volta para o skeleton
let relogioEsqueleto;

function mostrarEsqueleto(nome) {
  conteudo.innerHTML = esqueletoTela(nome);
  rotaDesenhada = null;
  window.scrollTo(0, 0);
}

async function mostrar() {
  const { nome, args } = rotaAtual();
  const rota = location.hash;
  const meu = ++vez;
  clearTimeout(relogioEsqueleto);
  conteudo.onclick = null;   // o ouvinte da página de site não vale para as outras telas
  const pintar = (html) => {
    if (meu !== vez) return false;
    clearTimeout(relogioEsqueleto);
    conteudo.innerHTML = html;
    rotaDesenhada = rota;
    return true;
  };
  try {
    if (nome === "ler") {
      await abrirLeitor(args[0], args[1], Number(args[2]), () => meu === vez);
      return;
    }
    if (nome === "online") {   // o mesmo leitor, com as páginas vindas do site
      await abrirLeitorSite(args[0], args[1], Number(args[2]), Number(args[3]), () => meu === vez);
      return;
    }
    fecharLeitor();
    const doSite = ["obra", "genero"].includes(nome);   // telas abertas a partir do Início
  marcarMenu(nome === "hosts" || doSite ? "inicio" : nome);
  document.getElementById("voltar").hidden = !doSite;
    const filtro = busca.value.trim();
    // o Início tem a própria busca (consulta o site); as telas da conta não buscam nada
    busca.hidden = ["inicio", "hosts", "obra", "genero", "entrar", "perfil", "listas", "grupos", "config"].includes(nome);
    if (rota !== rotaDesenhada) {
      relogioEsqueleto = setTimeout(() => mostrarEsqueleto(nome), ATRASO_ESQUELETO_MS);
    }
    if (nome === "manga") {
      const desenhar = async () => {
        if (pintar(await telaManga(args[0]))) ligarManga(conteudo, args[0], desenhar);
      };
      await desenhar();
    } else if (nome === "obra") {
      const desenhar = async () => {
        if (pintar(await telaObraHost(args[0], args[1]))) ligarObraHost(conteudo, args[0], args[1], desenhar);
      };
      await desenhar();
    } else if (nome === "genero") {
      if (pintar(await telaGenero(...args))) ligarGenero(conteudo, args[0]);
    } else if (nome === "biblioteca") {
      const desenhar = async () => {
        const aberto = conteudo.querySelector(".filtros")?.open;
        if (!pintar(await telaBiblioteca(filtro))) return;
        if (aberto) conteudo.querySelector(".filtros")?.setAttribute("open", "");
        ligarFiltros(conteudo, desenhar);
        ligarBiblioteca(conteudo, desenhar, aoOcultar);
        ligarPaginas(conteudo, mostrar);
      };
      const aoOcultar = async () => {
        esquecerTelas();
        limparSugestoes();
        await desenhar();
      };
      await desenhar();
    } else if (nome === "mangadex") {
      const desenhar = async (atualizar = false) => {
        if (atualizar) mostrarEsqueleto(nome);
        try {
          if (pintar(await telaMangaDex(filtro, atualizar))) {
            ligarMangaDex(conteudo, desenhar);
            ligarPaginas(conteudo, mostrar);
          }
        } catch (erro) {
          if (!atualizar) throw erro;
          console.error(erro);
          if (meu === vez) mostrar();   // tira o skeleton: relê a cópia salva ou mostra o erro
        }
      };
      await desenhar();
    } else if (nome === "downloads") {
      if (args[0]) {
        if (pintar(await telaDownload(args[0]))) ligarDownload(conteudo, args[0]);
      } else {
        if (pintar(await telaDownloads())) ligarDownloads(conteudo);
      }
    } else if (nome === "novidades") {
      const desenhar = async () => {
        if (pintar(await telaNovidades())) ligarNovidades(conteudo, desenhar);
      };
      await desenhar();
    } else if (nome === "ocultos") {
      const desenhar = async () => {
        if (pintar(await telaOcultos(filtro))) ligarOcultos(conteudo, aoOcultar);
      };
      const aoOcultar = async () => {
        esquecerTelas();
        limparSugestoes();   // uma sugestão antiga mostraria o título recém-ocultado
        await desenhar();
      };
      await desenhar();
    } else if (DA_CONTA[nome]) {
      const [tela, ligar] = DA_CONTA[nome];
      const desenhar = async () => {
        if (pintar(await tela(nome === "config" ? args[0] : filtro))) ligar(conteudo, desenhar);
      };
      await desenhar();
    } else if (nome === "conquistas") {
      pintar(await telaConquistas());
    } else if (nome === "historico") {
      const { html, completar } = await telaHistorico(filtro);
      if (pintar(html)) completar(conteudo);
    } else if (pintar(await telaHosts())) {   // o Início é o catálogo dos sites
      ligarHosts(conteudo);
    }
    if (meu === vez) window.scrollTo(0, 0);
  } catch (erro) {
    console.error(erro);
    if (meu !== vez) return;
    clearTimeout(relogioEsqueleto);
    rotaDesenhada = null;
    fecharLeitor();
    const caiu = erro instanceof TypeError;   // fetch sem resposta = servidor fechado
    conteudo.innerHTML = caiu
      ? `<p class="vazio">O Tobi Manga's parou de rodar no computador.<br>
          <small>Abra o <b>ler.bat</b> de novo. Esta tela volta sozinha quando ele voltar.</small></p>`
      : `<p class="vazio">Não deu para abrir isso.<br><small>${esc(erro.message)}</small></p>`;
    if (caiu) esperarServidor();
  }
}

let esperando = false;
function esperarServidor() {
  if (esperando) return;
  esperando = true;
  const tentar = async () => {
    try {
      await fetch("/api/mangas", { cache: "no-store" });
      esperando = false;
      mostrar();
    } catch {
      setTimeout(tentar, 3000);
    }
  };
  setTimeout(tentar, 3000);
}

function limparSugestoes() {
  idPorTitulo = new Map();
  sugestoes.replaceChildren();
}

async function sugerir(termo) {
  if (termo.length < SUGESTOES_MINIMO) return sugestoes.replaceChildren();
  try {
    const { itens } = await api.paginaMangas({ pagina: 1, por_pagina: SUGESTOES_MAXIMO, busca: termo });
    if (busca.value.trim() !== termo) return;   // você já digitou outra coisa
    idPorTitulo = new Map(itens.map((m) => [m.titulo, m.id]));
    // o navegador também procura no rótulo (o título original)
    sugestoes.replaceChildren(...itens.map((m) => new Option(m.titulo_original, m.titulo)));
  } catch (erro) {
    console.warn("Sem sugestões agora", erro);
  }
}

const aoDigitar = debounce(() => {
  sugerir(busca.value.trim());
  const { nome } = rotaAtual();
  if (nome === "manga" || nome === "ler") location.hash = "#/biblioteca";
  else mostrar();
}, ESPERA_BUSCA_MS);

function abrirSugestao() {
  const id = idPorTitulo.get(busca.value);
  if (!id) return false;
  aoDigitar.cancelar();
  busca.value = "";
  sugestoes.replaceChildren();
  busca.blur();
  location.hash = `#/manga/${encodeURIComponent(id)}`;
  return true;
}

busca.addEventListener("input", (evento) => {
  // escolher uma sugestão não é digitar: o navegador marca como substituição (ou não marca)
  const escolheu = !evento.inputType || evento.inputType === "insertReplacementText";
  if (!(escolheu && abrirSugestao())) aoDigitar();
});
busca.addEventListener("keydown", (evento) => {
  if (evento.key === "Enter") abrirSugestao();
});

// A aba escondida: 5 cliques seguidos no nome do app (ele não aparece no menu).
const cliqueSecreto = contadorDeCliques(5, 3000);
document.querySelectorAll(".marca").forEach((marca) => marca.addEventListener("click", (evento) => {
  if (cliqueSecreto(evento.timeStamp)) location.hash = "#/ocultos";
}));

// Menu lateral: no computador ele se esconde e fica assim; na tela estreita abre por cima.
const telaEstreita = window.matchMedia("(max-width: 820px)");
const MENU_ESCONDIDO = "tobi.sem-lateral";
document.body.classList.toggle("sem-lateral", localStorage.getItem(MENU_ESCONDIDO) === "1");
function mostrarMenu(sim) {
  if (telaEstreita.matches) return document.body.classList.toggle("menu-aberto", sim);
  document.body.classList.toggle("sem-lateral", !sim);
  localStorage.setItem(MENU_ESCONDIDO, sim ? "0" : "1");
}
document.getElementById("abrir-menu").addEventListener("click", () =>
  mostrarMenu(telaEstreita.matches ? !document.body.classList.contains("menu-aberto") : true));
document.getElementById("fechar-menu").addEventListener("click", () => mostrarMenu(false));

// Volta para a aba: relê as pastas (a fila de tradução pode ter terminado páginas novas).
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") api.esquecer();
});

window.addEventListener("hashchange", mostrar);
mostrar();
ligarMenuUsuario(mostrar);
acompanharNovidades();
