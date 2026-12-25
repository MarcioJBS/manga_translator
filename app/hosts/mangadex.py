"""MangaDex (mangadex.org) como site do Início: só o que está em português e não é adulto.

Usa a API pública. A obra é identificada pelo UUID (mangadex.org/title/<uuid>).
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

import requests

from hosts.base import Capitulo, Detalhe, ErroHost, Host, Obra, eh_adulto, recusar_adulto
from mangadex_info import CAPAS_URL, montar_info, nome_capa, url_capa

API = "https://api.mangadex.org"
IDIOMA = "pt-br"
CLASSIFICACOES = ["safe", "suggestive"]   # "erotica" e "pornographic" ficam de fora
POR_PAGINA = 24
POR_PEDIDO = 500          # máximo do /feed
MAX_CAPITULOS = 3000
TIPOS_DE_CAPA = ("image/jpeg", "image/png", "image/webp", "image/gif")
_ARQUIVO_CAPA = re.compile(r"[\w-]+\.(?:jpe?g|png|gif|webp)\.512\.jpg", re.I)
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _liberada(dado: dict) -> bool:
    return (dado.get("attributes") or {}).get("contentRating") in CLASSIFICACOES


def _nome_capitulo(volume: str | None, numero: str | None, titulo: str | None) -> str:
    nome = f"Capítulo {numero}" if numero else (titulo or "Capítulo único")
    return f"Vol. {volume} - {nome}" if volume else nome


def _numero(texto: str | None) -> float | None:
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


class MangaDex(Host):
    nome = "MangaDex"
    url = "https://mangadex.org"
    intervalo = 0.25          # o limite da API é de 5 pedidos por segundo

    def __init__(self) -> None:
        super().__init__()
        self.sessao.headers["User-Agent"] = "TobiMangas/1.0"   # o MangaDex recusa quem imita navegador

    def cabecalhos_imagem(self) -> dict:
        return {}

    def capa(self, obra_id: str, arquivo: str) -> tuple[bytes, str] | None:
        """(bytes, tipo) da miniatura de uma capa. O MangaDex não entrega a imagem a um navegador
        em outro site, então quem busca é o app."""
        if not _UUID.fullmatch(obra_id) or not _ARQUIVO_CAPA.fullmatch(arquivo):
            return None
        try:
            resp = self.sessao.get(f"{CAPAS_URL}/{obra_id}/{arquivo}", timeout=30)
            resp.raise_for_status()
        except requests.RequestException:
            return None
        tipo = resp.headers.get("content-type", "").split(";")[0]
        return (resp.content, tipo) if tipo in TIPOS_DE_CAPA else None

    def obra_do_link(self, url: str) -> str:
        partes = [p for p in urlparse(url).path.split("/") if p]
        if len(partes) > 1 and partes[0] == "title" and _UUID.fullmatch(partes[1]):
            return partes[1]
        raise ErroHost("Cole o endereço da obra (mangadex.org/title/...).")

    def _api(self, caminho: str, **params) -> dict:
        try:
            dados = self.get(API + caminho, **params).json()
        except ValueError as e:
            raise ErroHost(f"{self.nome} mudou o formato das respostas.") from e
        if not isinstance(dados, dict):
            raise ErroHost(f"{self.nome} mudou o formato das respostas.")
        return dados

    def listar(self, pagina: int = 1, busca: str = "") -> list[Obra]:
        if busca:
            return self._obras(pagina, {"title": busca, "order[relevance]": "desc"})
        return self._obras(pagina, {"order[latestUploadedChapter]": "desc"})

    def listar_genero(self, chave: str, pagina: int = 1) -> list[Obra]:
        if not _UUID.fullmatch(chave):
            raise ErroHost("Esse gênero não existe no MangaDex.")
        return self._obras(pagina, {"includedTags[]": [chave], "order[followedCount]": "desc"})

    def _obras(self, pagina: int, filtro: dict) -> list[Obra]:
        dados = self._api("/manga", **{
            "limit": POR_PAGINA, "offset": (pagina - 1) * POR_PAGINA, "includes[]": ["cover_art"],
            "availableTranslatedLanguage[]": [IDIOMA], "hasAvailableChapters": "true",
            "contentRating[]": CLASSIFICACOES, **filtro})
        obras = []
        for dado in dados.get("data") or []:
            info = montar_info(dado)
            if _liberada(dado) and not eh_adulto(info["titulo"]):
                capa = nome_capa(dado.get("relationships") or [])
                obras.append(Obra(id=dado["id"], titulo=info["titulo"],
                                  capa=url_capa(dado["id"], capa) if capa else ""))
        return obras

    def detalhes(self, obra_id: str) -> Detalhe:
        if not _UUID.fullmatch(obra_id):
            raise ErroHost("Obra do MangaDex é identificada por um código próprio.")
        dado = self._api(f"/manga/{obra_id}", **{"includes[]": ["author", "cover_art"]}).get("data") or {}
        info = montar_info(dado)
        if not info["titulo"]:
            raise ErroHost("MangaDex mudou o formato da obra.")
        recusar_adulto(info["titulo"], *info["tags"])
        if not _liberada(dado):
            raise ErroHost("Essa obra é marcada como adulta, e o Tobi Manga's não baixa esse tipo de conteúdo.")
        atributos = dado.get("attributes") or {}
        # montar_info devolve as tags traduzidas na mesma ordem em que a API manda
        ids = [t["id"] for t in atributos.get("tags") or []
               if (t.get("attributes") or {}).get("name", {}).get("en")]
        capa = info["capa_mangadex"]
        return Detalhe(id=obra_id, titulo=info["titulo"], capa=url_capa(obra_id, capa) if capa else "",
                       descricao=info["descricao"], tags=info["tags"], status=atributos.get("status") or "",
                       capitulos=self._capitulos(obra_id), chaves=dict(zip(info["tags"], ids)))

    def _capitulos(self, obra_id: str) -> list[Capitulo]:
        """Em ordem; quando vários grupos traduziram o mesmo capítulo, fica um só."""
        capitulos: dict[str, Capitulo] = {}
        for inicio in range(0, MAX_CAPITULOS, POR_PEDIDO):
            dados = self._api(f"/manga/{obra_id}/feed", **{
                "limit": POR_PEDIDO, "offset": inicio, "translatedLanguage[]": [IDIOMA],
                "contentRating[]": CLASSIFICACOES, "includeExternalUrl": 0,
                "order[volume]": "asc", "order[chapter]": "asc"})
            for dado in dados.get("data") or []:
                a = dado.get("attributes") or {}
                if a.get("externalUrl") or not a.get("pages"):
                    continue
                numero = a.get("chapter")
                capitulos.setdefault(numero or dado["id"], Capitulo(
                    numero=_numero(numero), nome=_nome_capitulo(a.get("volume"), numero, a.get("title")),
                    url=f"{self.url}/chapter/{dado['id']}"))
            if inicio + POR_PEDIDO >= int(dados.get("total") or 0):
                break
        # "sem volume" vem no começo da ordem do MangaDex: reordena pelo número
        return sorted(capitulos.values(), key=lambda c: -1 if c.numero is None else c.numero)

    def paginas(self, capitulo: Capitulo) -> list[str]:
        ident = capitulo.url.removeprefix(f"{self.url}/chapter/")
        if not _UUID.fullmatch(ident):
            raise ErroHost("Endereço de capítulo fora do MangaDex.")
        dados = self._api(f"/at-home/server/{ident}")
        capitulo_api = dados.get("chapter") or {}
        base, pasta, arquivos = dados.get("baseUrl"), capitulo_api.get("hash"), capitulo_api.get("data")
        if not base or not pasta or not arquivos:
            raise ErroHost("Este capítulo não tem páginas no MangaDex.")
        return [f"{base}/data/{pasta}/{arquivo}" for arquivo in arquivos]
