// A conta do app: o botão com a foto no topo, o menu dele, entrar/criar conta,
// perfil, seguidos, listas e grupos.
import { aparencia, foto, guardarFoto, mudarAparencia, alternarGrupo, gruposSeguidos, TEMAS, tirarFoto }
  from "./aparencia.js";
import { api, esc, urlCapa } from "./dados.js";
import { confirmar } from "./dialogo.js";
import { listas, NOME_MAXIMO } from "./listas.js";
import { linkSite, sitesVisiveis } from "./sites.js";
import { cartao, cartaoSite, ligarCartoes } from "./telas.js";

let usuario = null;
let existeConta = false;

const inicial = () => esc((usuario?.nome || "?").trim().charAt(0).toUpperCase());
const avatar = (classe) => (foto()
  ? `<img class="avatar ${classe}" src="${esc(foto())}" alt="">`
  : `<span class="avatar ${classe}">${usuario ? inicial() : "👤"}</span>`);

export async function atualizarConta() {
  const dados = await api.conta();
  usuario = dados.usuario;
  existeConta = dados.existe;
  desenharBotao();
  return dados;
}

// ---------- menu do topo ----------
function desenharBotao() {
  const botao = document.getElementById("abrir-usuario");
  botao.innerHTML = avatar("pequeno");
}

function htmlMenu() {
  const tema = TEMAS.find(([id]) => id === aparencia().tema)?.[1] || "";
  const item = (href, icone, texto) => `<a href="${href}"><span class="ic">${icone}</span>${texto}</a>`;
  return `<div class="menu-topo">
      ${avatar("grande")}
      <strong>${esc(usuario?.nome || "Visitante")}</strong>
      <span class="tag">${usuario ? "Usuário" : "Sem login"}</span>
    </div>
    <hr>
    ${usuario ? item("#/perfil", "☺", "Meu perfil") : item("#/entrar", "→", existeConta ? "Entrar" : "Criar conta")}
    ${item("#/seguidos", "★", "Meus seguidos")}
    ${item("#/listas", "☰", "Minhas listas")}
    ${item("#/grupos", "⚑", "Meus grupos")}
    <hr>
    <div class="menu-duplo">
      ${item("#/config/aparencia", "⚙", "Configurações")}
      <button type="button" data-acao="tema"><span class="ic">◐</span>Tema: ${tema}</button>
    </div>
    ${item("#/config/idioma", "🌐", "Idiomas")}
    ${item("#/config/bloqueados", "⊘", "Filtro de conteúdo")}
    ${usuario ? `<button type="button" data-acao="sair"><span class="ic">⇥</span>Sair da conta</button>` : ""}`;
}

export function ligarMenuUsuario(aoMudar) {
  const caixa = document.querySelector(".usuario");
  const botao = document.getElementById("abrir-usuario");
  const menu = document.getElementById("menu-usuario");
  const abrir = (aberto) => {
    if (aberto) menu.innerHTML = htmlMenu();
    caixa.classList.toggle("aberto", aberto);
    botao.setAttribute("aria-expanded", String(aberto));
  };
  botao.addEventListener("click", () => abrir(!caixa.classList.contains("aberto")));
  document.addEventListener("click", (e) => {
    if (!e.composedPath().includes(caixa)) abrir(false);
  });
  caixa.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    abrir(false);
    botao.focus();
  });
  menu.addEventListener("click", async (e) => {
    if (e.target.closest("a")) return abrir(false);
    const acao = e.target.closest("[data-acao]")?.dataset.acao;
    if (acao === "tema") {
      const atual = TEMAS.findIndex(([id]) => id === aparencia().tema);
      mudarAparencia({ tema: TEMAS[(atual + 1) % TEMAS.length][0] });
      menu.innerHTML = htmlMenu();
    } else if (acao === "sair") {
      abrir(false);
      await api.enviar("/api/conta/sair", {});
      await atualizarConta();
      aoMudar();
    }
  });
  atualizarConta().catch((erro) => console.warn("Conta indisponível", erro));
}

// ---------- entrar / criar ----------
const campo = (nome, rotulo, tipo, extra = "") => `<label class="campo-rotulo" for="c-${nome}">${rotulo}</label>
  <input class="campo" id="c-${nome}" name="${nome}" type="${tipo}" required ${extra}>`;
const aviso = `<p class="aviso-janela" role="alert"></p>`;

export async function telaEntrar() {
  await atualizarConta();
  if (usuario) return telaPerfil();
  const criar = !existeConta;
  return `<h2 class="secao">${criar ? "Criar conta" : "Entrar"}</h2>
    <form class="formulario" id="form-entrar" data-rota="${criar ? "criar" : "entrar"}">
      ${criar ? campo("nome", "Nome", "text", `minlength="2" maxlength="40" autocomplete="username"`) : ""}
      ${campo("email", criar ? "E-mail" : "E-mail ou nome", criar ? "email" : "text", `autocomplete="email"`)}
      ${campo("senha", "Senha", "password",
    `minlength="${criar ? 8 : 1}" maxlength="128" autocomplete="${criar ? "new" : "current"}-password"`)}
      <button class="botao primario" type="submit">${criar ? "Criar conta" : "Entrar"}</button>
      ${aviso}
      <p class="sub-tela">A conta fica só neste computador e nada é enviado para fora.
        ${criar ? "Guarde a senha: não há recuperação por e-mail." : ""}</p>
    </form>`;
}

// Envia o formulário e mostra a recusa nele mesmo.
export function ligarFormulario(form, rota, aoDarCerto) {
  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const botao = form.querySelector("[type=submit]");
    const recado = form.querySelector("[role=alert]");
    botao.disabled = true;
    recado.textContent = "";
    try {
      const r = await api.enviar(rota, Object.fromEntries(new FormData(form)));
      if (!r.ok) recado.textContent = r.mensagem;
      else await aoDarCerto(form);
    } catch (erro) {
      console.error(erro);
      recado.textContent = "O Tobi Manga's não respondeu. Ele ainda está aberto?";
    }
    botao.disabled = false;
  });
}

export function ligarEntrar(raiz, redesenhar) {
  const form = raiz.querySelector("#form-entrar");
  if (!form) return ligarPerfil(raiz, redesenhar);
  ligarFormulario(form, `/api/conta/${form.dataset.rota}`, async () => {
    await atualizarConta();
    location.hash = "#/perfil";
  });
}

// ---------- perfil ----------
export async function telaPerfil() {
  await atualizarConta();
  if (!usuario) return telaEntrar();
  const desde = new Date(usuario.criada * 1000).toLocaleDateString("pt-BR");
  const total = new Set(listas.todas().flatMap((l) => l.mangas)).size;
  return `<h2 class="secao">Meu perfil</h2>
    <div class="perfil">
      ${avatar("enorme")}
      <div>
        <h3>${esc(usuario.nome)}</h3>
        <div class="sub-tela">${esc(usuario.email)} · desde ${desde} · ${total} mangá(s) em listas</div>
        <label class="botao contorno mini">Escolher foto
          <input type="file" id="escolher-foto" accept="image/*" hidden></label>
        ${foto() ? `<button class="botao contorno mini" id="tirar-foto">Tirar a foto</button>` : ""}
        <p class="aviso-janela" id="aviso-foto" role="alert"></p>
      </div>
    </div>
    <form class="formulario" id="form-nome">
      ${campo("nome", "Nome", "text", `minlength="2" maxlength="40" value="${esc(usuario.nome)}"`)}
      <button class="botao primario mini" type="submit">Salvar nome</button>${aviso}
    </form>
    <p><a class="botao contorno mini" href="#/config/conta">E-mail, senha e exclusão da conta</a></p>`;
}

export function ligarPerfil(raiz, redesenhar) {
  raiz.querySelector("#escolher-foto")?.addEventListener("change", async (e) => {
    const [arquivo] = e.target.files;
    if (!arquivo) return;
    try {
      await guardarFoto(arquivo);
    } catch (erro) {
      console.warn("Foto não guardada", erro);
      raiz.querySelector("#aviso-foto").textContent = "Não consegui usar essa imagem.";
      return;
    }
    desenharBotao();
    redesenhar();
  });
  raiz.querySelector("#tirar-foto")?.addEventListener("click", () => {
    tirarFoto();
    desenharBotao();
    redesenhar();
  });
  ligarFormulario(raiz.querySelector("#form-nome"), "/api/conta/nome", redesenhar);
}

// ---------- seguidos ----------
export async function telaSeguidos(busca) {
  const ids = listas.todas().find((l) => l.id === "favoritos").mangas;
  const [todos, sites] = await Promise.all([api.mangas(), sitesVisiveis(ids, busca)]);
  const termo = busca.toLowerCase();
  const locais = todos.filter((m) => ids.includes(m.id) && m.titulo.toLowerCase().includes(termo));
  const cartoes = [...sites.map(cartaoSite), ...locais.map(cartao)];
  return `<h2 class="secao">Meus seguidos</h2>` + (cartoes.length
    ? `<div class="grade">${cartoes.join("")}</div>`
    : `<p class="vazio">Nada aqui ainda. Use a estrela na página de um mangá para segui-lo.</p>`);
}

export function ligarSeguidos(raiz, redesenhar) {
  ligarCartoes(raiz, redesenhar, redesenhar);
}

// ---------- listas ----------
function miniaturas(ids, locais, sites) {
  return ids.slice(0, 5).map((id) => {
    const local = locais.get(id);
    const site = sites.get(id);
    if (local) {
      return `<a href="#/manga/${encodeURIComponent(id)}" title="${esc(local.titulo)}">
        ${local.capa ? `<img src="${urlCapa(local.capa)}" alt="${esc(local.titulo)}">` : esc(local.titulo)}</a>`;
    }
    return site ? `<a href="${linkSite(id)}" title="${esc(site.titulo)}">
      <img src="${esc(site.capa)}" alt="${esc(site.titulo)}" referrerpolicy="no-referrer"></a>` : "";
  }).join("");
}

export async function telaListas() {
  const todas = listas.todas();
  const ids = [...new Set(todas.flatMap((l) => l.mangas))];
  const [mangas, guardadas] = await Promise.all([api.mangas(), sitesVisiveis(ids)]);
  const locais = new Map(mangas.map((m) => [m.id, m]));
  const sites = new Map(guardadas.map((s) => [s.id, s]));
  const blocos = todas.map((l) => `<section class="bloco-lista">
    <div class="titulo-tela"><h3>${esc(l.nome)} <span class="num">${l.mangas.length}</span></h3>
      ${l.propria ? `<button class="botao contorno mini" data-excluir="${esc(l.id)}">Excluir</button>` : ""}</div>
    <div class="tira">${miniaturas(l.mangas, locais, sites) || `<span class="sub-tela">Lista vazia.</span>`}</div>
  </section>`).join("");
  return `<h2 class="secao">Minhas listas</h2>
    <form class="busca-host" id="form-lista">
      <input class="campo" name="nome" maxlength="${NOME_MAXIMO}" placeholder="Nome da nova lista…"
        aria-label="Nome da nova lista" required autocomplete="off">
      <button class="botao primario" type="submit">Criar</button>
    </form>${blocos}`;
}

export function ligarListas(raiz, redesenhar) {
  raiz.querySelector("#form-lista").addEventListener("submit", (e) => {
    e.preventDefault();
    listas.criar(e.target.elements.nome.value);
    redesenhar();
  });
  raiz.querySelectorAll("[data-excluir]").forEach((b) => b.addEventListener("click", async () => {
    const sim = await confirmar({
      titulo: "Excluir esta lista?", mensagem: "Os mangás continuam no computador.", botao: "Excluir" });
    if (!sim) return;
    listas.excluir(b.dataset.excluir);
    redesenhar();
  }));
}

// ---------- grupos ----------
export async function telaGrupos() {
  const hosts = await api.hosts();
  const meus = gruposSeguidos();
  return `<h2 class="secao">Meus grupos</h2>
    <p class="sub-tela">Os grupos que você segue aparecem primeiro na lista Host do Início.</p>
    ${hosts.map((h) => `<div class="opcao-config">
      <div><strong>${esc(h.nome)}</strong><div class="sub-tela">${esc(h.url)}</div></div>
      <button class="botao contorno mini ${meus.includes(h.codigo) ? "ligado" : ""}" data-grupo="${esc(h.codigo)}"
        aria-pressed="${meus.includes(h.codigo)}">${meus.includes(h.codigo) ? "✔ Seguindo" : "Seguir"}</button>
    </div>`).join("")}`;
}

export function ligarGrupos(raiz, redesenhar) {
  raiz.querySelectorAll("[data-grupo]").forEach((b) => b.addEventListener("click", () => {
    alternarGrupo(b.dataset.grupo);
    redesenhar();
  }));
}
