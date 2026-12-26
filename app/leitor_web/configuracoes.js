// Configurações: idioma, aparência, bloqueados, conta, avisos e outros.
// O que muda o que o MangaDex mostra vai para o servidor; o resto fica no navegador.
import { aparencia, mudarAparencia, restaurarAparencia, TEMAS } from "./aparencia.js";
import { atualizarConta, ligarFormulario } from "./conta.js";
import { api, esc } from "./dados.js";
import { confirmar } from "./dialogo.js";

const SECOES = [["idioma", "Idioma"], ["aparencia", "Aparência"], ["bloqueados", "Bloqueados"],
  ["conta", "Conta"], ["avisos", "Notificações"], ["outros", "Outros"]];
const NOMES_IDIOMA = { "pt-br": "Português (Brasil)", pt: "Português (Portugal)", en: "Inglês",
  "es-la": "Espanhol (América Latina)", es: "Espanhol", fr: "Francês", it: "Italiano",
  ja: "Japonês", ko: "Coreano", zh: "Chinês", "zh-hk": "Chinês tradicional" };
const IDIOMAS_CAPITULOS = ["pt-br", "pt", "en", "es-la", "es", "fr", "it"];
const IDIOMAS_ORIGINAIS = ["ja", "ko", "zh", "zh-hk", "en", "pt-br"];
const TITULOS = [["padrao", "Padrão do MangaDex"], ["portugues", "Em português, se houver"],
  ["original", "Original romanizado"], ["ingles", "Inglês"]];
const POR_PAGINA = [12, 24, 32, 48, 64, 96];

const opcao = (titulo, ajuda, controle) => `<div class="opcao-config">
  <div><strong>${titulo}</strong><div class="sub-tela">${ajuda}</div></div><div>${controle}</div></div>`;
const escolha = (atributo, opcoes, atual, rotulo) => `<select class="campo" ${atributo} aria-label="${rotulo}">
  ${opcoes.map(([v, t]) => `<option value="${esc(v)}" ${String(v) === String(atual) ? "selected" : ""}>${esc(t)}</option>`)
    .join("")}</select>`;
const chave = (atributo, ligada, rotulo) =>
  `<input type="checkbox" class="interruptor" ${atributo} ${ligada ? "checked" : ""} aria-label="${rotulo}">`;
const marcas = (campo, valores, marcados, nomes) => `<div class="marcas">${valores.map((v) => `<label>
  <input type="checkbox" data-grupo-pref="${campo}" value="${v}" ${marcados.includes(v) ? "checked" : ""}>
  ${esc(nomes[v] || v)}</label>`).join("")}</div>`;

function idioma(p) {
  return opcao("Idioma da interface", "O Tobi Manga's está disponível só em português.",
    escolha("disabled", [["pt-br", "Português (Brasil)"]], "pt-br", "Idioma da interface"))
    + opcao("Idioma dos capítulos", "Vale para o MangaDex. Havendo vários, o primeiro marcado tem preferência.",
      marcas("idiomas_capitulos", IDIOMAS_CAPITULOS, p.idiomas_capitulos, NOMES_IDIOMA))
    + opcao("Idioma original", "Só mostra obras publicadas nesses idiomas. Nada marcado: todos.",
      marcas("idiomas_originais", IDIOMAS_ORIGINAIS, p.idiomas_originais, NOMES_IDIOMA));
}

function visual(p) {
  const a = aparencia();
  return opcao("Ordem dos títulos", "Qual nome mostrar nas obras do MangaDex.",
    escolha(`data-pref="titulo"`, TITULOS, p.titulo, "Ordem dos títulos"))
    + opcao("Itens por página", "Na lista e na busca do MangaDex.",
      escolha(`data-pref="por_pagina"`, POR_PAGINA.map((n) => [n, n]), p.por_pagina, "Itens por página"))
    + opcao("Tema", "As cores do app.", escolha(`data-visual="tema"`, TEMAS, a.tema, "Tema"))
    + opcao("Ambiente", "Usa a capa como fundo na página da obra.",
      chave(`data-visual="ambiente"`, a.ambiente, "Ambiente"))
    + opcao("Capítulos compactos", "Uma lista mais apertada de capítulos.",
      chave(`data-visual="compacto"`, a.compacto, "Capítulos compactos"))
    + opcao("Usar a porta 443", "Ajuda quando as páginas não carregam em rede de escola ou trabalho.",
      chave(`data-pref="porta_443"`, p.porta_443, "Usar a porta 443"))
    + opcao("Economia de dados", "Páginas do MangaDex em qualidade menor.",
      chave(`data-pref="economia_dados"`, p.economia_dados, "Economia de dados"));
}

const listaNomes = (campo, nomes) => `<form class="busca-host" data-bloquear="${campo}">
    <input class="campo" name="nome" maxlength="100" placeholder="Nome exato…" aria-label="Nome para bloquear"
      required autocomplete="off">
    <button class="botao contorno mini" type="submit">Bloquear</button></form>
  <div class="chips">${nomes.map((n) => `<button type="button" class="chip ligado" data-desbloquear="${campo}"
    data-nome="${esc(n)}" title="Desbloquear">${esc(n)} ✕</button>`).join("") || "Nenhum bloqueado."}</div>`;

function bloqueados(p, tags) {
  const lista = tags.tags.length ? `<div class="chips">${tags.tags.map((t) => `<button type="button"
      class="chip ${p.tags_bloqueadas.includes(t.id) ? "ligado" : ""}" data-tag="${t.id}"
      aria-pressed="${p.tags_bloqueadas.includes(t.id)}">${esc(t.nome)}</button>`).join("")}</div>`
    : `<p class="vazio">${esc(tags.erro || "Sem gêneros agora.")}</p>`;
  return opcao("Filtro de conteúdo", "",
    marcas("classificacoes", ["safe", "suggestive", "erotica", "pornographic"], p.classificacoes,
      { safe: "Seguro", suggestive: "Sugestivo", erotica: "Erótico", pornographic: "Pornográfico" }))
    + `<h3>Grupos de tradução bloqueados</h3><p class="sub-tela">Os capítulos deles não aparecem.</p>
      ${listaNomes("grupos_bloqueados", p.grupos_bloqueados)}
      <h3>Pessoas bloqueadas</h3><p class="sub-tela">Capítulos enviados por elas não aparecem.</p>
      ${listaNomes("uploaders_bloqueados", p.uploaders_bloqueados)}
      <h3>Gêneros bloqueados <span class="num">${p.tags_bloqueadas.length}</span></h3>
      <p class="sub-tela">Clique para bloquear. Vale para o MangaDex.</p>${lista}
      <button type="button" class="botao contorno mini" data-limpar>Limpar bloqueios</button>`;
}

const formulario = (id, titulo, campos, botao) => `<form class="formulario" id="${id}"><h3>${titulo}</h3>
  ${campos.map(([nome, rotulo, tipo]) => `<label class="campo-rotulo" for="${id}-${nome}">${rotulo}</label>
    <input class="campo" id="${id}-${nome}" name="${nome}" type="${tipo}" required maxlength="128">`).join("")}
  <button class="botao primario mini" type="submit">${botao}</button>
  <p class="aviso-janela" role="alert"></p></form>`;

function conta(dados) {
  if (!dados.usuario) return `<p class="vazio"><a href="#/entrar">Entre na sua conta</a> para mudar esses dados.</p>`;
  return `<p><a class="botao contorno mini" href="#/perfil">Editar perfil</a></p>`
    + formulario("form-email", "Mudar e-mail", [["email", "Novo e-mail", "email"], ["senha", "Senha", "password"]],
      "Mudar e-mail")
    + formulario("form-senha", "Mudar senha", [["senha", "Senha atual", "password"],
      ["nova", "Senha nova (8 ou mais)", "password"]], "Mudar senha")
    + formulario("form-apagar", "Apagar conta", [["senha", "Senha", "password"]], "Apagar minha conta");
}

const avisos = () => opcao("Aviso de capítulo novo",
  "Aviso do Windows quando sai capítulo de um mangá que você acompanha.",
  chave(`data-visual="avisos"`, aparencia().avisos, "Aviso de capítulo novo"));

const outros = () => opcao("Restaurar padrões", "Volta todas as configurações. Conta, listas e histórico ficam.",
  `<button type="button" class="botao contorno mini" data-restaurar>Restaurar</button>`);

export async function telaConfig(secao) {
  const atual = SECOES.some(([id]) => id === secao) ? secao : "idioma";
  const p = await api.preferencias();
  let corpo;
  if (atual === "idioma") corpo = idioma(p);
  else if (atual === "aparencia") corpo = visual(p);
  else if (atual === "bloqueados") corpo = bloqueados(p, await api.tagsMangaDex());
  else if (atual === "conta") corpo = conta(await atualizarConta());
  else if (atual === "avisos") corpo = avisos();
  else corpo = outros();
  return `<h2 class="secao">Configurações</h2>
    <div class="config">
      <nav aria-label="Seções das configurações">${SECOES.map(([id, nome]) =>
    `<a href="#/config/${id}" class="${id === atual ? "ligado" : ""}">${nome}</a>`).join("")}</nav>
      <div>${corpo}<p class="aviso-janela" id="aviso-config" role="alert"></p></div>
    </div>`;
}

export function ligarConfig(raiz, redesenhar) {
  const salvar = async (mudancas, rota = "/api/preferencias") => {
    try {
      const r = await api.enviar(rota, mudancas);
      if (!r.ok) throw new Error(r.mensagem);
      await redesenhar();
    } catch (erro) {
      console.error(erro);
      raiz.querySelector("#aviso-config").textContent = "Não consegui salvar.";
    }
  };
  const marcados = (campo) => [...raiz.querySelectorAll(`[data-grupo-pref="${campo}"]:checked`)].map((c) => c.value);
  raiz.querySelectorAll("[data-grupo-pref]").forEach((c) => c.addEventListener("change", () =>
    salvar({ [c.dataset.grupoPref]: marcados(c.dataset.grupoPref) })));
  raiz.querySelectorAll("[data-pref]").forEach((c) => c.addEventListener("change", () => {
    const valor = c.type === "checkbox" ? c.checked : c.dataset.pref === "por_pagina" ? Number(c.value) : c.value;
    salvar({ [c.dataset.pref]: valor });
  }));
  raiz.querySelectorAll("[data-visual]").forEach((c) => c.addEventListener("change", () =>
    mudarAparencia({ [c.dataset.visual]: c.type === "checkbox" ? c.checked : c.value })));

  const atuais = (campo) => [...raiz.querySelectorAll(`[data-desbloquear="${campo}"]`)].map((b) => b.dataset.nome);
  raiz.querySelectorAll("[data-bloquear]").forEach((f) => f.addEventListener("submit", (e) => {
    e.preventDefault();
    const campo = f.dataset.bloquear;
    salvar({ [campo]: [...atuais(campo), f.elements.nome.value] });
  }));
  raiz.querySelectorAll("[data-desbloquear]").forEach((b) => b.addEventListener("click", () => {
    const campo = b.dataset.desbloquear;
    salvar({ [campo]: atuais(campo).filter((n) => n !== b.dataset.nome) });
  }));
  raiz.querySelectorAll("[data-tag]").forEach((b) => b.addEventListener("click", () => {
    b.classList.toggle("ligado");
    salvar({ tags_bloqueadas: [...raiz.querySelectorAll("[data-tag].ligado")].map((t) => t.dataset.tag) });
  }));
  raiz.querySelector("[data-limpar]")?.addEventListener("click", () =>
    salvar({ grupos_bloqueados: [], uploaders_bloqueados: [], tags_bloqueadas: [] }));
  raiz.querySelector("[data-restaurar]")?.addEventListener("click", async () => {
    const sim = await confirmar({
      titulo: "Restaurar as configurações?", mensagem: "Voltam todas ao padrão.", botao: "Restaurar" });
    if (!sim) return;
    restaurarAparencia();
    salvar({}, "/api/preferencias/restaurar");
  });

  ligarFormulario(raiz.querySelector("#form-email"), "/api/conta/email", redesenhar);
  ligarFormulario(raiz.querySelector("#form-senha"), "/api/conta/senha", async (form) => {
    form.reset();
    form.querySelector("[role=alert]").textContent = "Senha alterada.";
  });
  const apagar = raiz.querySelector("#form-apagar");
  apagar?.querySelector("[type=submit]").addEventListener("click", async (e) => {
    e.preventDefault();
    if (!apagar.reportValidity()) return;
    const sim = await confirmar({
      titulo: "Apagar a conta?", mensagem: "Isso não pode ser desfeito.", botao: "Apagar" });
    if (sim) apagar.requestSubmit();
  });
  ligarFormulario(apagar, "/api/conta/apagar", async () => {
    await atualizarConta();
    location.hash = "#/entrar";
  });
}
