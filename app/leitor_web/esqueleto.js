// Skeletons de carregamento: o desenho da tela em blocos, no lugar do conteúdo que ainda não chegou.
// Usam as mesmas classes das telas reais, para nada pular quando os dados aparecem.

const bloco = (classe) => `<span class="esqueleto ${classe}"></span>`;
const repetir = (n, html) => html.repeat(n);
const carregando = (html) =>
  `<div role="status" aria-busy="true" aria-label="Carregando…">${html}</div>`;

const titulo = bloco("sk-titulo");

export const esqueletoGrade = (n = 12) => carregando(`<div class="grade">${repetir(n, `<div class="cartao">
    <div class="capa esqueleto"></div>${bloco("sk-texto")}${bloco("sk-texto curto")}
  </div>`)}</div>`);

export const esqueletoLinhas = (n = 4) => carregando(`<div class="linhas">${repetir(n, `<div class="linha">
    ${bloco("sk-miniatura")}<div class="meio">${bloco("sk-texto")}${bloco("sk-texto curto")}</div>
  </div>`)}</div>`);

const esqueletoCapitulos = (n = 8) => `<div class="capitulos">${repetir(n,
  `<div class="cap">${bloco("sk-ponto")}${bloco("sk-texto curto")}</div>`)}</div>`;

const esqueletoObra = () => carregando(`<section class="obra">
    <div class="obra-topo"><div class="capa esqueleto"></div>
      <div class="sk-obra-texto">${bloco("sk-nome")}${bloco("sk-texto curto")}</div></div>
    <div class="acoes sk-acoes">${bloco("sk-botao")}${bloco("sk-botao")}</div>
  </section>
  ${titulo}${esqueletoCapitulos()}`);

const esqueletoConquistas = () => carregando(`${bloco("sk-nivel")}${titulo}
  <div class="emblemas">${repetir(8, bloco("sk-emblema"))}</div>`);

const TELAS = {
  inicio: () => titulo + esqueletoGrade(),
  biblioteca: () => titulo + esqueletoGrade(),
  mangadex: () => titulo + esqueletoGrade(),
  hosts: () => titulo + esqueletoGrade(),
  historico: () => titulo + esqueletoLinhas(),
  novidades: () => titulo + esqueletoLinhas(),
  downloads: () => titulo + esqueletoLinhas(),
  manga: esqueletoObra,
  obra: esqueletoObra,
  online: esqueletoObra,
  conquistas: esqueletoConquistas,
};

export const esqueletoTela = (nome) => (TELAS[nome] || TELAS.inicio)();
