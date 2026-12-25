"""VegiToons (vegitoons.black) — o site monta as páginas a partir de uma API aberta, que é lida direto.

A obra é identificada pelo número dela (vegitoons.black/obra/123).
"""
from __future__ import annotations

from urllib.parse import urlparse

from hosts.base import Capitulo, Detalhe, ErroHost, Host, Obra, eh_adulto, recusar_adulto

API = "https://api.vegitoons.black"
POR_PAGINA = 24
# Só as categorias gerais do site: Livres, Shoujo/Romances e Mangás. As outras (Hentais, One-Shot,
# Yaoi, Yuri) misturam material explícito sem nenhuma tag que o separe.
GENEROS_PERMITIDOS = frozenset({1, 4, 8})


def _nomes(obra: dict) -> list[str]:
    """Gênero e tags, como o site chama."""
    genero = (obra.get("genero") or {}).get("gen_nome", "")
    return [n for n in [genero, *(t.get("tag_nome", "") for t in obra.get("tags") or [])] if n]


def _chaves(obra: dict) -> dict[str, str]:
    genero = obra.get("genero") or {}
    chaves = {t.get("tag_nome", ""): str(t["tag_id"]) for t in obra.get("tags") or [] if t.get("tag_id")}
    if genero.get("gen_id"):
        chaves[genero.get("gen_nome", "")] = f"g{genero['gen_id']}"
    return chaves


def _liberada(obra: dict) -> bool:
    genero = (obra.get("genero") or {}).get("gen_id")
    return genero in GENEROS_PERMITIDOS and not eh_adulto(obra.get("obr_nome", ""), *_nomes(obra))


class VegiToons(Host):
    nome = "VegiToons"
    url = "https://vegitoons.black"
    intervalo = 1.0

    def __init__(self) -> None:
        super().__init__()
        self.sessao.headers["Referer"] = self.url + "/"

    def _api(self, caminho: str, **params) -> dict:
        try:
            dados = self.get(API + caminho, **params).json()
        except ValueError as e:
            raise ErroHost(f"{self.nome} mudou o formato das respostas.") from e
        if not isinstance(dados, dict):
            raise ErroHost(f"{self.nome} mudou o formato das respostas.")
        return dados

    def obra_do_link(self, url: str) -> str:
        """vegitoons.black/obra/<id>[/capitulo/<n>] ou vegitoons.black/capitulo/<id do capítulo>."""
        partes = [p for p in urlparse(url).path.split("/") if p]
        if len(partes) > 1 and partes[1].isdigit():
            if partes[0] == "obra":
                return partes[1]
            if partes[0] == "capitulo":
                obra = self._api(f"/capitulos/{partes[1]}").get("obr_id")
                if obra:
                    return str(obra)
        raise ErroHost("Cole o endereço da obra (vegitoons.black/obra/...).")

    def listar(self, pagina: int = 1, busca: str = "") -> list[Obra]:
        if busca:
            return self._obras(pagina, {"busca": busca})
        return self._obras(pagina, {"orderBy": "ultima_atualizacao", "orderDirection": "DESC"})

    def listar_genero(self, chave: str, pagina: int = 1) -> list[Obra]:
        """chave: "g4" é uma categoria geral do site; "8" é uma tag."""
        numero = chave.removeprefix("g")
        if not numero.isdigit() or (chave.startswith("g") and int(numero) not in GENEROS_PERMITIDOS):
            raise ErroHost("Esse gênero não está disponível no VegiToons.")
        return self._obras(pagina, {"gen_id": numero} if chave.startswith("g") else {"tag_ids": numero})

    def _obras(self, pagina: int, filtro: dict) -> list[Obra]:
        params = {"pagina": pagina, "limite": POR_PAGINA,
                  "gen_id": ",".join(str(g) for g in sorted(GENEROS_PERMITIDOS)), **filtro}
        dados = self._api("/obras/buscar", **params)
        return [Obra(id=str(o["obr_id"]), titulo=o.get("obr_nome", ""), capa=o.get("obr_imagem") or "",
                     tipo=o.get("formato_nome") or (o.get("formato") or {}).get("formt_nome", ""))
                for o in dados.get("obras") or []
                if not o.get("obr_vip") and _liberada(o)]

    def detalhes(self, obra_id: str) -> Detalhe:
        if not obra_id.isdigit():
            raise ErroHost("Obra do VegiToons é identificada por número.")
        obra = self._api(f"/obras/{obra_id}")
        titulo = obra.get("obr_nome")
        if not titulo:
            raise ErroHost("VegiToons mudou o formato da obra.")
        descricao = obra.get("obr_descricao") or ""
        recusar_adulto(titulo, descricao, *_nomes(obra))
        if not _liberada(obra):
            raise ErroHost("Essa obra está numa categoria do VegiToons com conteúdo adulto misturado, "
                           "e o Tobi Manga's não a baixa.")
        if obra.get("obr_vip"):
            raise ErroHost("Essa obra é só para assinantes (VIP) no VegiToons.")
        capitulos = [Capitulo(numero=None if c.get("cap_numero") is None else float(c["cap_numero"]),
                              nome=c.get("cap_nome") or f"Capítulo {c.get('cap_numero')}",
                              url=f"{self.url}/capitulo/{c['cap_id']}")
                     for c in obra.get("capitulos") or [] if c.get("cap_liberado")]
        capitulos.sort(key=lambda c: -1 if c.numero is None else c.numero)
        return Detalhe(id=obra_id, titulo=titulo, capa=obra.get("obr_imagem") or "", descricao=descricao,
                       tags=_nomes(obra), status=(obra.get("status") or {}).get("stt_nome", ""),
                       capitulos=capitulos, chaves=_chaves(obra))

    def paginas(self, capitulo: Capitulo) -> list[str]:
        ident = capitulo.url.removeprefix(f"{self.url}/capitulo/")
        if not ident.isdigit():
            raise ErroHost("Endereço de capítulo fora do VegiToons.")
        dados = self._api(f"/capitulos/{ident}")
        if not dados.get("cap_liberado"):
            raise ErroHost("Capítulo ainda não liberado no VegiToons.")
        imagens = [p for p in dados.get("cap_paginas") or [] if isinstance(p, str) and p.startswith(API + "/")]
        if not imagens:
            raise ErroHost("Este capítulo não tem imagens (provavelmente é uma novel, só texto).")
        return imagens
