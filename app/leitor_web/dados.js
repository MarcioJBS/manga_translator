// Acesso ao servidor local e ao que fica salvo no navegador (histórico, lidos, ajustes).

const CHAVE = {
  historico: "leitor.historico",   // { [mangaId]: { cap, pagina, total, quando } }
  lidos: "leitor.lidos",           // { [mangaId]: [nomeDoCap, ...] }
  ajustes: "leitor.ajustes",
  avisadas: "leitor.novidades.avisadas", // ["<chave>#<capítulo>", ...] já avisados no Windows
};

export const AJUSTES_PADRAO = Object.freeze({
  modo: "pagina",        // "pagina" | "cascata"
  ajuste: "altura",      // "largura" | "altura" | "original"
  idioma: "pt",          // "pt" | "original"
  painel: true,
});

function ler(chave, padrao) {
  try {
    const bruto = localStorage.getItem(chave);
    return bruto ? JSON.parse(bruto) : padrao;
  } catch (erro) {
    console.warn("Dado salvo inválido em", chave, erro);
    return padrao;
  }
}

function gravar(chave, valor) {
  try {
    localStorage.setItem(chave, JSON.stringify(valor));
  } catch (erro) {
    console.warn("Não deu para salvar", chave, erro);
  }
}

const VALIDADE_MANGAS_MS = 5000;   // a lista serve para várias telas seguidas e para a busca
const emAndamento = new Map();     // url -> pedido que ainda não voltou
let mangasGuardados = null;        // { quando, pedido }

async function buscar(url) {
  const resposta = await fetch(url);
  if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status} para ${url}`);
  return resposta.json();
}

// Monta "?a=1&tag=x&tag=y", pulando o que está vazio.
export function comConsulta(rota, params) {
  const pares = Object.entries(params).flatMap(([nome, valor]) =>
    [valor].flat().filter((v) => v !== "" && v != null).map((v) => [nome, v]));
  return pares.length ? `${rota}?${new URLSearchParams(pares)}` : rota;
}

// Quem pede o que já está a caminho espera a mesma resposta, em vez de pedir de novo.
function pedir(url) {
  if (!emAndamento.has(url)) {
    const pedido = buscar(url).finally(() => {
      if (emAndamento.get(url) === pedido) emAndamento.delete(url);
    });
    emAndamento.set(url, pedido);
  }
  return emAndamento.get(url);
}

function listaDeMangas() {
  if (mangasGuardados && Date.now() - mangasGuardados.quando < VALIDADE_MANGAS_MS) {
    return mangasGuardados.pedido;
  }
  const pedido = pedir("/api/mangas").catch((erro) => {
    mangasGuardados = null;
    throw erro;
  });
  mangasGuardados = { quando: Date.now(), pedido };
  return pedido;
}

const cacheManga = new Map();

export const api = {
  mangas: listaDeMangas,
  conta: () => pedir("/api/conta"),
  preferencias: () => pedir("/api/preferencias"),
  tagsMangaDex: () => pedir("/api/mangadex/tags"),
  async enviar(rota, corpo) {   // pedidos que mudam algo na conta ou nas configurações
    const resposta = await fetch(rota, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Tobi": "1" },
      body: JSON.stringify(corpo),
    });
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
    emAndamento.clear();
    return resposta.json();
  },
  todosMangas: () => pedir("/api/mangas?todos=1"),   // inclui os ocultos
  ocultos: () => pedir("/api/ocultos"),
  async ocultar(id, oculto) {
    const resposta = await fetch("/api/ocultos", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Tobi": "1" },
      body: JSON.stringify({ id, oculto }),
    });
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
    api.esquecer();   // as listas guardadas ainda têm o estado antigo
    return resposta.json();
  },
  paginaMangas: (params) => pedir(comConsulta("/api/mangas", params)),
  async manga(id) {
    if (!cacheManga.has(id)) cacheManga.set(id, pedir(`/api/manga/${encodeURIComponent(id)}`));
    try {
      return await cacheManga.get(id);
    } catch (erro) {
      cacheManga.delete(id);
      throw erro;
    }
  },
  esquecer: () => {
    cacheManga.clear();
    mangasGuardados = null;
    emAndamento.clear();   // o que está a caminho pode trazer a lista antiga
  },
  historicoMangaDex: (sincronizar = false, params = {}) =>
    pedir(comConsulta("/api/mangadex/historico", { sincronizar: sincronizar ? 1 : "", ...params })),
  seguidos: (atualizar = false) => pedir(`/api/mangadex/seguidos${atualizar ? "?atualizar=1" : ""}`),
  paginaSeguidos: (params) => pedir(comConsulta("/api/mangadex/seguidos", params)),
  downloads: () => pedir("/api/downloads"),
  download: (id) => pedir(`/api/downloads/${encodeURIComponent(id)}`),
  async acaoDownload(id, acao) {   // acao: reiniciar, pausar ou remover
    const resposta = await fetch(`/api/downloads/${encodeURIComponent(id)}/${acao}`, {
      method: "POST", headers: { "X-Tobi": "1" },
    });
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
    return resposta.json();
  },
  async novoDownload(link, modo) {
    const resposta = await fetch("/api/downloads", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Tobi": "1" },
      body: JSON.stringify({ link, modo }),
    });
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
    return resposta.json();
  },
  async traduzir(id, caps) {
    const resposta = await fetch("/api/traduzir", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Tobi": "1" },
      body: JSON.stringify({ id, caps }),
    });
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
    return resposta.json();
  },
  hosts: () => pedir("/api/hosts"),
  visiveis: (obra, titulo) => pedir(comConsulta("/api/visiveis", { obra, titulo })),
  catalogo: (host, pagina, busca, filtros = {}) =>
    pedir(comConsulta(`/api/hosts/${encodeURIComponent(host)}`, { pagina, busca, ...filtros })),
  obraDoHost: (host, id) =>
    pedir(`/api/obra-host/${encodeURIComponent(host)}?id=${encodeURIComponent(id)}`),
  generoDoHost: (host, chave, pagina) =>
    pedir(`/api/genero/${encodeURIComponent(host)}?chave=${encodeURIComponent(chave)}&pagina=${pagina}`),
  capituloOnline: (host, id, cap) =>
    pedir(`/api/online/${encodeURIComponent(host)}?id=${encodeURIComponent(id)}&cap=${cap}`),
  async baixarDoHost(host, id) {
    const resposta = await fetch("/api/hosts/baixar", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Tobi": "1" },
      body: JSON.stringify({ host, id }),
    });
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
    return resposta.json();
  },
  novidades: () => pedir("/api/novidades"),
  async verificarNovidades() {
    const resposta = await fetch("/api/novidades/verificar", { method: "POST", headers: { "X-Tobi": "1" } });
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
    return resposta.json();
  },
  async baixarNovidade(chave) {
    const resposta = await fetch("/api/novidades/baixar", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Tobi": "1" },
      body: JSON.stringify({ chave }),
    });
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
    return resposta.json();
  },
  async baixar(id) {
    const resposta = await fetch("/api/mangadex/baixar", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Tobi": "1" },
      body: JSON.stringify({ id }),
    });
    if (!resposta.ok) throw new Error(`Servidor respondeu ${resposta.status}`);
    return resposta.json();
  },
};

export function urlImagem(relativo) {
  return "/img/" + relativo.split("/").map(encodeURIComponent).join("/");
}

export function urlCapa(relativo) {   // miniatura: para capas em listas e na página da obra
  return "/capa/" + relativo.split("/").map(encodeURIComponent).join("/");
}

export function urlPagina(mangaId, cap, pagina, idioma) {
  if (pagina.solta) return urlImagem(`${mangaId}/${cap}/${pagina.arquivo}`);   // capítulo com páginas soltas
  const pasta = idioma === "pt" && pagina.traduzida ? "traduzidas_ptbr" : "originais";
  return urlImagem(`${mangaId}/${cap}/${pasta}/${pagina.arquivo}`);
}

export const historico = {
  todos: () => ler(CHAVE.historico, {}),
  de: (mangaId) => ler(CHAVE.historico, {})[mangaId] || null,
  marcar(mangaId, cap, pagina, total) {
    const atual = ler(CHAVE.historico, {});
    gravar(CHAVE.historico, { ...atual, [mangaId]: { cap, pagina, total, quando: Date.now() } });
    if (pagina >= total - 1) lidos.marcar(mangaId, cap);
  },
};

export const lidos = {
  de: (mangaId) => new Set(ler(CHAVE.lidos, {})[mangaId] || []),
  marcar(mangaId, cap) {
    const atual = ler(CHAVE.lidos, {});
    const lista = atual[mangaId] || [];
    if (lista.includes(cap)) return;
    gravar(CHAVE.lidos, { ...atual, [mangaId]: [...lista, cap] });
  },
  definir(mangaId, caps, lido) {   // vários capítulos de uma vez
    const atual = ler(CHAVE.lidos, {});
    const resto = (atual[mangaId] || []).filter((c) => !caps.includes(c));
    gravar(CHAVE.lidos, { ...atual, [mangaId]: lido ? [...resto, ...caps] : resto });
  },
  alternar(mangaId, cap) {
    const atual = ler(CHAVE.lidos, {});
    const lista = atual[mangaId] || [];
    const nova = lista.includes(cap) ? lista.filter((c) => c !== cap) : [...lista, cap];
    gravar(CHAVE.lidos, { ...atual, [mangaId]: nova });
  },
};

export const avisadas = {
  ler: () => ler(CHAVE.avisadas, []),
  gravar: (lista) => gravar(CHAVE.avisadas, lista),
};

export const ajustes = {
  ler: () => ({ ...AJUSTES_PADRAO, ...ler(CHAVE.ajustes, {}) }),
  mudar(campo, valor) {
    const novos = { ...ajustes.ler(), [campo]: valor };
    gravar(CHAVE.ajustes, novos);
    return novos;
  },
};

// Texto vindo de pastas e info.json entra na página sempre escapado.
export function esc(texto) {
  return String(texto ?? "").replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));
}

export function haQuanto(ms) {
  const min = Math.round((Date.now() - ms) / 60000);
  if (min < 1) return "agora";
  if (min < 60) return `há ${min} min`;
  const h = Math.round(min / 60);
  if (h < 24) return `há ${h} h`;
  const d = Math.round(h / 24);
  return d === 1 ? "ontem" : `há ${d} dias`;
}
