"""Mangás ocultos: somem das listas do app e só aparecem na aba escondida.

Guarda os nomes das pastas em dados_usuario/ocultos.json (fora do Git). Os arquivos do mangá
não são tocados.
"""
from __future__ import annotations

import json
import threading
import unicodedata
from dataclasses import dataclass
from pathlib import Path

import memoria_mangadex as memoria
from hosts import HOSTS

ARQUIVO = memoria.PASTA / "ocultos.json"
_TRAVA = threading.Lock()   # dois cliques seguidos não podem perder um ao outro


def ids() -> set[str]:
    dados = memoria._ler(ARQUIVO, [])   # com a trava: no Windows não se troca um arquivo aberto
    return {n for n in dados if isinstance(n, str)} if isinstance(dados, list) else set()


def _chave(titulo: str) -> str:
    """"Herói do Norte" e "heroi  do norte!" são a mesma obra."""
    sem_acento = "".join(c for c in unicodedata.normalize("NFD", titulo.casefold())
                         if not unicodedata.combining(c))
    return " ".join("".join(c if c.isalnum() else " " for c in sem_acento).split())


def _info(pasta: Path) -> dict:
    try:
        dados = json.loads((pasta / "info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


@dataclass(frozen=True)
class Escondidos:
    """Tudo por onde um oculto pode ser reconhecido fora da biblioteca."""
    pastas: frozenset[str]
    mangadex: frozenset[str]    # mangadex_id
    downloads: frozenset[str]   # "<código do host>~<slug>"
    titulos: frozenset[str]     # normalizados: a mesma obra pode vir de outro site

    def tem_titulo(self, titulo: str | None) -> bool:
        return bool(titulo) and _chave(titulo) in self.titulos


def escondidos(biblioteca: Path) -> Escondidos:
    pastas = ids()
    infos = {nome: _info(biblioteca / nome) for nome in pastas}
    codigos = {h.nome: codigo for codigo, h in HOSTS.items()}
    titulos = [t for nome, i in infos.items() for t in (nome, i.get("titulo"), i.get("titulo_original"))]
    return Escondidos(
        frozenset(pastas),
        frozenset(i["mangadex_id"] for i in infos.values() if i.get("mangadex_id")),
        frozenset(f"{codigos[i['fonte']]}~{i['fonte_id']}" for i in infos.values()
                  if i.get("fonte") in codigos and i.get("fonte_id")),
        frozenset(filter(None, (_chave(t) for t in titulos if isinstance(t, str)))))


def mudar(manga_id: str, oculto: bool) -> None:
    with _TRAVA:
        atuais = ids()
        novos = atuais | {manga_id} if oculto else atuais - {manga_id}
        memoria.gravar_json(ARQUIVO, sorted(novos))
