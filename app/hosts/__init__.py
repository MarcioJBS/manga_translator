"""Hosts (sites de scan em português) que o Tobi Manga's sabe ler.

Para adicionar um site: crie hosts/<nome>.py com uma classe filha de Host e coloque-a aqui.
"""
from __future__ import annotations

import re

from hosts.astratoons import AstraToons
from hosts.base import Capitulo, Detalhe, ErroHost, Host, Obra
from hosts.mangadex import MangaDex
from hosts.mangalivre import MangaLivre
from hosts.tsundoku import Tsundoku
from hosts.vegitoons import VegiToons

HOSTS: dict[str, Host] = {h.codigo: h for h in (Tsundoku(), AstraToons(), VegiToons(), MangaLivre(), MangaDex())}
_ID_OBRA = re.compile(r"^[A-Za-z0-9%._~-]{1,200}$")   # slug de endereço: nada de / nem ..

__all__ = ["HOSTS", "Capitulo", "Detalhe", "ErroHost", "Host", "Obra", "pegar_host", "id_valido"]


def pegar_host(codigo: str) -> Host:
    if codigo not in HOSTS:
        raise ErroHost(f"Host desconhecido: {codigo}")
    return HOSTS[codigo]


def id_valido(obra_id: str) -> bool:
    return bool(_ID_OBRA.match(obra_id)) and ".." not in obra_id
