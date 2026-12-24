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
# Download de um host (site de scan): "<código do host>~<slug da obra>", ex.: astratoons~minha-obra
_ID_HOST = re.compile(r"^[a-z]{3,20}~[A-Za-z0-9%._-]{1,150}$")
EM_ANDAMENTO = ("iniciando", "baixando", "traduzindo")


def id_valido(download_id: str) -> bool:
    return bool(_UUID.match(download_id) or (_ID_HOST.match(download_id) and ".." not in download_id))


def caminho(manga_id: str) -> Path:
    if not id_valido(manga_id):
        raise ValueError("id de download inválido")
    return PASTA / f"{manga_id}.json"


def caminho_pausa(manga_id: str) -> Path:
    """Arquivo-sinal: enquanto existe, o processo que baixa deve parar no próximo ponto seguro."""
    return caminho(manga_id).with_suffix(".pausar")


def pedir_pausa(manga_id: str) -> None:
    PASTA.mkdir(exist_ok=True)
    caminho_pausa(manga_id).touch()


def limpar_pausa(manga_id: str) -> None:
    caminho_pausa(manga_id).unlink(missing_ok=True)


def remover(manga_id: str) -> None:
    """Tira o download da lista. As páginas baixadas continuam na biblioteca."""
    limpar_pausa(manga_id)
    caminho(manga_id).unlink(missing_ok=True)


def ler(manga_id: str) -> dict | None:
    try:
        dados = json.loads(caminho(manga_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return dados if isinstance(dados, dict) else None


def listar() -> list[dict]:
    if not PASTA.is_dir():
        return []
    estados = (ler(p.stem) for p in PASTA.glob("*.json") if id_valido(p.stem))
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


def novo(manga_id: str, titulo: str, idioma: str, traduzir: bool,
         fonte: str = "MangaDex", obra: str = "") -> dict:
    estado = {"manga_id": manga_id, "titulo": titulo, "idioma": idioma, "traduzir": traduzir,
              "fonte": fonte, "obra": obra,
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

    def definir_capitulos(self, numeros: list[float | None], nomes: list[str] | None = None) -> None:
        nomes = nomes or [f"Cap {n:g}" for n in numeros]
        self._estado["capitulos"] = [{"numero": n, "nome": nome, "estado": "fila",
                                      "paginas": 0, "feitas": 0} for n, nome in zip(numeros, nomes)]
        self._estado["estado"] = "baixando"
        self._salvar()

    def capitulo(self, numero: float, **mudancas) -> None:
        for cap in self._estado["capitulos"]:
            if cap["numero"] == numero:
                cap.update(mudancas)
        self._salvar()

    def capitulo_nome(self, nome: str, **mudancas) -> None:
        """Como capitulo(), mas pelo nome da pasta (hosts repetem números entre volumes)."""
        for cap in self._estado["capitulos"]:
            if cap["nome"] == nome:
                cap.update(mudancas)
        self._salvar()

    def pasta(self, nome: str) -> None:
        if self._estado.get("pasta") != nome:
            self._estado["pasta"] = nome
            self._salvar()

    def bater(self) -> None:
        """Só renova o horário: mostra que o processo continua vivo."""
        self._salvar()

    def etapa(self, estado: str) -> None:
        self._estado["estado"] = estado
        self._salvar()

    def pausar_se_pedido(self) -> bool:
        """Chamado entre um capítulo e outro: se a pausa foi pedida, fecha como pausado."""
        if not caminho_pausa(self._estado["manga_id"]).exists():
            return False
        limpar_pausa(self._estado["manga_id"])
        self._estado.update(estado="pausado", erro="", terminou=time.time())
        self._salvar()
        return True

    def terminar(self, erro: str = "") -> None:
        limpar_pausa(self._estado["manga_id"])
        self._estado.update(estado="erro" if erro else "concluido", erro=erro, terminou=time.time())
        self._salvar()
