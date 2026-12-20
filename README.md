# Manga Translator

Baixa capítulos do MangaDex e traduz as páginas do inglês para o português do Brasil,
apagando o texto original e escrevendo a tradução no lugar, no estilo das scans nacionais.

## Como funciona

1. **Detecção e tradução** (`translator.py`): o Gemini lê a página e devolve cada balão
   com a posição e a tradução.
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

Crie `gemini_keys.txt` na pasta do projeto com uma chave da API do Gemini por linha
(o arquivo não vai para o repositório).

## Uso

- **Janela:** `iniciar.bat` — cole o link do capítulo do MangaDex.
- **Série inteira:** `python traduzir_serie.py <ID_DO_MANGA> [a partir do cap]`
  — baixa e traduz os capítulos em ordem e continua de onde parou. No plano gratuito
  do Gemini, quando a cota diária acaba em todas as chaves, ele espera a cota
  renovar e segue sozinho.
- **Ler os capítulos:** `ler.bat` — abre o leitor numa janela própria (Edge ou Chrome),
  com biblioteca, histórico, página de cada mangá e leitor em página única ou cascata
  (tecla T troca entre a tradução e o original). Capa, descrição e tags vêm de
  `capa.jpg` e `info.json` na pasta do mangá, se existirem.
- **Páginas soltas:** `python teste_paginas.py pagina1.jpg pagina2.jpg`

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

Comic Neue Bold (licença SIL Open Font License, em `fontes/OFL.txt`).
