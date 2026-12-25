"""Tsundoku Traduções (tsundoku.com.br) — site WordPress no modelo MangaThemesia."""
from __future__ import annotations

import json
import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from hosts.base import Capitulo, Detalhe, ErroHost, Host, Obra, chaves_dos_links, numero_do_capitulo

_LEITOR = re.compile(r"ts_reader\.run\((\{.*?\})\);", re.S)
_SLUG = re.compile(r"/manga/([^/]+)/?$")
_SLUG_DE_CAPITULO = re.compile(r"-cap(?:itulo)?-\d")
_GENERO = re.compile(r"/genres/([^/]+)/?$")
_FIM_DA_OBRA = re.compile(r"\s*[–—-]\s*(?=Cap)")   # "Nome – Cap. 01" separa obra e capítulo
MAX_CAPITULOS_SEGUIDOS = 500


class Tsundoku(Host):
    nome = "Tsundoku"
    url = "https://tsundoku.com.br"
    intervalo = 2.0          # o site aceita 1 acesso a cada 2 s

    def listar(self, pagina: int = 1, busca: str = "") -> list[Obra]:
        if busca:
            resp = self.get(f"{self.url}/page/{pagina}/", s=busca)
        else:
            resp = self.get(f"{self.url}/manga/", page=pagina, order="update")
        return self._cartoes(resp.text)

    def listar_genero(self, chave: str, pagina: int = 1) -> list[Obra]:
        caminho = f"{self.url}/genres/{chave}/" + (f"page/{pagina}/" if pagina > 1 else "")
        return self._cartoes(self.get(caminho).text)

    def _cartoes(self, html: str) -> list[Obra]:
        sopa = BeautifulSoup(html, "html.parser")
        obras = []
        for cartao in sopa.select(".listupd .bs .bsx"):
            link = cartao.find("a", href=True)
            slug = _SLUG.search(link["href"]) if link else None
            if not slug:
                continue
            img = cartao.find("img")
            tipo = cartao.select_one(".novelabel") or cartao.select_one(".type")
            obras.append(Obra(id=slug.group(1), titulo=(link.get("title") or link.get_text(strip=True)).strip(),
                              capa=(img.get("src") or img.get("data-src") or "") if img else "",
                              tipo=tipo.get_text(strip=True) if tipo else ""))
        return obras

    def obra_do_link(self, url: str) -> str:
        """Aceita também o link de um capítulo (tsundoku.com.br/<obra>-cap-01/), que não diz a obra:
        ela vem do link "todos os capítulos" da própria página do capítulo. Quando a obra saiu do
        catálogo mas os capítulos continuam no ar, o próprio capítulo identifica o download."""
        caminho = urlparse(url).path.strip("/")
        if not caminho or caminho.startswith("manga/"):
            return super().obra_do_link(url)
        html = self.get(url).text
        link = BeautifulSoup(html, "html.parser").select_one(".allc a[href]")
        achado = _SLUG.search(urlparse(link["href"]).path) if link else None
        if achado is None and _SLUG_DE_CAPITULO.search(caminho) and _LEITOR.search(html):
            return caminho
        if achado is None:
            raise ErroHost("Não descobri de qual obra é esse link. Cole o endereço da página da obra "
                           "(tsundoku.com.br/manga/...).")
        return achado.group(1)

    def detalhes(self, obra_id: str) -> Detalhe:
        try:
            return self._detalhes_da_pagina(obra_id)
        except ErroHost:
            if not _SLUG_DE_CAPITULO.search(obra_id):
                raise
            return self._detalhes_pelos_capitulos(obra_id)

    def _capitulo_solto(self, url: str) -> tuple[str, str, str, str]:
        """(nome da obra, capítulo, endereço do anterior, endereço do próximo) de uma página de capítulo."""
        html = self.get(url).text
        titulo = BeautifulSoup(html, "html.parser").select_one("h1.entry-title")
        leitor = _LEITOR.search(html)
        if titulo is None or leitor is None:
            raise ErroHost("Tsundoku mudou o formato da página do capítulo.")
        dados = json.loads(leitor.group(1))
        partes = _FIM_DA_OBRA.split(titulo.get_text(strip=True))
        nome = partes[-1] if len(partes) > 1 else partes[0]
        return (" - ".join(partes[:-1]) or partes[0], nome,
                dados.get("prevUrl") or "", dados.get("nextUrl") or "")

    def _detalhes_pelos_capitulos(self, obra_id: str) -> Detalhe:
        """Obra sem página própria: anda pelos botões anterior/próximo dos capítulos."""
        inicio = f"{self.url}/{obra_id}/"
        obra, nome, anterior, proximo = self._capitulo_solto(inicio)
        achados = {inicio: nome}
        for endereco, lado in ((anterior, 2), (proximo, 3)):   # posição do endereço na resposta
            while (endereco.startswith(self.url + "/") and endereco not in achados
                   and len(achados) < MAX_CAPITULOS_SEGUIDOS):
                pagina = self._capitulo_solto(endereco)
                achados[endereco] = pagina[1]
                endereco = pagina[lado]
        capitulos = sorted((Capitulo(numero=numero_do_capitulo(n), nome=n, url=u) for u, n in achados.items()),
                           key=lambda c: -1 if c.numero is None else c.numero)
        return Detalhe(id=obra_id, titulo=obra, capa="", descricao="", capitulos=capitulos)

    def _detalhes_da_pagina(self, obra_id: str) -> Detalhe:
        sopa = BeautifulSoup(self.get(f"{self.url}/manga/{obra_id}/").text, "html.parser")
        titulo = sopa.select_one("h1.entry-title")
        if titulo is None:
            raise ErroHost("Tsundoku mudou o formato da página da obra.")
        capa = sopa.select_one(".thumb img")
        descricao = sopa.select_one(".entry-content[itemprop=description]") or sopa.select_one(".entry-content")
        status = next((i.get_text(" ", strip=True).split(" ", 1)[-1] for i in sopa.select(".tsinfo .imptdt")
                       if i.get_text(strip=True).lower().startswith("status")), "")
        capitulos = []
        for li in reversed(sopa.select("#chapterlist li")):
            link = li.find("a", href=True)
            if not link:
                continue
            nome = (li.get("data-num") or link.get_text(" ", strip=True)).strip()
            capitulos.append(Capitulo(numero=numero_do_capitulo(nome), nome=nome, url=link["href"]))
        return Detalhe(id=obra_id, titulo=titulo.get_text(strip=True),
                       capa=(capa.get("src") or "") if capa else "",
                       descricao=descricao.get_text(" ", strip=True) if descricao else "",
                       tags=[a.get_text(strip=True) for a in sopa.select(".mgen a")],
                       status=status, capitulos=capitulos,
                       chaves=chaves_dos_links(sopa.select(".mgen a"), _GENERO))

    def paginas(self, capitulo: Capitulo) -> list[str]:
        if not capitulo.url.startswith(self.url):
            raise ErroHost("Endereço de capítulo fora do Tsundoku.")
        html = self.get(capitulo.url).text
        achado = _LEITOR.search(html)
        if achado:
            fontes = json.loads(achado.group(1)).get("sources") or []
            if fontes and fontes[0].get("images"):
                return list(fontes[0]["images"])
        # reserva: imagens soltas na área de leitura, sem logos/ícones do site
        imagens = [i.get("src") for i in BeautifulSoup(html, "html.parser").select("#readerarea img")
                   if i.get("src") and "Logo" not in i.get("src")]
        if not imagens:
            raise ErroHost("Este capítulo não tem imagens (provavelmente é uma novel, só texto).")
        return imagens
