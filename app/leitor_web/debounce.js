// Espera a digitação parar antes de agir. `cancelar()` descarta o que ainda não rodou.
export function debounce(acao, espera) {
  let relogio;
  const adiada = (...args) => {
    clearTimeout(relogio);
    relogio = setTimeout(() => acao(...args), espera);
  };
  adiada.cancelar = () => clearTimeout(relogio);
  return adiada;
}
