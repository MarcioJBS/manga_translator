"""Ler um capítulo direto do host, sem baixar a obra.

A tela recebe só números (capítulo e página): os endereços das imagens ficam aqui, então
não dá para usar o app para buscar um endereço qualquer. Capítulo VIP ou bloqueado é
recusado pelo próprio host, como no download.
"""
from __future__ import annotations

import logging
import threading
from pathlib import PurePosixPath
from urllib.parse import urljoin, urlparse

import requests

import catalogo
from baixar_host import EXTENSOES, PAUSA_CDN, Cadencia, _do_site
from hosts import ErroHost, Host

log = logging.getLogger(__name__)

_MAX_CAPITULOS = 30
_paginas: dict[tuple[Host, str], tuple[float, list[str]]] = {}   # pelo endereço do capítulo
_travas: dict[Host, threading.Lock] = {}
_cadencias: dict[Host, Cadencia] = {}   # só para o CDN; o site usa o limite do próprio host
_FALHAS = (ErroHost, AttributeError, KeyError, TypeError, ValueError)


def esquecer() -> None:
    _paginas.clear()


def _abrir(codigo: str, obra_id: str, indice: int):
    host, d = catalogo.abrir(codigo, obra_id)
    if not 0 <= indice < len(d.capitulos):
        raise ErroHost("Esse capítulo não existe.")
    escolhido = d.capitulos[indice]

    def ler() -> list[str]:
        urls = [urljoin(host.url + "/", u) for u in host.paginas(escolhido)]
        urls = [u for u in urls if urlparse(u).scheme in ("http", "https")]
        if not urls:
            raise ErroHost("Este capítulo não tem páginas.")
        return urls

    with _travas.setdefault(host, threading.Lock()):
        urls = catalogo.lembrar(_paginas, (host, escolhido.url), _MAX_CAPITULOS, ler)
    return host, d, urls


def capitulo(codigo: str, obra_id: str, indice: int) -> dict:
    try:
        _, d, urls = _abrir(codigo, obra_id, indice)
    except _FALHAS as e:
        log.info("Capítulo %s de %s/%s não abriu: %s", indice, codigo, obra_id, e)
        return {"erro": str(e)}
    return {"titulo": d.titulo, "capitulos": [c.nome for c in d.capitulos], "indice": indice,
            "paginas": len(urls), "erro": ""}


def imagem(codigo: str, obra_id: str, indice: int, pagina: int) -> tuple[bytes, str] | None:
    """(bytes, tipo) de uma página, ou None se ela não existe ou não veio uma imagem."""
    try:
        host, _, urls = _abrir(codigo, obra_id, indice)
        if not 0 <= pagina < len(urls):
            return None
        url = urls[pagina]
        if _do_site(host, url):   # divide o limite com as páginas do site; CDN tem pausa curta
            host.esperar_vez()
        else:
            _cadencias.setdefault(host, Cadencia(PAUSA_CDN)).esperar()
        resp = host.sessao.get(url, headers=host.cabecalhos_imagem(), timeout=60)
        resp.raise_for_status()
    except (*_FALHAS, requests.RequestException) as e:
        log.info("Página %s do capítulo %s de %s/%s não veio: %s", pagina, indice, codigo, obra_id, e)
        return None
    tipo = resp.headers.get("content-type", "").split(";")[0]
    if tipo not in EXTENSOES:
        sufixo = PurePosixPath(urlparse(url).path).suffix.lower()
        tipo = next((t for t, e in EXTENSOES.items() if e == sufixo), "") if tipo in (
            "", "application/octet-stream") else ""
    return (resp.content, tipo) if tipo else None
