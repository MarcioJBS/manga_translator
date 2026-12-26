// O que é só desta tela e fica no navegador: tema, fundo, lista compacta, avisos,
// foto do usuário e os sites que você segue ("Meus grupos").

const CHAVE = "tobi.aparencia";
const FOTO = "tobi.foto";
const GRUPOS = "tobi.grupos";
export const PADRAO = Object.freeze({ tema: "escuro", ambiente: true, compacto: false, avisos: true });
export const TEMAS = [["escuro", "Escuro"], ["claro", "Claro"], ["sistema", "Do Windows"]];
const LADO_DA_FOTO = 256;

function ler(chave, padrao) {
  try {
    return JSON.parse(localStorage.getItem(chave)) ?? padrao;
  } catch (erro) {
    console.warn("Dado salvo inválido em", chave, erro);
    return padrao;
  }
}

export const aparencia = () => ({ ...PADRAO, ...ler(CHAVE, {}) });

export function aplicarAparencia() {
  const { tema, ambiente, compacto } = aparencia();
  const claro = tema === "claro"
    || (tema === "sistema" && window.matchMedia("(prefers-color-scheme: light)").matches);
  document.documentElement.dataset.tema = claro ? "claro" : "escuro";
  document.body.classList.toggle("sem-ambiente", !ambiente);
  document.body.classList.toggle("caps-compactos", compacto);
}

export function mudarAparencia(mudancas) {
  localStorage.setItem(CHAVE, JSON.stringify({ ...aparencia(), ...mudancas }));
  aplicarAparencia();
}

export function restaurarAparencia() {
  localStorage.removeItem(CHAVE);
  aplicarAparencia();
}

export const gruposSeguidos = () => {
  const salvos = ler(GRUPOS, []);
  return Array.isArray(salvos) ? salvos : [];
};

export function alternarGrupo(codigo) {
  const atuais = gruposSeguidos();
  const novos = atuais.includes(codigo) ? atuais.filter((c) => c !== codigo) : [...atuais, codigo];
  localStorage.setItem(GRUPOS, JSON.stringify(novos));
}

export const foto = () => localStorage.getItem(FOTO) || "";

export function tirarFoto() {
  localStorage.removeItem(FOTO);
}

// A imagem escolhida é cortada em quadrado e reduzida antes de guardar.
export async function guardarFoto(arquivo) {
  const imagem = await createImageBitmap(arquivo);
  const lado = Math.min(imagem.width, imagem.height);
  const tela = document.createElement("canvas");
  tela.width = tela.height = LADO_DA_FOTO;
  tela.getContext("2d").drawImage(imagem, (imagem.width - lado) / 2, (imagem.height - lado) / 2,
    lado, lado, 0, 0, LADO_DA_FOTO, LADO_DA_FOTO);
  localStorage.setItem(FOTO, tela.toDataURL("image/webp", 0.85));
}

aplicarAparencia();
window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", aplicarAparencia);
