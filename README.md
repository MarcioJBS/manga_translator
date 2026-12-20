# Manga Translator

Baixa capítulos do MangaDex e traduz as páginas do inglês para o português do Brasil,
apagando o texto original e escrevendo a tradução no lugar, no estilo das scans nacionais.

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

## Uso

**App (Tobi Manga's)**
- **Abrir:** `ler.bat` — janela própria (Edge ou Chrome), com biblioteca, histórico,
  conquistas, página de cada mangá e leitor em página única ou cascata (tecla T troca
  entre a tradução e o original). Capa, descrição e tags vêm de `capa.jpg` e `info.json`.
- **Baixar do MangaDex:** `python app/baixar_serie.py <ID_DO_MANGA> [a partir do cap] [--idioma pt-br] [--traduzir]`
  — só baixa; com `--traduzir`, chama o tradutor no fim.
- **Baixar de hosts (Tsundoku, AstraToons):** `python app/baixar_host.py <endereço da obra> [--caps 1-10]`

**Tradutor**
- **Pasta inteira ou um capítulo:** `python tradutor/traduzir_pasta.py "capitulos_baixados/<mangá>" [--cap "Cap 2"]`
  — traduz o que falta e continua de onde parou. No plano gratuito do Gemini, quando a
  cota diária acaba em todas as chaves, ele espera a cota renovar e segue sozinho.
- **Janela antiga:** `iniciar.bat` — cole o link do capítulo do MangaDex.
- **Páginas soltas:** `python tradutor/teste_paginas.py pagina1.jpg pagina2.jpg`

As páginas ficam em `capitulos_baixados/<mangá>/Cap N/originais` e
`.../traduzidas_ptbr`, com os mesmos nomes de arquivo.

### Personagens da série

Crie `capitulos_baixados/<mangá>/personagens.txt` com um personagem por linha
(nome, gênero, papel). A lista vai junto com cada página para o tradutor manter
o gênero e a grafia dos nomes. Linhas que começam com `#` são ignoradas.

```
Koube Hitoshi: menino, protagonista. Sempre "O KOUBE", "ELE".
Saati (Namba Saati): menina. Sempre "A SAATI", "ELA".
```

## Fonte

Comic Neue Bold (licença SIL Open Font License, em `tradutor/fontes/OFL.txt`).
