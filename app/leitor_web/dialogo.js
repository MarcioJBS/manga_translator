// Caixas de pergunta e de aviso do app, no lugar de confirm() e alert() do navegador
// (que mostram o endereço "127.0.0.1:8765 diz" no topo).

function abrir({ titulo, mensagem, botao, cancelar }) {
  const janela = document.createElement("dialog");
  janela.className = "caixa";
  janela.setAttribute("aria-labelledby", "caixa-titulo");
  janela.setAttribute("aria-describedby", "caixa-mensagem");
  janela.innerHTML = `
    <form method="dialog">
      <h3 id="caixa-titulo"></h3>
      <p id="caixa-mensagem"></p>
      <div class="caixa-botoes">
        ${cancelar ? `<button class="botao contorno mini" value="">Cancelar</button>` : ""}
        <button class="botao primario mini" value="sim" autofocus></button>
      </div>
    </form>`;
  // textContent: o título de um mangá vem de um site e não pode virar HTML
  janela.querySelector("h3").textContent = titulo;
  janela.querySelector("p").textContent = mensagem;
  janela.querySelector("[value=sim]").textContent = botao;
  document.body.append(janela);
  return new Promise((resolver) => {
    janela.addEventListener("close", () => {
      janela.remove();
      resolver(janela.returnValue === "sim");   // Esc fecha sem valor: não confirma
    }, { once: true });
    janela.showModal();
  });
}

export const confirmar = ({ titulo, mensagem, botao }) =>
  abrir({ titulo, mensagem, botao, cancelar: true });

export const avisar = (mensagem) =>
  abrir({ titulo: "Tobi Manga's", mensagem, botao: "Entendi", cancelar: false });
