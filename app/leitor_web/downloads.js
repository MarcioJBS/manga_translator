// Guia Downloads: o que está baixando agora, os últimos baixados, o "+" para colar um link
// e, ao clicar numa obra, o progresso capítulo por capítulo. Atualiza sozinha a cada 2 s.
import { api, esc, haQuanto, urlImagem } from "./dados.js";

const INTERVALO_MS = 2000;
const EM_ANDAMENTO = ["iniciando", "baixando", "traduzindo"];
const ROTULO = {
  iniciando: "Iniciando…", baixando: "Baixando", traduzindo: "Traduzindo",
  concluido: "Concluído", erro: "Com erros", interrompido: "Interrompido", pausado: "Pausado",
};
const CLASSE = { concluido: "pronto", erro: "nada", interrompido: "nada", pausado: "nada" };

const pct = (fracao) => Math.round(Math.min(Math.max(fracao, 0), 1) * 100);
const selo = (estado) => `<span class="selo ${CLASSE[estado] || "parcial"}">${ROTULO[estado] || esc(estado)}</span>`;
const capaHtml = (d) => d.capa ? `<img src="${esc(urlImagem(d.capa))}" alt="">` : `<div class="sem-capa"></div>`;

function resumoLinha(d) {
  return d.estado === "traduzindo"
    ? `${d.traduzidas}/${d.originais} páginas traduzidas`
    : `${d.fonte} · ${d.capitulos_ok}/${d.capitulos_total} capítulos`;
}

const RETOMAR = { erro: "Tentar de novo", interrompido: "Tentar de novo", pausado: "Continuar" };

function botao(d, acao, rotulo, estilo, desligado = false) {
  return `<button class="botao ${estilo} mini" data-acao="${acao}" data-id="${esc(d.id)}"
    ${desligado ? "disabled" : ""}>${rotulo}</button>`;
}

function botoes(d) {
  if (EM_ANDAMENTO.includes(d.estado)) {
    return botao(d, "pausar", d.pausando ? "Pausando…" : "Pausar", "contorno", d.pausando);
  }
  const retomar = RETOMAR[d.estado] ? botao(d, "reiniciar", RETOMAR[d.estado], "primario") : "";
  return retomar + botao(d, "remover", "Remover da lista", "contorno");
}

function linha(d) {
  const andando = EM_ANDAMENTO.includes(d.estado);
  return `<div class="linha">${capaHtml(d)}
    <div class="meio">
      <a class="titulo esticado" href="#/downloads/${encodeURIComponent(d.id)}">${esc(d.titulo)}</a>
      <div class="sub">${resumoLinha(d)}${d.erro ? ` · ${esc(d.erro)}` : ""}</div>
      ${andando ? `<div class="barra grossa"><i style="width:${pct(d.progresso)}%"></i></div>` : ""}
    </div>
    <div class="lado">${selo(d.estado)}${botoes(d)}
      <span class="quando">${d.terminou ? haQuanto(d.terminou * 1000) : ""}</span></div>
  </div>`;
}

function listas(d) {
  const grupo = (itens, vazio) => itens.length
    ? `<div class="linhas">${itens.map(linha).join("")}</div>` : `<p class="vazio">${vazio}</p>`;
  return `<h2 class="secao">Em andamento</h2>
    ${grupo(d.andamento, "Nada sendo baixado agora. Use o <b>+</b> para colar um link do MangaDex.")}
    <h2 class="secao">Últimos baixados</h2>
    ${grupo(d.recentes, "Nenhum download terminou ainda.")}`;
}

// Pausar, continuar e remover (o conteúdo é redesenhado, então o ouvinte fica no contêiner).
function ligarAcoes(alvo, aviso, depois) {
  alvo.addEventListener("click", async (evento) => {
    const clicado = evento.target.closest("[data-acao]");
    if (!clicado) return;
    const { acao, id } = clicado.dataset;
    clicado.disabled = true;
    try {
      const resposta = await api.acaoDownload(id, acao);
      if (!resposta.ok) aviso(resposta.mensagem);
      else if (depois) depois(acao);
    } catch (erro) {
      console.error(erro);
      aviso("O Tobi Manga's não respondeu.");
    }
  });
}

// Repinta `alvo` a cada INTERVALO_MS e para sozinho quando a tela sai do ar.
function atualizarSozinho(alvo, buscar, desenhar) {
  const relogio = setInterval(async () => {
    if (!alvo.isConnected) return clearInterval(relogio);
    try {
      alvo.innerHTML = desenhar(await buscar());
    } catch (erro) {
      console.error(erro);   // servidor fora por um instante: tenta de novo no próximo ciclo
    }
  }, INTERVALO_MS);
}

export async function telaDownloads() {
  const dados = await api.downloads();
  return `<div class="titulo-tela">
      <h2 class="secao">Downloads</h2>
      <button class="botao primario" id="novo-download" title="Novo download" aria-label="Novo download">
        <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true">
          <path d="M12 5v14M5 12h14" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round"/>
        </svg></button>
    </div>
    <div id="lista-downloads">${listas(dados)}</div>
    <dialog id="janela-download">
      <form method="dialog" id="form-download">
        <h3>Baixar do MangaDex</h3>
        <label class="campo-rotulo" for="link-download">Cole o link da obra (MangaDex, AstraToons, Tsundoku, VegiToons ou Manga Livre)</label>
        <input class="campo" id="link-download" type="text" autocomplete="off"
          placeholder="https://…" required>
        <label class="opcao"><input type="radio" name="modo" value="pt-br" checked>
          Só os capítulos que já estão em português</label>
        <label class="opcao"><input type="radio" name="modo" value="traduzir">
          Baixar em inglês e traduzir com o Gemini (só MangaDex; gasta a cota)</label>
        <p class="aviso-janela" id="aviso-download" role="alert"></p>
        <div class="acoes-janela">
          <button type="button" class="botao contorno" id="cancelar-download">Cancelar</button>
          <button type="submit" class="botao primario" id="enviar-download">Baixar</button>
        </div>
      </form>
    </dialog>`;
}

export function ligarDownloads(raiz) {
  const lista = raiz.querySelector("#lista-downloads");
  atualizarSozinho(lista, () => api.downloads(), listas);
  ligarAcoes(lista, (mensagem) => window.alert(mensagem));
  const janela = raiz.querySelector("#janela-download");
  const campo = raiz.querySelector("#link-download");
  const aviso = raiz.querySelector("#aviso-download");
  const enviar = raiz.querySelector("#enviar-download");
  raiz.querySelector("#novo-download").addEventListener("click", () => {
    raiz.querySelector("#form-download").reset();
    aviso.textContent = "";
    janela.showModal();
    campo.focus();
  });
  raiz.querySelector("#cancelar-download").addEventListener("click", () => janela.close());
  raiz.querySelector("#form-download").addEventListener("submit", async (evento) => {
    evento.preventDefault();
    enviar.disabled = true;
    aviso.textContent = "Conferindo a obra no MangaDex…";
    try {
      const modo = raiz.querySelector("input[name=modo]:checked").value;
      const resposta = await api.novoDownload(campo.value, modo);
      if (resposta.ok && resposta.id) {
        janela.close();
        location.hash = `#/downloads/${encodeURIComponent(resposta.id)}`;
      } else {
        aviso.textContent = resposta.mensagem || "Não deu para começar esse download.";
      }
    } catch (erro) {
      console.error(erro);
      aviso.textContent = "O Tobi Manga's não respondeu. Ele ainda está aberto?";
    } finally {
      enviar.disabled = false;
    }
  });
}

// ---------- progresso de uma obra ----------
function linhaCapitulo(c, traduz) {
  let fracao = 0;
  let texto = "Na fila";
  if (c.estado === "baixando") {
    fracao = c.paginas ? c.feitas / c.paginas : 0;
    texto = `Baixando ${c.feitas}/${c.paginas} páginas`;
  } else if (c.estado === "ok") {
    fracao = 1;
    texto = `${c.paginas} páginas`;
    if (traduz) {
      fracao = c.originais ? c.traduzidas / c.originais : 0;
      texto = `${c.traduzidas}/${c.originais} traduzidas`;
    }
  } else if (c.estado === "erro") {
    texto = "Falhou";
  }
  const classe = c.estado === "erro" ? "erro" : c.estado === "ok" && fracao >= 1 ? "feito" : "";
  return `<div class="cap-down ${classe}">
    <span class="nome">${esc(c.nome)}</span>
    <div class="barra"><i style="width:${pct(fracao)}%"></i></div>
    <span class="sub">${texto}</span>
  </div>`;
}

function detalhe(d) {
  const andando = EM_ANDAMENTO.includes(d.estado);
  const traduz = d.modo === "traduzir";
  const abrir = d.pasta && d.capitulos_ok > 0
    ? `<a class="botao contorno mini" href="#/manga/${encodeURIComponent(d.pasta)}">Abrir no Tobi Manga's</a>` : "";
  return `<div class="linha topo-download">${capaHtml(d)}
      <div class="meio">
        <div class="titulo">${esc(d.titulo)}</div>
        <div class="sub">${resumoLinha(d)} · ${pct(d.progresso)}%${d.erro ? ` · ${esc(d.erro)}` : ""}</div>
        <div class="barra grossa"><i style="width:${pct(andando ? d.progresso : 1)}%"></i></div>
      </div>
      <div class="lado">${selo(d.estado)}${botoes(d)}${abrir}</div>
    </div>
    <h2 class="secao">Capítulos <span class="contagem">${d.capitulos.length}</span></h2>
    <div class="caps-down">${d.capitulos.map((c) => linhaCapitulo(c, traduz)).join("")}</div>`;
}

export async function telaDownload(id) {
  const dados = await api.download(id);
  return `<p><a class="botao contorno mini" href="#/downloads">← Downloads</a></p>
    <div id="detalhe-download">${detalhe(dados)}</div>`;
}

export function ligarDownload(raiz, id) {
  const alvo = raiz.querySelector("#detalhe-download");
  atualizarSozinho(alvo, () => api.download(id), detalhe);
  ligarAcoes(alvo, (mensagem) => window.alert(mensagem), (acao) => {
    if (acao === "remover") location.hash = "#/downloads";   // a tela deste download deixou de existir
  });
}
