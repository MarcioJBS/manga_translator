"""MangaDex (mangadex.org) como site do Início. Aceita obras adultas, menos as que envolvem menores.

Idiomas, filtros e bloqueios vêm das Configurações do app (preferencias.py).

Usa a API pública. A obra é identificada pelo UUID (mangadex.org/title/<uuid>).
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

import requests

import preferencias
from hosts.base import Capitulo, Detalhe, ErroHost, Host, Obra
from mangadex_info import CAPAS_URL, TAGS_PT, montar_info, nome_capa, url_capa

API = "https://api.mangadex.org"
CLASSIFICACOES = list(preferencias.CLASSIFICACOES)
ADULTAS = ("erotica", "pornographic")
ORDENS = {
    "relevancia": ("order[relevance]", "desc"), "recentes": ("order[latestUploadedChapter]", "desc"),
    "populares": ("order[followedCount]", "desc"), "nota": ("order[rating]", "desc"),
    "novos": ("order[createdAt]", "desc"), "ano": ("order[year]", "desc"), "titulo": ("order[title]", "asc"),
}
SITUACOES = ("ongoing", "completed", "hiatus", "cancelled")
DEMOGRAFIAS = ("shounen", "shoujo", "seinen", "josei")
ROMANIZADOS = ("ja-ro", "ko-ro", "zh-ro")
TEMAS_RECUSADOS = frozenset({"Loli", "Shota"})   # nunca aparecem, em nenhuma classificação
# numa obra adulta, qualquer sinal de personagem menor de idade também recusa
_MENOR = re.compile(r"\bloli|\bshota|colegial|school\s?(girl|boy)|(high|middle|elementary) school|"
                    r"ensino (m[ée]dio|fundamental)|\b1[0-7]\s?(anos|years?[ -]old)", re.I)
POR_PEDIDO = 500          # máximo do /feed
MAX_CAPITULOS = 3000
TIPOS_DE_CAPA = ("image/jpeg", "image/png", "image/webp", "image/gif")
_ARQUIVO_CAPA = re.compile(r"[\w-]+\.(?:jpe?g|png|gif|webp)\.512\.jpg", re.I)
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _liberada(dado: dict) -> bool:
    a = dado.get("attributes") or {}
    temas = {((t.get("attributes") or {}).get("name") or {}).get("en") for t in a.get("tags") or []}
    if a.get("contentRating") not in CLASSIFICACOES or temas & TEMAS_RECUSADOS:
        return False
    if a.get("contentRating") not in ADULTAS:
        return True
    textos = [a.get("title") or {}, a.get("description") or {}, *(a.get("altTitles") or [])]
    return "School Life" not in temas and not any(_MENOR.search(v or "") for d in textos for v in d.values())


def _nome_capitulo(volume: str | None, numero: str | None, titulo: str | None) -> str:
    nome = f"Capítulo {numero}" if numero else (titulo or "Capítulo único")
    return f"Vol. {volume} - {nome}" if volume else nome


def _titulo(atributos: dict, base: str, preferencia: str) -> str:
    """O título no formato escolhido nas Configurações; sem ele, o de sempre."""
    idiomas = {"portugues": ("pt-br", "pt"), "original": ROMANIZADOS, "ingles": ("en",)}.get(preferencia, ())
    nomes = [atributos.get("title") or {}, *(atributos.get("altTitles") or [])]
    return next((n[i] for i in idiomas for n in nomes if n.get(i)), base)


def _bloqueado(relacoes: list[dict], grupos: set[str], uploaders: set[str]) -> bool:
    for rel in relacoes:
        atributos = rel.get("attributes") or {}
        if rel.get("type") == "scanlation_group" and str(atributos.get("name", "")).casefold() in grupos:
            return True
        if rel.get("type") == "user" and str(atributos.get("username", "")).casefold() in uploaders:
            return True
    return False


def _escolhas(valores, validos) -> list[str]:
    return [v for v in valores or [] if v in validos]


def _numero(texto: str | None) -> float | None:
    try:
        return float(texto)
    except (TypeError, ValueError):
        return None


class MangaDex(Host):
    nome = "MangaDex"
    aceita_adulto = True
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
        return self.filtrar(pagina, busca, {})

    def listar_genero(self, chave: str, pagina: int = 1) -> list[Obra]:
        if not _UUID.fullmatch(chave):
            raise ErroHost("Esse gênero não existe no MangaDex.")
        return self.filtrar(pagina, "", {"tags": [chave], "ordem": "populares"})

    def filtrar(self, pagina: int, busca: str, filtros: dict) -> list[Obra]:
        """A busca avançada: o que não for um valor conhecido é ignorado."""
        prefs = preferencias.ler()
        ordem = filtros.get("ordem") if filtros.get("ordem") in ORDENS else ("relevancia" if busca else "recentes")
        campo, sentido = ORDENS[ordem]
        classificacoes = _escolhas(filtros.get("classificacao"), prefs.classificacoes) or list(prefs.classificacoes)
        pedidas = [t for t in filtros.get("tags") or [] if _UUID.fullmatch(t)]
        fora = [t for t in (*prefs.tags_bloqueadas, *(filtros.get("excluir") or []))
                if _UUID.fullmatch(t) and t not in pedidas]
        ano = str(filtros.get("ano") or "")
        consulta = {
            "title": busca, campo: sentido,
            "contentRating[]": classificacoes,
            "availableTranslatedLanguage[]": list(prefs.idiomas_capitulos),
            "originalLanguage[]": _escolhas(filtros.get("idiomas"), preferencias.IDIOMAS_ORIGINAIS)
            or list(prefs.idiomas_originais),
            "status[]": _escolhas(filtros.get("status"), SITUACOES),
            "publicationDemographic[]": _escolhas(filtros.get("demografia"), DEMOGRAFIAS),
            "includedTags[]": pedidas, "excludedTags[]": fora,
            "year": ano if ano.isdecimal() and len(ano) == 4 else "",
        }
        dados = self._api("/manga", **{
            "limit": prefs.por_pagina, "offset": (pagina - 1) * prefs.por_pagina, "includes[]": ["cover_art"],
            "hasAvailableChapters": "true", **{k: v for k, v in consulta.items() if v}})
        obras = []
        for dado in dados.get("data") or []:
            info = montar_info(dado)
            titulo = _titulo(dado.get("attributes") or {}, info["titulo"], prefs.titulo)
            if _liberada(dado):
                capa = nome_capa(dado.get("relationships") or [])
                obras.append(Obra(id=dado["id"], titulo=titulo, base=info["titulo"],
                                  capa=url_capa(dado["id"], capa) if capa else ""))
        return obras

    def generos(self) -> list[dict]:
        """Os gêneros e temas que a busca avançada aceita, com nome em português."""
        saida = []
        for dado in self._api("/manga/tag").get("data") or []:
            atributos = dado.get("attributes") or {}
            nome = (atributos.get("name") or {}).get("en", "")
            if nome and nome not in TEMAS_RECUSADOS:
                saida.append({"id": dado.get("id", ""), "nome": TAGS_PT.get(nome, nome),
                              "grupo": atributos.get("group", "")})
        return sorted(saida, key=lambda g: g["nome"].casefold())

    def detalhes(self, obra_id: str) -> Detalhe:
        if not _UUID.fullmatch(obra_id):
            raise ErroHost("Obra do MangaDex é identificada por um código próprio.")
        dado = self._api(f"/manga/{obra_id}", **{"includes[]": ["author", "cover_art"]}).get("data") or {}
        info = montar_info(dado)
        if not info["titulo"]:
            raise ErroHost("MangaDex mudou o formato da obra.")
        if not _liberada(dado):
            raise ErroHost("Essa obra não está disponível no Tobi Manga's.")
        atributos = dado.get("attributes") or {}
        # montar_info devolve as tags traduzidas na mesma ordem em que a API manda
        ids = [t["id"] for t in atributos.get("tags") or []
               if (t.get("attributes") or {}).get("name", {}).get("en")]
        capa = info["capa_mangadex"]
        titulo = _titulo(atributos, info["titulo"], preferencias.ler().titulo)
        return Detalhe(id=obra_id, titulo=titulo, base=info["titulo"], capa=url_capa(obra_id, capa) if capa else "",
                       descricao=info["descricao"], tags=info["tags"], status=atributos.get("status") or "",
                       capitulos=self._capitulos(obra_id), chaves=dict(zip(info["tags"], ids)))

    def _capitulos(self, obra_id: str) -> list[Capitulo]:
        """Em ordem; quando há várias traduções do mesmo capítulo, fica a do idioma preferido."""
        prefs = preferencias.ler()
        idiomas = prefs.idiomas_capitulos
        grupos = {n.casefold() for n in prefs.grupos_bloqueados}
        uploaders = {n.casefold() for n in prefs.uploaders_bloqueados}
        capitulos: dict[str, tuple[int, Capitulo]] = {}
        for inicio in range(0, MAX_CAPITULOS, POR_PEDIDO):
            dados = self._api(f"/manga/{obra_id}/feed", **{
                "limit": POR_PEDIDO, "offset": inicio, "translatedLanguage[]": list(idiomas),
                "contentRating[]": CLASSIFICACOES, "includeExternalUrl": 0,
                "includes[]": ["scanlation_group", "user"],
                "order[volume]": "asc", "order[chapter]": "asc"})
            for dado in dados.get("data") or []:
                a = dado.get("attributes") or {}
                if a.get("externalUrl") or not a.get("pages"):
                    continue
                if _bloqueado(dado.get("relationships") or [], grupos, uploaders):
                    continue
                numero, idioma = a.get("chapter"), a.get("translatedLanguage")
                posicao = idiomas.index(idioma) if idioma in idiomas else len(idiomas)
                chave = numero or dado["id"]
                if chave in capitulos and capitulos[chave][0] <= posicao:
                    continue
                nome = _nome_capitulo(a.get("volume"), numero, a.get("title"))
                if len(idiomas) > 1 and idioma:
                    nome = f"{nome} [{idioma}]"
                capitulos[chave] = (posicao, Capitulo(numero=_numero(numero), nome=nome,
                                                      url=f"{self.url}/chapter/{dado['id']}"))
            if inicio + POR_PEDIDO >= int(dados.get("total") or 0):
                break
        # "sem volume" vem no começo da ordem do MangaDex: reordena pelo número
        return sorted((c for _, c in capitulos.values()), key=lambda c: -1 if c.numero is None else c.numero)

    def paginas(self, capitulo: Capitulo) -> list[str]:
        ident = capitulo.url.removeprefix(f"{self.url}/chapter/")
        if not _UUID.fullmatch(ident):
            raise ErroHost("Endereço de capítulo fora do MangaDex.")
        prefs = preferencias.ler()
        dados = self._api(f"/at-home/server/{ident}", **({"forcePort443": "true"} if prefs.porta_443 else {}))
        capitulo_api = dados.get("chapter") or {}
        tipo, campo = ("data-saver", "dataSaver") if prefs.economia_dados else ("data", "data")
        base, pasta, arquivos = dados.get("baseUrl"), capitulo_api.get("hash"), capitulo_api.get(campo)
        if not base or not pasta or not arquivos:
            raise ErroHost("Este capítulo não tem páginas no MangaDex.")
        return [f"{base}/{tipo}/{pasta}/{arquivo}" for arquivo in arquivos]
