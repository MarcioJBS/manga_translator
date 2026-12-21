// Rotas pelo endereço (#/...): Início, Biblioteca, Histórico, mangá e leitor.
import { api, esc } from "./dados.js";
import { abrirLeitor, fecharLeitor } from "./ler.js";
import { ligarManga, telaBiblioteca, telaHistorico, telaInicio, telaManga } from "./telas.js";
import { ligarMangaDex, telaMangaDex } from "./mangadex.js";
import { ligarFiltros, telaConquistas } from "./extras.js";
import { ligarDownload, ligarDownloads, telaDownload, telaDownloads } from "./downloads.js";
import { acompanharNovidades, ligarNovidades, telaNovidades } from "./novidades.js";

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

async function mostrar() {
  const { nome, args } = rotaAtual();
  try {
    if (nome === "ler") {
      await abrirLeitor(args[0], args[1], Number(args[2]));
      return;
    }
    fecharLeitor();
    marcarMenu(nome);
    const filtro = busca.value.trim();
    if (nome === "manga") {
      const desenhar = async () => {
        conteudo.innerHTML = await telaManga(args[0]);
        ligarManga(conteudo, args[0], desenhar);
      };
      await desenhar();
    } else if (nome === "biblioteca") {
      conteudo.innerHTML = await telaBiblioteca(filtro);
    } else if (nome === "mangadex") {
      const desenhar = async (atualizar = false) => {
        conteudo.innerHTML = await telaMangaDex(filtro, atualizar);
        ligarMangaDex(conteudo, desenhar);
      };
      conteudo.innerHTML = `<p class="vazio">Buscando seus mangás no MangaDex…</p>`;
      await desenhar();
    } else if (nome === "downloads") {
      if (args[0]) {
        conteudo.innerHTML = await telaDownload(args[0]);
        ligarDownload(conteudo, args[0]);
      } else {
        conteudo.innerHTML = await telaDownloads();
        ligarDownloads(conteudo);
      }
    } else if (nome === "novidades") {
      const desenhar = async () => {
        conteudo.innerHTML = await telaNovidades();
        ligarNovidades(conteudo, desenhar);
      };
      await desenhar();
    } else if (nome === "conquistas") {
      conteudo.innerHTML = await telaConquistas();
    } else if (nome === "historico") {
      conteudo.innerHTML = await telaHistorico(filtro);
    } else {
      const desenhar = async () => {
        const aberto = conteudo.querySelector(".filtros")?.open;
        conteudo.innerHTML = await telaInicio(filtro);
        if (aberto) conteudo.querySelector(".filtros")?.setAttribute("open", "");
        ligarFiltros(conteudo, desenhar);
      };
      await desenhar();
    }
    window.scrollTo(0, 0);
  } catch (erro) {
    fecharLeitor();
    console.error(erro);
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

let espera;
busca.addEventListener("input", () => {
  clearTimeout(espera);
  espera = setTimeout(() => {
    const { nome } = rotaAtual();
    if (nome === "manga" || nome === "ler") location.hash = "#/";
    else mostrar();
  }, 150);
});

document.getElementById("abrir-menu").addEventListener("click", () =>
  document.body.classList.toggle("menu-aberto"));

// Volta para a aba: relê as pastas (a fila de tradução pode ter terminado páginas novas).
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") api.esquecer();
});

window.addEventListener("hashchange", mostrar);
mostrar();
acompanharNovidades();
