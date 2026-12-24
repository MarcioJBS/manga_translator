// Controles "Anterior / Próxima" das listas. A página volta para a 1 quando a busca ou o filtro muda.
export const POR_PAGINA = 24;

const estados = new Map();   // tela -> { filtro, pagina }

export function paginaAtual(tela, filtro) {
  const estado = estados.get(tela);
  if (estado?.filtro === filtro) return estado.pagina;
  estados.set(tela, { filtro, pagina: 1 });
  return 1;
}

export function htmlPaginas(tela, { pagina, paginas, total }) {
  if (paginas <= 1) return "";
  const botao = (destino, rotulo, desligado) => `<button class="botao contorno mini"
    data-tela="${tela}" data-ir-pagina="${destino}" ${desligado ? "disabled" : ""}>${rotulo}</button>`;
  return `<nav class="paginas-host" aria-label="Páginas">
    ${botao(pagina - 1, "← Anterior", pagina <= 1)}
    <span class="sub">Página ${pagina} de ${paginas} · ${total} mangás</span>
    ${botao(pagina + 1, "Próxima →", pagina >= paginas)}
  </nav>`;
}

export function ligarPaginas(raiz, redesenhar) {
  raiz.querySelectorAll("[data-ir-pagina]").forEach((b) => b.addEventListener("click", () => {
    const tela = b.dataset.tela;
    estados.set(tela, { ...estados.get(tela), pagina: Number(b.dataset.irPagina) });
    redesenhar();
  }));
}
