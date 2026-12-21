"""Aba Novidades: capítulos novos em português dos mangás baixados e dos seguidos no MangaDex.

A verificação roda ao abrir o app, depois a cada 6 horas e quando se clica em "Verificar
agora". O resultado fica em dados_usuario/novidades.json (fora do Git).

"Novo" é o capítulo com número maior que o último que você tem baixado. Para um mangá
seguido que nunca foi baixado, maior que o último que existia na primeira verificação.
Um mangá completo deixa de ser verificado quando você já tem o último capítulo em português.
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import requests

import fila_downloads as filas
import memoria_mangadex as memoria
from config_app import CONFIG
from hosts import HOSTS, ErroHost, Host
from mangadex_conta import ContaMangaDex, ErroConta
from mangadex_dl import API_BASE, API_TIMEOUT

ARQUIVO = memoria.PASTA / "novidades.json"
BIBLIOTECA = CONFIG.output_dir
INTERVALO = 6 * 3600          # segundos entre duas verificações automáticas
ATRASO_INICIAL = 15           # deixa a janela abrir antes da primeira verificação
PAUSA_MANGADEX = 0.25         # o MangaDex aceita uns 5 pedidos por segundo
FEED_LIMITE = 100             # capítulos mais recentes olhados por mangá
FOLGA_NUMERO = 0.001          # "depois do capítulo 10" = a partir de 10.001
COMPLETOS = {"completo", "completed", "finalizado", "concluído", "concluido"}
_NUMERO_CAP = re.compile(r"cap\.?\s*(\d+(?:\.\d+)?)", re.I)

log = logging.getLogger("novidades")


@dataclass(frozen=True)
class Alvo:
    chave: str            # "md:<uuid>" ou "<código do host>:<slug>"
    titulo: str
    fonte: str
    pasta: str | None     # pasta em capitulos_baixados, se o mangá já foi baixado
    completo: bool
    capa: str             # caminho dentro da biblioteca ou endereço da capa no MangaDex


class _Estado:
    """Uma verificação por vez; o botão "Verificar agora" acorda o agendador."""

    def __init__(self) -> None:
        self.trava = threading.Lock()
        self.acordar = threading.Event()
        self.verificando = False


_ESTADO = _Estado()


# ---------- o que já está no computador ----------
def _info(pasta: Path) -> dict:
    try:
        dados = json.loads((pasta / "info.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return dados if isinstance(dados, dict) else {}


def ultimo_baixado(pasta: str | None) -> float | None:
    """Maior número de capítulo nas pastas "Cap N" (ou "Vol X Cap N") do mangá."""
    if not pasta or not (BIBLIOTECA / pasta).is_dir():
        return None
    numeros = [float(m.group(1)) for c in (BIBLIOTECA / pasta).iterdir()
               if c.is_dir() and (m := _NUMERO_CAP.search(c.name))]
    return max(numeros, default=None)


def _capa_local(pasta: str) -> str:
    return next((f"{pasta}/{n}" for n in filas.CAPAS if (BIBLIOTECA / pasta / n).is_file()), "")


def _host_por_nome(nome: str) -> Host | None:
    return next((h for h in HOSTS.values() if h.nome == nome), None)


def alvos(seguidos: list[dict]) -> list[Alvo]:
    """Mangás baixados (MangaDex e hosts) + seguidos no MangaDex que ainda não foram baixados."""
    lista: dict[str, Alvo] = {}
    pastas = sorted(p for p in BIBLIOTECA.iterdir() if p.is_dir()) if BIBLIOTECA.is_dir() else []
    for pasta in pastas:
        info = _info(pasta)
        completo = str(info.get("status", "")).strip().lower() in COMPLETOS
        host = _host_por_nome(info.get("fonte", ""))
        if info.get("mangadex_id"):
            chave, fonte = f"md:{info['mangadex_id']}", "MangaDex"
        elif host and info.get("fonte_id"):
            chave, fonte = f"{host.codigo}:{info['fonte_id']}", host.nome
        else:
            continue
        lista[chave] = Alvo(chave, info.get("titulo") or pasta.name, fonte, pasta.name,
                            completo, _capa_local(pasta.name))
    for m in seguidos:
        chave = f"md:{m.get('mangadex_id', '')}"
        if chave not in lista and m.get("mangadex_id"):
            lista[chave] = Alvo(chave, m.get("titulo") or m["mangadex_id"], "MangaDex", None,
                                str(m.get("status", "")).lower() in COMPLETOS, m.get("capa_url", ""))
    return list(lista.values())


# ---------- o que existe nos sites ----------
def _numeros_mangadex(sessao: requests.Session, manga_id: str) -> list[float]:
    resp = sessao.get(f"{API_BASE}/manga/{manga_id}/feed", timeout=API_TIMEOUT, params={
        "translatedLanguage[]": ["pt-br"], "order[chapter]": "desc",
        "contentRating[]": memoria.CLASSIFICACOES, "limit": FEED_LIMITE})
    resp.raise_for_status()
    numeros = set()
    for cap in resp.json().get("data", []):
        attrs = cap.get("attributes") or {}
        if attrs.get("externalUrl"):      # capítulo hospedado fora: não dá para baixar
            continue
        try:
            numeros.add(float(attrs.get("chapter") or ""))
        except ValueError:
            continue
    return sorted(numeros)


def _numeros_no_site(alvo: Alvo, sessao: requests.Session) -> list[float]:
    codigo, ident = alvo.chave.split(":", 1)
    if codigo == "md":
        time.sleep(PAUSA_MANGADEX)
        return _numeros_mangadex(sessao, ident)
    return sorted({c.numero for c in HOSTS[codigo].detalhes(ident).capitulos if c.numero is not None})


# ---------- verificação ----------
def _ler() -> dict:
    try:
        dados = json.loads(ARQUIVO.read_text(encoding="utf-8")) if ARQUIVO.is_file() else {}
    except (OSError, ValueError) as e:
        log.error("Não li %s: %s", ARQUIVO.name, e)
        dados = {}
    return {"verificado": dados.get("verificado"), "falhas": dados.get("falhas", []),
            "mangas": dados.get("mangas", {})}


def _referencia(anterior: dict, local: float | None, remotos: list[float]) -> tuple[float, float | None]:
    """(a partir de qual número conta como novo, base guardada para mangá não baixado)."""
    base = anterior.get("base")
    if base is None and remotos:
        base = remotos[-1]          # primeira vez: o que já existe não é novidade
    if local is not None:
        return local, base
    return (base if base is not None else float("inf")), base


def _ja_alcancou(alvo: Alvo, anterior: dict, local: float | None) -> bool:
    """Completo e você já tem o último capítulo que existia em português: não precisa olhar."""
    remoto = anterior.get("remoto_max")
    return alvo.completo and local is not None and remoto is not None and local >= remoto


def _verificar_um(alvo: Alvo, anterior: dict, sessao: requests.Session) -> dict:
    local = ultimo_baixado(alvo.pasta)
    if _ja_alcancou(alvo, anterior, local):
        return {**anterior, "titulo": alvo.titulo, "pasta": alvo.pasta, "pulado": True}
    remotos = _numeros_no_site(alvo, sessao)
    ref, base = _referencia(anterior, local, remotos)
    vistos = {n["numero"]: n["quando"] for n in anterior.get("novos", [])}
    agora = time.time()
    novos = [{"numero": n, "quando": vistos.get(n, agora)} for n in remotos if n > ref]
    return {"titulo": alvo.titulo, "fonte": alvo.fonte, "pasta": alvo.pasta, "capa": alvo.capa,
            "base": base, "remoto_max": remotos[-1] if remotos else None, "novos": novos}


def _seguidos(conta: ContaMangaDex) -> list[dict]:
    if conta.configurada():
        try:
            return memoria.salvar_seguidos(conta, conta.seguidos())
        except ErroConta as e:
            log.warning("Seguidos do MangaDex fora do ar (%s): uso a cópia salva.", e)
    return memoria.ler_seguidos()


def verificar(conta: ContaMangaDex) -> None:
    """Olha todos os mangás e grava o resultado. Se já houver uma verificação rodando, sai."""
    with _ESTADO.trava:
        if _ESTADO.verificando:
            return
        _ESTADO.verificando = True
        _ESTADO.acordar.clear()     # só agora: até aqui o pedido do botão conta como "verificando"
    try:
        anterior = _ler()["mangas"]
        sessao = requests.Session()
        sessao.headers.update({"User-Agent": "TobiMangas/1.0"})
        resultado, falhas = {}, []
        for alvo in alvos(_seguidos(conta)):
            try:
                resultado[alvo.chave] = _verificar_um(alvo, anterior.get(alvo.chave, {}), sessao)
            except (requests.RequestException, ErroHost, ValueError, KeyError) as e:
                log.warning("Novidades de %s não verificadas: %s", alvo.titulo, e)
                falhas.append(alvo.titulo)
                if alvo.chave in anterior:
                    resultado[alvo.chave] = anterior[alvo.chave]
        memoria.gravar_json(ARQUIVO, {"verificado": time.time(), "falhas": falhas, "mangas": resultado})
        log.info("Novidades verificadas: %d mangá(s), %d com falha", len(resultado), len(falhas))
    finally:
        _ESTADO.verificando = False


def _agendador(conta: ContaMangaDex) -> None:
    _ESTADO.acordar.wait(ATRASO_INICIAL)
    while True:
        try:
            verificar(conta)
        except Exception:  # o agendador não pode morrer: tenta de novo no próximo ciclo
            log.exception("Falha inesperada ao verificar novidades")
        _ESTADO.acordar.wait(INTERVALO)


def iniciar_agendador(conta: ContaMangaDex) -> None:
    threading.Thread(target=_agendador, args=(conta,), name="novidades", daemon=True).start()


def _verificando() -> bool:
    return _ESTADO.verificando or _ESTADO.acordar.is_set()


def verificar_agora() -> dict:
    if _verificando():
        return {"ok": True, "mensagem": "Já estou verificando."}
    _ESTADO.acordar.set()
    return {"ok": True, "mensagem": "Verificando capítulos novos…"}


# ---------- para a tela ----------
def _referencia_atual(m: dict) -> float | None:
    local = ultimo_baixado(m.get("pasta"))
    return local if local is not None else m.get("base")


def _id_download(chave: str) -> str:
    codigo, ident = chave.split(":", 1)
    return ident if codigo == "md" else f"{codigo}~{ident}"


def resumo() -> dict:
    """Só os mangás que ainda têm capítulo novo (o que você baixou depois some da lista)."""
    dados = _ler()
    itens = []
    for chave, m in dados["mangas"].items():
        ref = _referencia_atual(m)
        novos = [n for n in m.get("novos", []) if ref is None or n["numero"] > ref]
        if novos:
            itens.append({"chave": chave, "titulo": m.get("titulo", ""), "fonte": m.get("fonte", ""),
                          "pasta": m.get("pasta"), "capa": m.get("capa", ""), "novos": novos,
                          "na_fila": filas.na_fila(_id_download(chave))})
    itens.sort(key=lambda i: max(n["quando"] for n in i["novos"]), reverse=True)
    return {"verificado": dados["verificado"], "verificando": _verificando(),
            "falhas": dados["falhas"], "itens": itens}


def baixar(chave: str) -> dict:
    """Baixa só os capítulos novos (depois do último que você tem) de um mangá da lista."""
    m = _ler()["mangas"].get(chave)
    if m is None or ":" not in chave:
        return {"ok": False, "mensagem": "Não achei esse mangá nas novidades."}
    ref = _referencia_atual(m)
    a_partir = ref + FOLGA_NUMERO if ref is not None else None
    codigo, ident = chave.split(":", 1)
    if codigo == "md":
        return filas.iniciar(ident, "pt-br", a_partir=a_partir)
    host = HOSTS.get(codigo)
    if host is None:
        return {"ok": False, "mensagem": "Esse site não é mais suportado."}
    return filas.iniciar_host(host, ident, a_partir=a_partir)
