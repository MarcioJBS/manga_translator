"""Manga Livre (mangalivre.to) — site WordPress no tema Madara."""
from __future__ import annotations

import re
from urllib.parse import urlparse

from bs4 import BeautifulSoup

from hosts.base import Capitulo, Detalhe, ErroHost, Host, Obra, chaves_dos_links, eh_adulto, numero_do_capitulo, recusar_adulto


_GENERO = re.compile(r"/genero/([^/]+)/?$")


def _imagem(elemento) -> str:
    """O tema adia o carregamento: o endereço pode estar em data-src em vez de src."""
    if elemento is None:
        return ""
    return (elemento.get("data-src") or elemento.get("src") or "").strip()


class MangaLivre(Host):
    nome = "Manga Livre"
    url = "https://mangalivre.to"
    intervalo = 1.0

    def _sopa(self, url: str, **params) -> BeautifulSoup:
        return BeautifulSoup(self.get(url, **params).text, "html.parser")

    def obra_do_link(self, url: str) -> str:
        partes = [p for p in urlparse(url).path.split("/") if p]
        if len(partes) < 2 or partes[0] != "manga":
            raise ErroHost("Cole o endereço da obra (mangalivre.to/manga/...).")
        return partes[1]

    def listar(self, pagina: int = 1, busca: str = "") -> list[Obra]:
        caminho = f"{self.url}/page/{pagina}/" if pagina > 1 else f"{self.url}/"
        if busca:
            cartoes = self._sopa(caminho, s=busca, post_type="wp-manga").select(".c-tabs-item__content")
        else:
            caminho = f"{self.url}/manga/page/{pagina}/" if pagina > 1 else f"{self.url}/manga/"
            cartoes = self._sopa(caminho, m_orderby="latest").select(".page-item-detail")
        return self._obras(cartoes)

    def listar_genero(self, chave: str, pagina: int = 1) -> list[Obra]:
        caminho = f"{self.url}/genero/{chave}/" + (f"page/{pagina}/" if pagina > 1 else "")
        return self._obras(self._sopa(caminho, m_orderby="latest").select(".page-item-detail"))

    def _obras(self, cartoes) -> list[Obra]:
        obras = []
        for cartao in cartoes:
            link = cartao.select_one(".post-title a[href]")
            if link is None:
                continue
            titulo = link.get_text(strip=True)
            generos = [a.get_text(strip=True) for a in cartao.select(".mg_genres a")]
            if not eh_adulto(titulo, *generos):
                obras.append(Obra(id=self.obra_do_link(link["href"]), titulo=titulo,
                                  capa=_imagem(cartao.find("img"))))
        return obras

    def detalhes(self, obra_id: str) -> Detalhe:
        endereco = f"{self.url}/manga/{obra_id}/"
        sopa = self._sopa(endereco)
        titulo = sopa.select_one(".post-title h1")
        if titulo is None:
            raise ErroHost("Manga Livre mudou o formato da página da obra.")
        for selo in titulo.select("span"):     # "HOT", "NEW"... vêm dentro do título
            selo.decompose()
        nome = titulo.get_text(strip=True)
        resumo = sopa.select_one(".description-summary")
        descricao = resumo.get_text(" ", strip=True) if resumo else ""
        generos = [a.get_text(strip=True) for a in sopa.select(".genres-content a")]
        recusar_adulto(nome, descricao, *generos)
        status = next((i.select_one(".summary-content").get_text(strip=True)
                       for i in sopa.select(".post-status .post-content_item")
                       if "status" in i.get_text().lower() and i.select_one(".summary-content")), "")
        return Detalhe(id=obra_id, titulo=nome, capa=_imagem(sopa.select_one(".summary_image img")),
                       descricao=descricao, tags=generos, status=status, capitulos=self._capitulos(endereco),
                       chaves=chaves_dos_links(sopa.select(".genres-content a"), _GENERO))

    def _capitulos(self, endereco: str) -> list[Capitulo]:
        sopa = BeautifulSoup(self.post(endereco + "ajax/chapters/").text, "html.parser")
        capitulos = []
        for li in reversed(sopa.select("li.wp-manga-chapter")):   # o site lista do último para o primeiro
            link = li.find("a", href=True)
            if link is None or "premium-block" in (li.get("class") or []):
                continue
            nome = link.get_text(" ", strip=True)
            capitulos.append(Capitulo(numero=numero_do_capitulo(nome), nome=nome, url=link["href"]))
        return capitulos

    def paginas(self, capitulo: Capitulo) -> list[str]:
        if not capitulo.url.startswith(self.url + "/"):
            raise ErroHost("Endereço de capítulo fora do Manga Livre.")
        sopa = self._sopa(capitulo.url)
        imagens = [_imagem(i) for i in sopa.select(".reading-content img")]
        imagens = [i for i in imagens if i.startswith("http")]
        if not imagens:
            raise ErroHost("Este capítulo não tem imagens (é uma novel, ou está bloqueado no site).")
        return imagens
