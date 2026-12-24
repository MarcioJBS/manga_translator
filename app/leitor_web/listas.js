// Favoritos, "Ler depois" e listas criadas por você (salvas no navegador), e o menu que as marca.
import { esc } from "./dados.js";

const CHAVE = "leitor.listas";
const FIXAS = [["favoritos", "Favoritos"], ["depois", "Ler depois"]];
export const NOME_MAXIMO = 40;

function ler() {
  let dados = {};
  try {
    dados = JSON.parse(localStorage.getItem(CHAVE)) || {};
  } catch (erro) {
    console.warn("Listas salvas inválidas", erro);
  }
  const ids = (valor) => (Array.isArray(valor) ? valor.filter((v) => typeof v === "string") : []);
  const proprias = Array.isArray(dados.proprias) ? dados.proprias : [];
  return {
    ...Object.fromEntries(FIXAS.map(([id]) => [id, ids(dados[id])])),
    proprias: proprias.filter((l) => typeof l?.id === "string" && typeof l.nome === "string")
      .map((l) => ({ id: l.id, nome: l.nome, mangas: ids(l.mangas) })),
  };
}

function gravar(dados) {
  try {
    localStorage.setItem(CHAVE, JSON.stringify(dados));
  } catch (erro) {
    console.warn("Não deu para salvar as listas", erro);
  }
}

const trocar = (mangas, mangaId) =>
  (mangas.includes(mangaId) ? mangas.filter((m) => m !== mangaId) : [...mangas, mangaId]);

export const listas = {
  todas() {
    const dados = ler();
    return [...FIXAS.map(([id, nome]) => ({ id, nome, mangas: dados[id], propria: false })),
      ...dados.proprias.map((l) => ({ ...l, propria: true }))];
  },
  tem: (listaId, mangaId) => Boolean(listas.todas().find((l) => l.id === listaId)?.mangas.includes(mangaId)),
  alternar(listaId, mangaId) {
    const dados = ler();
    if (FIXAS.some(([id]) => id === listaId)) {
      return gravar({ ...dados, [listaId]: trocar(dados[listaId], mangaId) });
    }
    gravar({ ...dados, proprias: dados.proprias.map((l) =>
      (l.id === listaId ? { ...l, mangas: trocar(l.mangas, mangaId) } : l)) });
  },
  criar(nome) {
    const limpo = nome.trim().slice(0, NOME_MAXIMO);
    if (!limpo) return null;
    const igual = listas.todas().find((l) => l.nome.toLowerCase() === limpo.toLowerCase());
    if (igual) return igual.id;
    const dados = ler();
    const id = `l${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
    gravar({ ...dados, proprias: [...dados.proprias, { id, nome: limpo, mangas: [] }] });
    return id;
  },
  excluir(listaId) {
    const dados = ler();
    gravar({ ...dados, proprias: dados.proprias.filter((l) => l.id !== listaId) });
  },
};

// ---------- menu "adicionar à lista" ----------
let aberto = null;   // { menu, botao, desligar }

export function fecharMenuLista() {
  if (!aberto) return;
  aberto.desligar.abort();
  aberto.menu.remove();
  aberto.botao.setAttribute("aria-expanded", "false");
  aberto = null;
}

function htmlMenu(mangaId, comOcultar) {
  return `${listas.todas().map((l) => {
    const marcada = l.mangas.includes(mangaId);
    return `<button type="button" class="item-menu ${marcada ? "ligado" : ""}" data-lista="${esc(l.id)}"
      aria-pressed="${marcada}"><span class="marca-item">${marcada ? "✔" : ""}</span>${esc(l.nome)}</button>`;
  }).join("")}
    <form class="nova-lista">
      <input class="campo" name="nome" maxlength="${NOME_MAXIMO}" placeholder="Nova lista…"
        aria-label="Nome da nova lista" autocomplete="off">
      <button class="botao contorno mini" type="submit">Criar</button>
    </form>
    ${comOcultar ? `<button type="button" class="item-menu ocultar" data-ocultar-manga>
      <span class="marca-item">⊘</span>Ocultar</button>` : ""}`;
}

// A tela redesenhada troca os botões: o menu passa para o novo, ou fecha se o mangá saiu da tela.
async function religar(menu, mangaId, aoMudar) {
  await aoMudar();
  if (aberto?.menu !== menu || aberto.botao.isConnected) return;
  const novo = document.querySelector(aberto.botao.id ? `#${CSS.escape(aberto.botao.id)}`
    : `[data-menu="${CSS.escape(mangaId)}"]`);
  if (!novo) return fecharMenuLista();
  aberto.botao = novo;
  novo.setAttribute("aria-expanded", "true");
}

export function abrirMenuLista(botao, mangaId, aoMudar, aoOcultar) {
  const eraDeste = aberto?.botao === botao;
  fecharMenuLista();
  if (eraDeste) return;   // segundo clique no mesmo botão fecha
  const menu = document.createElement("div");
  menu.className = "menu-lista";
  menu.setAttribute("role", "dialog");
  menu.setAttribute("aria-label", "Adicionar a uma lista");
  const desligar = new AbortController();
  aberto = { menu, botao, desligar };
  const desenhar = () => { menu.innerHTML = htmlMenu(mangaId, Boolean(aoOcultar)); };
  desenhar();
  menu.addEventListener("click", (e) => {
    if (e.target.closest("[data-ocultar-manga]")) {
      fecharMenuLista();
      aoOcultar();
      return;
    }
    const item = e.target.closest("[data-lista]");
    if (!item) return;
    e.stopPropagation();   // o item é redesenhado: o clique não pode contar como "fora"
    listas.alternar(item.dataset.lista, mangaId);
    desenhar();
    menu.querySelector(`[data-lista="${CSS.escape(item.dataset.lista)}"]`)?.focus();
    religar(menu, mangaId, aoMudar);
  });
  menu.addEventListener("submit", (e) => {
    e.preventDefault();
    const id = listas.criar(e.target.elements.nome.value);
    if (!id) return;
    if (!listas.tem(id, mangaId)) listas.alternar(id, mangaId);
    desenhar();
    religar(menu, mangaId, aoMudar);
  });
  document.body.append(menu);
  const caixa = botao.getBoundingClientRect();
  const esquerda = Math.min(caixa.left, document.documentElement.clientWidth - menu.offsetWidth - 8);
  menu.style.left = `${Math.max(8, esquerda) + window.scrollX}px`;
  menu.style.top = `${caixa.bottom + 6 + window.scrollY}px`;
  botao.setAttribute("aria-expanded", "true");
  const { signal } = desligar;
  document.addEventListener("click", (e) => {
    if (!menu.contains(e.target) && !aberto.botao.contains(e.target)) fecharMenuLista();
  }, { signal });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    const volta = aberto.botao;
    fecharMenuLista();
    volta.focus();
  }, { signal });
  window.addEventListener("hashchange", fecharMenuLista, { signal });
  menu.querySelector("button")?.focus();
}
