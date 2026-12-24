"""Cópia local do que vem da sua conta do MangaDex: histórico de leitura, seguidos e capas.

Fica em dados_usuario/ (fora do Git). O histórico só cresce: o que já foi salvo não é
apagado, mesmo que o capítulo, o mangá ou o próprio MangaDex deixem de existir.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

from mangadex_conta import ContaMangaDex, ErroConta
from mangadex_dl import _pick_title
from mangadex_info import montar_info, url_capa

PASTA = Path(__file__).resolve().parent / "dados_usuario"
HISTORICO = PASTA / "historico_mangadex.json"
SEGUIDOS = PASTA / "seguidos_mangadex.json"
CAPAS = PASTA / "capas"
LOTE = 100                     # máximo de ids por pedido em /chapter e /manga
CAPAS_JUNTAS = 4
CLASSIFICACOES = ["safe", "suggestive", "erotica", "pornographic"]
_UUID = re.compile(r"^[0-9a-f-]{36}$")

log = logging.getLogger("memoria_mangadex")
# No Windows não se troca um arquivo aberto: quem lê e quem grava (a fila) se revezam
_TRAVA = threading.Lock()


def _ler(arquivo: Path, padrao):
    try:
        with _TRAVA:
            texto = arquivo.read_text(encoding="utf-8") if arquivo.is_file() else None
        return padrao if texto is None else json.loads(texto)
    except (OSError, ValueError) as e:
        log.error("Não li %s: %s", arquivo.name, e)
        return padrao


def gravar_json(arquivo: Path, dados) -> None:
    """Grava num temporário e troca: se cair no meio, o arquivo antigo continua inteiro."""
    PASTA.mkdir(exist_ok=True)
    tmp = arquivo.with_suffix(".tmp")
    tmp.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    with _TRAVA:
        os.replace(tmp, arquivo)


# ---------- capas ----------
def caminho_capa(manga_id: str) -> Path | None:
    return CAPAS / f"{manga_id}.jpg" if _UUID.match(manga_id) else None


def guardar_capa(sessao: requests.Session, manga_id: str, arquivo: str) -> str:
    """Baixa a capa uma vez; devolve o endereço local (/capa-md/<id>.jpg) ou ""."""
    destino = caminho_capa(manga_id)
    if destino is None:
        return ""
    if not destino.is_file() and arquivo:
        try:
            resp = sessao.get(url_capa(manga_id, arquivo, 256), timeout=30)
            resp.raise_for_status()
            CAPAS.mkdir(parents=True, exist_ok=True)
            parcial = destino.with_suffix(".parte")   # fechar o app no meio não deixa capa cortada
            parcial.write_bytes(resp.content)
            os.replace(parcial, destino)
        except (requests.RequestException, OSError) as e:
            log.warning("Capa de %s não baixada: %s", manga_id, e)
    return f"/capa-md/{manga_id}.jpg" if destino.is_file() else ""


def guardar_capas(sessao: requests.Session, capas: list[tuple[str, str]]) -> list[str]:
    """Várias capas de uma vez (id, arquivo), poucas por vez para não abusar do MangaDex."""
    with ThreadPoolExecutor(max_workers=CAPAS_JUNTAS) as juntas:
        return list(juntas.map(lambda capa: guardar_capa(sessao, *capa), capas))


# ---------- seguidos ----------
def salvar_seguidos(conta: ContaMangaDex, lista: list[dict]) -> list[dict]:
    """Guarda a lista (com capa local). Mangá que sumiu da conta continua salvo, marcado."""
    antigos = {m["mangadex_id"]: m for m in _ler(SEGUIDOS, [])}
    capas = guardar_capas(conta.sessao, [(m["mangadex_id"], m.get("capa_mangadex", "")) for m in lista])
    atuais = {m["mangadex_id"]: {**m, "capa_url": capa, "fora_da_conta": False}
              for m, capa in zip(lista, capas)}
    for mid, m in antigos.items():
        if mid not in atuais:
            atuais[mid] = {**m, "fora_da_conta": True}
    final = sorted(atuais.values(), key=lambda m: m.get("titulo", "").lower())
    gravar_json(SEGUIDOS, final)
    return final


def ler_seguidos() -> list[dict]:
    return _ler(SEGUIDOS, [])


# ---------- histórico ----------
def _em_lotes(ids: list[str]):
    for i in range(0, len(ids), LOTE):
        yield ids[i:i + LOTE]


def _detalhes_capitulos(conta: ContaMangaDex, ids: list[str]) -> dict[str, dict]:
    detalhes = {}
    for lote in _em_lotes(ids):
        dados = conta.get("/chapter", {"ids[]": lote, "limit": LOTE, "includes[]": ["manga"],
                                       "contentRating[]": CLASSIFICACOES})
        for cap in dados.get("data", []):
            attr = cap.get("attributes") or {}
            manga = next((r for r in cap.get("relationships", []) if r.get("type") == "manga"), {})
            detalhes[cap["id"]] = {
                "numero": attr.get("chapter") or "",
                "titulo_cap": attr.get("title") or "",
                "idioma": attr.get("translatedLanguage") or "",
                "manga_id": manga.get("id", ""),
                "manga_titulo": _pick_title((manga.get("attributes") or {}).get("title") or {}) or "",
            }
    return detalhes


def _capas_dos_mangas(conta: ContaMangaDex, ids: list[str]) -> None:
    faltam = [m for m in ids if (c := caminho_capa(m)) is not None and not c.is_file()]
    for lote in _em_lotes(faltam):
        dados = conta.get("/manga", {"ids[]": lote, "limit": LOTE, "includes[]": ["cover_art"],
                                     "contentRating[]": CLASSIFICACOES})
        guardar_capas(conta.sessao, [(manga["id"], montar_info(manga)["capa_mangadex"])
                                     for manga in dados.get("data", [])])


def sincronizar_historico(conta: ContaMangaDex) -> list[dict]:
    """Junta o histórico do MangaDex ao salvo. Devolve o histórico completo, mais novo primeiro."""
    salvos = {h["capitulo_id"]: h for h in _ler(HISTORICO, [])}
    resposta = conta.get("/user/history")
    # o documento da API chama a lista de "ratings"; aceita "data" também por garantia
    remotos = resposta.get("ratings") or resposta.get("data") or []
    novos = [r for r in remotos if r.get("chapterId") and r["chapterId"] not in salvos]
    if novos:
        detalhes = _detalhes_capitulos(conta, [r["chapterId"] for r in novos])
        for r in novos:
            salvos[r["chapterId"]] = {"capitulo_id": r["chapterId"], "lido_em": r.get("readDate", ""),
                                      **detalhes.get(r["chapterId"], {})}
        _capas_dos_mangas(conta, sorted({h.get("manga_id") for h in salvos.values() if h.get("manga_id")}))
        log.info("%d leitura(s) nova(s) do MangaDex salvas", len(novos))
    final = sorted(salvos.values(), key=lambda h: h.get("lido_em", ""), reverse=True)
    if novos:
        gravar_json(HISTORICO, final)
    return final


def historico(conta: ContaMangaDex, sincronizar: bool) -> dict:
    """O histórico salvo, sincronizando antes quando a conta está configurada."""
    erro = ""
    if sincronizar and conta.configurada():
        try:
            return {"itens": _com_capa(sincronizar_historico(conta)), "erro": ""}
        except (ErroConta, requests.RequestException, OSError) as e:
            erro = f"Mostrando a cópia salva: {e}"
    return {"itens": _com_capa(_ler(HISTORICO, [])), "erro": erro}


def _com_capa(itens: list[dict]) -> list[dict]:
    return [{**h, "capa_url": f"/capa-md/{h['manga_id']}.jpg"
             if h.get("manga_id") and (c := caminho_capa(h["manga_id"])) and c.is_file() else ""}
            for h in itens]
