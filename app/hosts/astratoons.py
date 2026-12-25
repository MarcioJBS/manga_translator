"""AstraToons (astratoons.com) — site próprio, páginas HTML."""
from __future__ import annotations

import re

from bs4 import BeautifulSoup

from hosts.base import Capitulo, Detalhe, ErroHost, Host, Obra, chaves_dos_links, numero_do_capitulo

MAX_PAGINAS_CAPITULOS = 100      # 25 capítulos por página: até 2.500 capítulos
_GENERO = re.compile(r"[?&]genero=([^&#]+)")
_SLUG = re.compile(r"^/([^/]+)/$")
_CAPITULO = re.compile(r"^/manga/[^/]+/capitulo/[^/]+/$")
_PAGINA_LEITOR = re.compile(r"^p[áa]gina\s+\d+", re.I)


class AstraToons(Host):
    nome = "AstraToons"
    url = "https://astratoons.com"
    intervalo = 0.5          # o site aceita 2 acessos por segundo

    def listar(self, pagina: int = 1, busca: str = "") -> list[Obra]:
        return self._cartoes({"page": pagina, **({"q": busca} if busca else {})})

    def listar_genero(self, chave: str, pagina: int = 1) -> list[Obra]:
        return self._cartoes({"page": pagina, "genero": chave})

    def _cartoes(self, params: dict) -> list[Obra]:
        sopa = BeautifulSoup(self.get(f"{self.url}/manga/todos/", **params).text, "html.parser")
        obras, vistos = [], set()
        for artigo in sopa.select("article"):
            link = artigo.find("a", href=_SLUG)
            if not link or link["href"] in vistos:
                continue
            vistos.add(link["href"])
            img = link.find("img")
            obras.append(Obra(id=_SLUG.match(link["href"]).group(1), titulo=(link.get("title") or "").strip(),
                              capa=img.get("src", "") if img else ""))
        return obras

    def detalhes(self, obra_id: str) -> Detalhe:
        sopa = BeautifulSoup(self.get(f"{self.url}/{obra_id}/").text, "html.parser")
        if sopa.h1 is None:
            raise ErroHost("AstraToons mudou o formato da página da obra.")
        titulo = sopa.h1.get_text(strip=True)
        capa = next((i.get("src", "") for i in sopa.select("img") if (i.get("alt") or "").endswith("Capa")), "")
        tags = list(dict.fromkeys(a.get_text(strip=True) for a in sopa.select('a[href*="genero"]')))
        descricao = max((p.get_text(" ", strip=True) for p in sopa.select("main p")), key=len, default="")
        capitulos = self._capitulos(obra_id, sopa)
        return Detalhe(id=obra_id, titulo=titulo, capa=capa, descricao=descricao, tags=tags,
                       capitulos=capitulos,
                       chaves=chaves_dos_links(sopa.select('a[href*="genero"]'), _GENERO))

    def _capitulos(self, obra_id: str, sopa: BeautifulSoup) -> list[Capitulo]:
        achados: dict[str, Capitulo] = {}
        pagina = 1
        while True:
            for a in sopa.select("a[data-link-cap]"):
                href = a.get("href", "")
                if _CAPITULO.match(href) and href not in achados:
                    nome = a.get_text(" ", strip=True).split("  ")[0]
                    numero = numero_do_capitulo(href.rstrip("/").rsplit("/", 1)[-1]) \
                        or numero_do_capitulo(nome)
                    achados[href] = Capitulo(numero=numero, nome=f"Capítulo {numero:g}" if numero else nome,
                                             url=self.url + href)
            pagina += 1
            if pagina > MAX_PAGINAS_CAPITULOS or f"?page={pagina}" not in str(sopa):
                break
            sopa = BeautifulSoup(self.get(f"{self.url}/{obra_id}/", page=pagina).text, "html.parser")
        return sorted(achados.values(), key=lambda c: c.numero if c.numero is not None else -1)

    def paginas(self, capitulo: Capitulo) -> list[str]:
        if not capitulo.url.startswith(self.url):
            raise ErroHost("Endereço de capítulo fora do AstraToons.")
        sopa = BeautifulSoup(self.get(capitulo.url).text, "html.parser")
        if sopa.title and "Bloqueado" in sopa.title.get_text():
            raise ErroHost("Capítulo bloqueado no AstraToons (só para VIP ou com moedas).")
        return [i.get("src") or i.get("data-src") for i in sopa.select("img")
                if _PAGINA_LEITOR.match(i.get("alt") or "") and (i.get("src") or i.get("data-src"))]
