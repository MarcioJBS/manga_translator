# Manga Translator

Este projeto é para quem lê mangá em português e sofre com o fechamento constante das scans:
traduções que desaparecem, ou obras que simplesmente nunca foram traduzidas.

Por isso uso inteligência artificial para traduzir as páginas: o programa apaga o texto
original e escreve a tradução no lugar, em português do Brasil, no estilo das scans nacionais.

Para mim, a utilidade é baixar as obras que eu quero de forma fácil e automática e guardá-las
no meu computador, para ler quando quiser. Fique à vontade para baixar, usar e alterar como achar melhor.

## Duas partes, uma pasta em comum

```
app/                 Tobi Manga's: leitor, MangaDex (favoritos, histórico, downloads) e hosts
tradutor/            Gemini + limpeza + tipografia: só lê originais/ e escreve traduzidas_ptbr/
capitulos_baixados/  a pasta que as duas partes compartilham (fora do GitHub)
```

O app não importa nada do tradutor: quando precisa traduzir, chama
`tradutor/traduzir_pasta.py` como um programa separado, passando a pasta do mangá. O
tradutor também funciona sozinho, sobre qualquer pasta no formato
`<mangá>/Cap N/{originais,traduzidas_ptbr}`, com nomes de arquivo iguais.
(Única exceção: a janela antiga `tradutor/main.py` usa o downloader do MangaDex que está em `app/`.)

## Como o tradutor funciona

1. **Detecção e tradução** (`tradutor/translator.py`): o Gemini lê a página e devolve
   cada balão com a posição e a tradução.
2. **Limpeza** (`limpeza.py`, `balao.py`): o texto original sai do balão; o que fica
   sobre o desenho é reconstruído com LaMa (inpainting).
3. **Tipografia** (`tipografia.py`): a tradução é encaixada no formato do balão, com
   linhas balanceadas e hifenização.

Cada página guarda os passos intermediários em `traduzidas_ptbr/etapas/`
(imagem limpa + JSON com as traduções), então dá para corrigir um texto no JSON e
gerar a página de novo sem chamar a API.

## Instalação

```bat
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

Para usar a GPU no LaMa, instale o PyTorch com CUDA seguindo https://pytorch.org.

Crie `tradutor/gemini_keys.txt` com uma chave da API do Gemini por linha
(o arquivo não vai para o repositório). Para o MangaDex (favoritos e histórico),
copie `app/mangadex_conta.exemplo.txt` para `app/mangadex_conta.txt` e preencha.

### Reserva do Groq (opcional)

Vem **desligada**: sem cota no Gemini, o programa espera ela voltar. Se você preferir que a
tradução continue pelo Groq, mude `usar_groq` para `True` em `tradutor/config.py`.
Um detector local acha os textos, o `qwen3.8-27b` lê e o `gpt-oss-120b` revisa o português.
A qualidade é um pouco inferior à do Gemini e o limite gratuito é pequeno; as páginas feitas
assim ficam marcadas com `"motor": "groq"` em `traduzidas_ptbr/etapas/`. Para ligar:

1. Crie `tradutor/groq_keys.txt` com uma chave por linha (não vai para o repositório).
2. Baixe `detector.onnx` (168 MB, Apache-2.0) de
   [ogkalu/comic-text-and-bubble-detector](https://huggingface.co/ogkalu/comic-text-and-bubble-detector)
   para `tradutor/modelos/`.

As páginas enviadas ao Groq saem do seu computador, assim como as enviadas ao Gemini.

## Uso

Abra o **Tobi Manga's** (`ler.bat`; no futuro, o `.exe`). Tudo é feito dentro do app, em janela
própria (Edge ou Chrome):

- **Biblioteca** (os mangás baixados, Favoritos, Ler depois e suas listas), histórico e conquistas, página de cada mangá e leitor em página única ou
  cascata (tecla T troca entre a tradução e o original).
- **Início:** o catálogo do Tsundoku, AstraToons, VegiToons e Manga Livre, com busca por nome e
  botão para baixar a obra sem precisar copiar o link.
- **Guia Downloads:** o botão **+** recebe o link da obra (MangaDex, AstraToons, Tsundoku, VegiToons ou Manga Livre),
  baixa os capítulos com progresso e, no MangaDex, pode traduzir no fim. Dá para
  pausar, continuar e tirar da lista (os arquivos baixados ficam).
- **Traduzir:** na página do mangá, o botão **Traduzir** deixa escolher os capítulos que faltam;
  o progresso e o pausar aparecem na guia Downloads. Uma tradução por vez.

As páginas ficam em `capitulos_baixados/<mangá>/Cap N/originais` e `.../traduzidas_ptbr`,
com os mesmos nomes de arquivo.

<details>
<summary>Linha de comando (avançado)</summary>

- Baixar do MangaDex: `python app/baixar_serie.py <ID_DO_MANGA> [a partir do cap] [--idioma pt-br] [--traduzir]`
- Baixar de hosts: `python app/baixar_host.py <endereço da obra> [--caps 1-10]`
- Traduzir uma pasta ou um capítulo: `python tradutor/traduzir_pasta.py "capitulos_baixados/<mangá>" [--cap "Cap 2"]`
  (no plano gratuito do Gemini, quando a cota diária acaba em todas as chaves, ele espera a
  cota renovar e segue sozinho)
- Páginas soltas: `python tradutor/teste_paginas.py pagina1.jpg pagina2.jpg`
- Janela antiga do tradutor: `iniciar.bat`

</details>

### Personagens da série

Crie `capitulos_baixados/<mangá>/personagens.txt` com um personagem por linha
(nome, gênero, papel). A lista vai junto com cada página para o tradutor manter
o gênero e a grafia dos nomes. Linhas que começam com `#` são ignoradas.

```
Koube Hitoshi: menino, protagonista. Sempre "O KOUBE", "ELE".
Saati (Namba Saati): menina. Sempre "A SAATI", "ELA".
```

## Licença

Código sob a licença MIT (arquivo `LICENSE`). Os capítulos baixados e as traduções
são das respectivas obras e não fazem parte do repositório.

## Fonte

Comic Neue Bold (licença SIL Open Font License, em `tradutor/fontes/OFL.txt`).
