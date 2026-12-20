"""Fila de downloads do app: inicia o baixar_serie.py e resume o andamento para a guia Downloads.

O trabalho pesado roda em outro processo (baixar_serie.py); este módulo só o dispara e lê o
estado que ele grava em app/downloads/<id>.json (ver progresso.py).
"""
from __future__ import annotations

import logging
import re
import subprocess
import sys
import time
from pathlib import Path

import requests

import progresso
from config_app import CONFIG
from mangadex_dl import API_BASE, API_TIMEOUT

RAIZ = Path(__file__).resolve().parent
LOGS = RAIZ / "logs"
BIBLIOTECA = CONFIG.output_dir
IMAGENS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
CLASSIFICACOES = ["safe", "suggestive", "erotica", "pornographic"]
MODOS = ("pt-br", "traduzir", "auto")
RECENTES_MAX = 12
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_LINK = re.compile(rf"(?:mangadex\.org/title/)?({_UUID})", re.I)

log = logging.getLogger("leitor")
FILAS: dict[str, subprocess.Popen] = {}   # mangadex_id -> processo aberto por este leitor


def na_fila(manga_id: str) -> bool:
    proc = FILAS.get(manga_id)
    return proc is not None and proc.poll() is None


def id_do_link(texto: str) -> str | None:
    """Aceita o link da obra no MangaDex (com ou sem o nome no fim) ou o id puro."""
    achado = _LINK.search((texto or "").strip())
    return achado.group(1).lower() if achado else None


def _consultar_obra(manga_id: str) -> dict:
    resp = requests.get(f"{API_BASE}/manga/{manga_id}", timeout=API_TIMEOUT,
                        headers={"User-Agent": "TobiMangas/1.0"})
    resp.raise_for_status()
    return (resp.json().get("data") or {}).get("attributes") or {}


def _titulo(attrs: dict, manga_id: str) -> str:
    titulos = attrs.get("title") or {}
    return titulos.get("pt-br") or titulos.get("en") or next(iter(titulos.values()), manga_id)


def _tem_pt(manga_id: str) -> bool:
    resp = requests.get(f"{API_BASE}/manga/{manga_id}/feed", timeout=API_TIMEOUT, params={
        "translatedLanguage[]": ["pt-br"], "contentRating[]": CLASSIFICACOES, "limit": 1})
    resp.raise_for_status()
    return int(resp.json().get("total", 0)) > 0


def iniciar(manga_id: str, modo: str = "auto") -> dict:
    """modo: 'pt-br' só baixa o que já está em português; 'traduzir' baixa em inglês e traduz;
    'auto' usa pt-br se existir e senão traduz."""
    if modo not in MODOS:
        return {"ok": False, "mensagem": "Modo de download inválido."}
    if na_fila(manga_id):
        return {"ok": True, "mensagem": "Esse mangá já está sendo baixado."}
    try:
        attrs = _consultar_obra(manga_id)
        tem_pt = _tem_pt(manga_id)
    except requests.RequestException as e:
        return {"ok": False, "mensagem": f"Sem conexão com o MangaDex: {e}"}
    if modo == "pt-br" and not tem_pt:
        return {"ok": False, "mensagem": "Essa obra não tem capítulos em português no MangaDex."}
    em_pt = tem_pt if modo == "auto" else modo == "pt-br"
    titulo = _titulo(attrs, manga_id)
    progresso.novo(manga_id, titulo, "pt-br" if em_pt else "en", not em_pt)
    args = [sys.executable, "-u", str(RAIZ / "baixar_serie.py"), manga_id]
    args += ["--idioma", "pt-br"] if em_pt else ["--traduzir"]
    LOGS.mkdir(exist_ok=True)
    with open(LOGS / f"fila_{manga_id[:8]}.log", "a", encoding="utf-8") as saida:
        FILAS[manga_id] = subprocess.Popen(args, cwd=RAIZ, stdout=saida, stderr=subprocess.STDOUT,
                                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log.info("Download iniciado: %s (%s)", titulo, "pt-br do MangaDex" if em_pt else "tradução")
    return {"ok": True, "id": manga_id, "titulo": titulo,
            "mensagem": f"Baixando “{titulo}” em português do MangaDex." if em_pt
            else f"Baixando e traduzindo “{titulo}”."}


def reiniciar(manga_id: str) -> dict:
    """Recomeça um download que falhou ou foi interrompido. O que já foi baixado é pulado."""
    estado = progresso.ler(manga_id)
    if estado is None:
        return {"ok": False, "mensagem": "Não achei esse download."}
    if _estado_real(estado) not in ("erro", "interrompido"):
        return {"ok": False, "mensagem": "Só dá para reiniciar um download que falhou ou foi interrompido."}
    return iniciar(manga_id, "traduzir" if estado.get("traduzir") else "pt-br")


def _estado_real(estado: dict) -> str:
    """Um download 'em andamento' sem processo vivo foi interrompido (o app fechou, por exemplo)."""
    if estado["estado"] in progresso.EM_ANDAMENTO and not na_fila(estado["manga_id"]):
        # processo iniciado por outra execução do app ou pela linha de comando: vale o relógio
        if time.time() - estado.get("atualizado", 0) > 90:
            return "interrompido"
    return estado["estado"]


def _contar(pasta: Path) -> int:
    return sum(1 for p in pasta.iterdir() if p.suffix.lower() in IMAGENS) if pasta.is_dir() else 0


def _traducao_no_disco(estado: dict) -> tuple[int, int]:
    """(páginas traduzidas, páginas originais) lidas direto da pasta do mangá."""
    pasta = BIBLIOTECA / (estado.get("pasta") or "\0")
    feitas = total = 0
    if not pasta.is_dir():
        return 0, 0
    for cap in pasta.iterdir():
        total += _contar(cap / "originais")
        feitas += _contar(cap / "traduzidas_ptbr")
    return feitas, total


def _capa(estado: dict) -> str | None:
    pasta = estado.get("pasta")
    if pasta and (BIBLIOTECA / pasta / "capa.jpg").is_file():
        return f"{pasta}/capa.jpg"
    return None


def _resumo(estado: dict) -> dict:
    caps = estado.get("capitulos", [])
    ok = sum(1 for c in caps if c["estado"] == "ok")
    atual = next((c for c in caps if c["estado"] == "baixando"), None)
    fracao = (ok + (atual["feitas"] / atual["paginas"] if atual and atual["paginas"] else 0)) / len(caps) if caps else 0.0
    real = _estado_real(estado)
    traduzidas = originais = 0
    if real == "traduzindo":
        traduzidas, originais = _traducao_no_disco(estado)
        fracao = traduzidas / originais if originais else 0.0
    return {"id": estado["manga_id"], "titulo": estado["titulo"], "estado": real,
            "modo": "traduzir" if estado.get("traduzir") else "pt-br",
            "capitulos_total": len(caps), "capitulos_ok": ok, "progresso": round(min(fracao, 1.0), 4),
            "traduzidas": traduzidas, "originais": originais,
            "iniciado": estado.get("iniciado"), "terminou": estado.get("terminou"),
            "atualizado": estado.get("atualizado"), "erro": estado.get("erro", ""),
            "pasta": estado.get("pasta"), "capa": _capa(estado)}


def listar() -> dict:
    resumos = [_resumo(e) for e in progresso.listar()]
    andamento = sorted((r for r in resumos if r["estado"] in progresso.EM_ANDAMENTO),
                       key=lambda r: r["iniciado"] or 0, reverse=True)
    recentes = sorted((r for r in resumos if r["estado"] not in progresso.EM_ANDAMENTO),
                      key=lambda r: r["terminou"] or r["atualizado"] or 0, reverse=True)
    return {"andamento": andamento, "recentes": recentes[:RECENTES_MAX]}


def detalhe(manga_id: str) -> dict | None:
    estado = progresso.ler(manga_id)
    if estado is None:
        return None
    pasta = BIBLIOTECA / (estado.get("pasta") or "\0")
    capitulos = []
    for cap in estado.get("capitulos", []):
        pasta_cap = pasta / cap["nome"]
        capitulos.append({**cap, "originais": _contar(pasta_cap / "originais"),
                          "traduzidas": _contar(pasta_cap / "traduzidas_ptbr")})
    return {**_resumo(estado), "capitulos": capitulos}
