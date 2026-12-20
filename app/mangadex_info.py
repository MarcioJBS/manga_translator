"""Dados públicos de um mangá no MangaDex (título, autor, descrição, tags, capa).

Gravados em capitulos_baixados/<mangá>/info.json e capa.jpg, que o leitor mostra na
página da obra. Não precisa de login.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

import requests

from mangadex_dl import API_BASE, API_TIMEOUT, _pick_title

CAPAS_URL = "https://uploads.mangadex.org/covers"
TAMANHO_CAPA = 512           # o MangaDex gera miniaturas de 256 e 512 px
INFO_ARQUIVO = "info.json"
CAPA_ARQUIVO = "capa.jpg"

STATUS_PT = {"ongoing": "Em andamento", "completed": "Completo",
             "hiatus": "Em hiato", "cancelled": "Cancelado"}
TAGS_PT = {
    "Action": "Ação", "Adventure": "Aventura", "Comedy": "Comédia", "Drama": "Drama",
    "Fantasy": "Fantasia", "Horror": "Terror", "Mystery": "Mistério", "Romance": "Romance",
    "Sci-Fi": "Ficção científica", "Slice of Life": "Cotidiano", "Sports": "Esportes",
    "Supernatural": "Sobrenatural", "Psychological": "Psicológico", "Tragedy": "Tragédia",
    "Thriller": "Suspense", "Harem": "Harém", "School Life": "Vida escolar",
    "Isekai": "Isekai", "Martial Arts": "Artes marciais", "Magic": "Magia",
    "Historical": "Histórico", "Mecha": "Mecha", "Music": "Música", "Medical": "Medicina",
    "Crime": "Crime", "Military": "Militar", "Monsters": "Monstros", "Ghosts": "Fantasmas",
    "Vampires": "Vampiros", "Zombies": "Zumbis", "Time Travel": "Viagem no tempo",
    "Reincarnation": "Reencarnação", "Survival": "Sobrevivência", "Cooking": "Culinária",
    "Video Games": "Videogames", "Office Workers": "Escritório", "Gyaru": "Gyaru",
    "Delinquents": "Delinquentes", "Superhero": "Super-herói", "Villainess": "Vilã",
    "Philosophical": "Filosófico", "Post-Apocalyptic": "Pós-apocalíptico",
    "Adaptation": "Adaptação", "Web Comic": "Web comic", "Full Color": "Colorido",
    "Long Strip": "Tira longa", "Official Colored": "Colorido oficial", "Oneshot": "One-shot",
    "Doujinshi": "Doujinshi", "Award Winning": "Premiado", "Anthology": "Antologia",
}

log = logging.getLogger("mangadex_info")


def nome_capa(relacoes: list[dict]) -> str | None:
    for rel in relacoes:
        if rel.get("type") == "cover_art":
            return (rel.get("attributes") or {}).get("fileName")
    return None


def url_capa(manga_id: str, arquivo: str, tamanho: int = TAMANHO_CAPA) -> str:
    return f"{CAPAS_URL}/{manga_id}/{arquivo}.{tamanho}.jpg"


def montar_info(dado: dict) -> dict:
    """Converte um objeto "manga" da API (com includes author e cover_art) no info.json."""
    attr = dado.get("attributes") or {}
    alternativos = attr.get("altTitles") or []
    original = next((t[k] for t in alternativos for k in ("ja", "ko", "zh") if k in t), "")
    romaji = next((t["ja-ro"] for t in alternativos if "ja-ro" in t), "")
    autores = [(r.get("attributes") or {}).get("name") for r in dado.get("relationships", [])
               if r.get("type") == "author"]
    descricao = attr.get("description") or {}
    tags = [(t.get("attributes") or {}).get("name", {}).get("en", "") for t in attr.get("tags", [])]
    return {
        "titulo": _pick_title(attr.get("title") or {}) or "",
        "titulo_original": f"{original} ({romaji})" if original and romaji else original or romaji,
        "autor": ", ".join(a for a in autores if a),
        "descricao": descricao.get("pt-br") or descricao.get("en") or "",
        "tags": [TAGS_PT.get(t, t) for t in tags if t],
        "status": STATUS_PT.get(attr.get("status"), ""),
        "ano": attr.get("year") or "",
        "mangadex_id": dado.get("id", ""),
        "capa_mangadex": nome_capa(dado.get("relationships", [])) or "",
    }


def buscar_info(sessao: requests.Session, manga_id: str) -> dict:
    resp = sessao.get(f"{API_BASE}/manga/{manga_id}",
                      params={"includes[]": ["author", "cover_art"]}, timeout=API_TIMEOUT)
    resp.raise_for_status()
    return montar_info(resp.json().get("data") or {})


def salvar_info(sessao: requests.Session, manga_id: str, pasta_manga: Path) -> None:
    """Grava info.json e capa.jpg na pasta do mangá, se ainda não existirem.
    Falha aqui só tira a capa e a descrição do leitor: registra e segue."""
    if (pasta_manga / INFO_ARQUIVO).is_file() and (pasta_manga / CAPA_ARQUIVO).is_file():
        return
    try:
        info = buscar_info(sessao, manga_id)
        pasta_manga.mkdir(parents=True, exist_ok=True)
        if not (pasta_manga / INFO_ARQUIVO).is_file():
            (pasta_manga / INFO_ARQUIVO).write_text(
                json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
        if info["capa_mangadex"] and not (pasta_manga / CAPA_ARQUIVO).is_file():
            resp = sessao.get(url_capa(manga_id, info["capa_mangadex"]), timeout=API_TIMEOUT * 2)
            resp.raise_for_status()
            (pasta_manga / CAPA_ARQUIVO).write_bytes(resp.content)
    except (requests.RequestException, OSError, ValueError) as e:
        log.warning("Não salvei capa/informações de %s: %s", pasta_manga.name, e)
