// O botão "Filtro" do Início: a busca avançada do MangaDex.
import { api, esc } from "./dados.js";

const ORDENS = [["", "Automática"], ["recentes", "Últimas atualizações"], ["populares", "Mais seguidos"],
  ["nota", "Melhor nota"], ["novos", "Recém-adicionados"], ["ano", "Ano de lançamento"], ["titulo", "Título (A–Z)"]];
const GRUPOS = [
  ["status", "Situação", [["ongoing", "Em andamento"], ["completed", "Completo"], ["hiatus", "Em hiato"],
    ["cancelled", "Cancelado"]]],
  ["demografia", "Público", [["shounen", "Shounen"], ["shoujo", "Shoujo"], ["seinen", "Seinen"], ["josei", "Josei"]]],
  ["idiomas", "Idioma original", [["ja", "Japonês"], ["ko", "Coreano"], ["zh", "Chinês"]]],
  ["classificacao", "Conteúdo", [["safe", "Seguro"], ["suggestive", "Sugestivo"], ["erotica", "Erótico"],
    ["pornographic", "Pornográfico"]]],
];

let escolhidos = {};   // vale enquanto o app estiver aberto

export const filtrosAtuais = () => escolhidos;
export const quantosFiltros = () => Object.values(escolhidos).flat().filter(Boolean).length;

const marca = (campo, valor, texto) => `<label class="chip-marca">
  <input type="checkbox" name="${campo}" value="${esc(valor)}" ${(escolhidos[campo] || []).includes(valor) ? "checked" : ""}>
  <span>${esc(texto)}</span></label>`;

// Cada gênero alterna entre neutro, incluir (✔) e excluir (✕).
function genero(t) {
  const estado = (escolhidos.tags || []).includes(t.id) ? "incluir"
    : (escolhidos.excluir || []).includes(t.id) ? "excluir" : "";
  return `<button type="button" class="chip genero ${estado}" data-genero="${t.id}" data-estado="${estado}">
    ${esc(t.nome)}</button>`;
}

async function conteudo() {
  let tags = { tags: [], erro: "Não consegui carregar os gêneros." };
  try {
    tags = await api.tagsMangaDex();
  } catch (erro) {
    console.warn(erro);
  }
  return `<form>
    <div class="linha-filtro">
      <label>Ordenar por<select class="campo" name="ordem">${ORDENS.map(([v, t]) =>
    `<option value="${v}" ${v === (escolhidos.ordem || "") ? "selected" : ""}>${t}</option>`).join("")}</select></label>
      <label>Ano<input class="campo" name="ano" inputmode="numeric" pattern="\\d{4}" maxlength="4"
        value="${esc(escolhidos.ano || "")}" placeholder="Qualquer"></label>
    </div>
    ${GRUPOS.map(([campo, titulo, opcoes]) => `<div class="grupo-filtro"><span>${titulo}</span>
      <div class="chips">${opcoes.map(([v, t]) => marca(campo, v, t)).join("")}</div></div>`).join("")}
    <div class="grupo-filtro"><span>Gêneros e temas (um clique inclui, outro exclui)</span>
      <div class="chips">${tags.tags.map(genero).join("") || esc(tags.erro)}</div></div>
    <div class="acoes-janela">
      <button type="button" class="botao contorno mini" data-limpar>Limpar</button>
      <button type="submit" class="botao primario mini">Aplicar</button>
    </div>
  </form>`;
}

export async function ligarFiltro(painel, aoAplicar) {
  painel.innerHTML = `<p class="sub-tela" role="status">Carregando os filtros…</p>`;
  painel.innerHTML = await conteudo();
  painel.onclick = (e) => {
    const botao = e.target.closest("[data-genero]");
    if (botao) {
      const proximo = { "": "incluir", incluir: "excluir", excluir: "" }[botao.dataset.estado];
      botao.dataset.estado = proximo;
      botao.className = `chip genero ${proximo}`;
      return;
    }
    if (e.target.closest("[data-limpar]")) {
      escolhidos = {};
      aoAplicar();
    }
  };
  painel.onsubmit = (e) => {
    e.preventDefault();
    const dados = new FormData(e.target);
    const generos = (estado) => [...painel.querySelectorAll(`[data-estado="${estado}"]`)].map((b) => b.dataset.genero);
    const novos = {
      ordem: dados.get("ordem"), ano: dados.get("ano").trim(),
      ...Object.fromEntries(GRUPOS.map(([campo]) => [campo, dados.getAll(campo)])),
      tags: generos("incluir"), excluir: generos("excluir"),
    };
    escolhidos = Object.fromEntries(Object.entries(novos).filter(([, v]) => v.length));
    aoAplicar();
  };
}
