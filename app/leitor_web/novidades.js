// Aba Novidades: capítulos novos em português (dos mangás baixados e dos seguidos no MangaDex),
// o contador ao lado de "Novidades" no menu e o aviso do Windows quando aparece algo novo.
import { aparencia } from "./aparencia.js";
import { api, avisadas, esc, haQuanto, urlCapa } from "./dados.js";

const CONSULTA_MS = 60 * 1000;   // o contador relê o resultado salvo (local, sem internet)

const numeros = (novos) => novos.map((n) => n.numero.toLocaleString("pt-BR")).join(", ");
const capa = (item) => {
  if (!item.capa) return `<div class="sem-capa"></div>`;
  const src = item.capa.startsWith("http") ? item.capa : urlCapa(item.capa);
  return `<img src="${esc(src)}" alt="" loading="lazy" referrerpolicy="no-referrer">`;
};

function acao(item) {
  if (item.na_fila) return `<span class="selo parcial">Baixando…</span>`;
  return `<button class="botao primario mini" data-baixar-novo="${esc(item.chave)}">Baixar</button>`;
}

function linha(item) {
  const quando = Math.max(...item.novos.map((n) => n.quando));
  const destino = item.pasta ? `#/manga/${encodeURIComponent(item.pasta)}`
    : `#/obra/mangadex/${encodeURIComponent(item.chave.replace(/^md:/, ""))}`;
  const qtd = item.novos.length === 1 ? "1 capítulo novo" : `${item.novos.length} capítulos novos`;
  return `<div class="linha">${capa(item)}
    <div class="meio">
      <a class="titulo esticado" href="${destino}">${esc(item.titulo)}</a>
      <div class="sub">${esc(item.fonte)} · ${qtd}: ${esc(numeros(item.novos))}</div>
    </div>
    <div class="lado">${acao(item)}<span class="quando">${haQuanto(quando * 1000)}</span></div>
  </div>`;
}

function botaoAvisos() {
  if (!("Notification" in window) || Notification.permission === "granted") return "";
  if (Notification.permission === "denied") {
    return `<p class="sub-tela">Os avisos do Windows estão bloqueados para o Tobi Manga's.
      Libere nas configurações do navegador para receber o aviso.</p>`;
  }
  return `<p class="sub-tela"><button class="botao contorno mini" id="ativar-avisos">
    Ativar avisos do Windows</button></p>`;
}

function estado(d) {
  if (d.verificando) return "Verificando agora…";
  if (!d.verificado) return "Ainda não verificado.";
  const falhas = d.falhas.length ? ` · não respondeu: ${d.falhas.join(", ")}` : "";
  return `Verificado ${haQuanto(d.verificado * 1000)}${falhas}`;
}

export async function telaNovidades() {
  const d = await api.novidades();
  const lista = d.itens.length
    ? `<div class="linhas">${d.itens.map(linha).join("")}</div>`
    : `<p class="vazio">Nenhum capítulo novo em português.<br>
        <small>O app verifica ao abrir e a cada 6 horas.</small></p>`;
  return `<div class="titulo-tela"><h2 class="secao">Novidades</h2>
      <button class="botao contorno mini" id="verificar-novidades" ${d.verificando ? "disabled" : ""}>
        Verificar agora</button></div>
    <p class="sub-tela">${esc(estado(d))}</p>${botaoAvisos()}${lista}`;
}

export function ligarNovidades(raiz, redesenhar) {
  const botao = raiz.querySelector("#verificar-novidades");
  if (botao?.disabled) esperarVerificacao(raiz, redesenhar);   // verificação automática em curso
  botao?.addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      await api.verificarNovidades();
      redesenhar();   // mostra "Verificando agora…"; o botão desabilitado espera o fim
    } catch (erro) {
      console.error(erro);
      e.target.disabled = false;
    }
  });
  raiz.querySelector("#ativar-avisos")?.addEventListener("click", async () => {
    await Notification.requestPermission();
    redesenhar();
  });
  raiz.querySelectorAll("[data-baixar-novo]").forEach((b) => b.addEventListener("click", async () => {
    b.disabled = true;
    b.textContent = "Iniciando…";
    try {
      const r = await api.baixarNovidade(b.dataset.baixarNovo);
      b.replaceWith(Object.assign(document.createElement("span"), {
        className: r.ok ? "selo parcial" : "selo nada", textContent: r.mensagem,
      }));
    } catch (erro) {
      console.error(erro);
      b.disabled = false;
      b.textContent = "Tentar de novo";
    }
  }));
}

// Redesenha quando a verificação pedida pelo botão terminar (enquanto a tela estiver aberta).
function esperarVerificacao(raiz, redesenhar) {
  const relogio = setInterval(async () => {
    if (!raiz.querySelector("#verificar-novidades")) return clearInterval(relogio);
    try {
      const d = await api.novidades();
      if (d.verificando) return;
      clearInterval(relogio);
      atualizarContador(d);
      avisar(d);
      redesenhar();
    } catch (erro) {
      console.error(erro);
    }
  }, 2000);
}

function atualizarContador(d) {
  const contador = document.getElementById("contador-novidades");
  if (!contador) return;
  contador.textContent = d.itens.length;
  contador.hidden = d.itens.length === 0;
}

// Aviso do Windows só para capítulos que ainda não foram avisados.
function avisar(d) {
  const ja = new Set(avisadas.ler());
  const assinaturas = d.itens.flatMap((i) => i.novos.map((n) => `${i.chave}#${n.numero}`));
  const ineditos = d.itens.filter((i) => i.novos.some((n) => !ja.has(`${i.chave}#${n.numero}`)));
  avisadas.gravar(assinaturas);   // guarda só o que ainda está na lista
  if (!ineditos.length || !aparencia().avisos || !("Notification" in window) || Notification.permission !== "granted") return;
  const corpo = ineditos.length === 1
    ? `${ineditos[0].titulo}: capítulo ${numeros(ineditos[0].novos)}`
    : `${ineditos.length} mangás com capítulos novos: ${ineditos.map((i) => i.titulo).join(", ")}`;
  const aviso = new Notification("Tobi Manga's · capítulos novos", { body: corpo, tag: "novidades" });
  aviso.onclick = () => { window.focus(); location.hash = "#/novidades"; };
}

export function acompanharNovidades() {
  const consultar = async () => {
    try {
      const d = await api.novidades();
      atualizarContador(d);
      if (!d.verificando) avisar(d);
    } catch (erro) {
      console.warn("Novidades indisponíveis agora", erro);
    }
  };
  consultar();
  setInterval(consultar, CONSULTA_MS);
}
