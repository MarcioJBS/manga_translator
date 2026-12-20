"""Estado de cada download, gravado em app/downloads/<id do mangá>.json.

Quem baixa (baixar_serie.py) escreve; quem mostra (fila_downloads.py, na guia Downloads)
só lê. Como são processos diferentes, o arquivo é a ponte entre os dois.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

PASTA = Path(__file__).resolve().parent / "downloads"
_UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
EM_ANDAMENTO = ("iniciando", "baixando", "traduzindo")


def caminho(manga_id: str) -> Path:
    if not _UUID.match(manga_id):
        raise ValueError("id de mangá inválido")
    return PASTA / f"{manga_id}.json"


def ler(manga_id: str) -> dict | None:
    try:
        dados = json.loads(caminho(manga_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def listar() -> list[dict]:
    if not PASTA.is_dir():
        return []
    estados = (ler(p.stem) for p in PASTA.glob("*.json") if _UUID.match(p.stem))
    return [e for e in estados if e]


def escrever(manga_id: str, estado: dict) -> None:
    """Grava por inteiro e troca o arquivo de uma vez, para o leitor nunca ver meio JSON."""
    destino = caminho(manga_id)
    PASTA.mkdir(exist_ok=True)
    temporario = destino.with_suffix(".tmp")
    temporario.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    for tentativa in range(5):   # no Windows o replace falha se alguém está lendo naquele instante
        try:
            os.replace(temporario, destino)
            return
        except PermissionError:
            time.sleep(0.05 * (tentativa + 1))
    os.replace(temporario, destino)


def novo(manga_id: str, titulo: str, idioma: str, traduzir: bool) -> dict:
    estado = {"manga_id": manga_id, "titulo": titulo, "idioma": idioma, "traduzir": traduzir,
              "estado": "iniciando", "iniciado": time.time(), "atualizado": time.time(),
              "terminou": None, "pasta": None, "erro": "", "capitulos": []}
    escrever(manga_id, estado)
    return estado


class Andamento:
    """Acompanha um download em curso e grava cada mudança."""

    def __init__(self, estado: dict):
        self._estado = estado

    def _salvar(self) -> None:
        self._estado["atualizado"] = time.time()
        escrever(self._estado["manga_id"], self._estado)

    def definir_capitulos(self, numeros: list[float]) -> None:
        self._estado["capitulos"] = [{"numero": n, "nome": f"Cap {n:g}", "estado": "fila",
                                      "paginas": 0, "feitas": 0} for n in numeros]
        self._estado["estado"] = "baixando"
        self._salvar()

    def capitulo(self, numero: float, **mudancas) -> None:
        for cap in self._estado["capitulos"]:
            if cap["numero"] == numero:
                cap.update(mudancas)
        self._salvar()

    def pasta(self, nome: str) -> None:
        if self._estado.get("pasta") != nome:
            self._estado["pasta"] = nome
            self._salvar()

    def etapa(self, estado: str) -> None:
        self._estado["estado"] = estado
        self._salvar()

    def terminar(self, erro: str = "") -> None:
        self._estado.update(estado="erro" if erro else "concluido", erro=erro, terminou=time.time())
        self._salvar()
