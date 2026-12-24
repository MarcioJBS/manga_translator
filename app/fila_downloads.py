"""Fila de downloads do app: inicia o baixar_serie.py e resume o andamento para a guia Downloads.

O trabalho pesado roda em outro processo (baixar_serie.py); este módulo só o dispara e lê o
estado que ele grava em app/downloads/<id>.json (ver progresso.py).
"""
from __future__ import annotations

import hashlib
import logging
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests

import ocultos
import progresso
from baixar_host import de_url
from config_app import CONFIG
from hosts import HOSTS, ErroHost, Host, id_valido as slug_valido
from mangadex_dl import API_BASE, API_TIMEOUT

RAIZ = Path(__file__).resolve().parent
LOGS = RAIZ / "logs"
BIBLIOTECA = CONFIG.output_dir
IMAGENS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
CAPAS = ("capa.jpg", "capa.png", "capa.webp")   # os hosts gravam a capa no formato que o site serve
CLASSIFICACOES = ["safe", "suggestive", "erotica", "pornographic"]
MODOS = ("pt-br", "traduzir", "auto")
FONTE_TRADUCAO = "Tradução"       # trabalho que só traduz o que já está na biblioteca
RECENTES_MAX = 12
CAP_MAXIMO = 1_000_000          # fim da faixa "do capítulo X em diante" no --caps
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_LINK = re.compile(rf"(?:mangadex\.org/title/)?({_UUID})", re.I)

log = logging.getLogger("leitor")
FILAS: dict[str, subprocess.Popen] = {}   # mangadex_id -> processo aberto por este leitor


def na_fila(manga_id: str) -> bool:
    proc = FILAS.get(manga_id)
    return proc is not None and proc.poll() is None


def _abrir_processo(download_id: str, args: list[str]) -> None:
    LOGS.mkdir(exist_ok=True)
    nome_log = re.sub(r"[^A-Za-z0-9._-]", "_", download_id)[:60]
    with open(LOGS / f"fila_{nome_log}.log", "a", encoding="utf-8") as saida:
        FILAS[download_id] = subprocess.Popen(
            [sys.executable, "-u", *args], cwd=RAIZ, stdout=saida, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def iniciar_link(link: str, modo: str = "pt-br") -> dict:
    """Link colado na janela do "+": obra do MangaDex ou de um host (ou id do MangaDex)."""
    texto = (link or "").strip()
    achado = _LINK.search(texto)
    if achado and ("mangadex.org" in texto.lower() or not texto.lower().startswith("http")):
        return iniciar(achado.group(1).lower(), modo)
    if texto.lower().startswith("http"):
        try:
            host, slug = de_url(texto)
        except ErroHost as e:
            return {"ok": False, "mensagem": str(e)}
        if modo == "traduzir":
            return {"ok": False, "mensagem": f"O {host.nome} já publica em português, não precisa traduzir. "
                    "Escolha “Só os capítulos que já estão em português”."}
        return iniciar_host(host, slug)
    return {"ok": False, "mensagem": "Não achei um link de obra do MangaDex ou de um site suportado nesse texto."}


def iniciar_host(host: Host, slug: str, a_partir: float | None = None) -> dict:
    """a_partir: só os capítulos com número a partir desse (a aba Novidades usa)."""
    if not slug_valido(slug):
        return {"ok": False, "mensagem": "Esse endereço de obra não parece válido."}
    download_id = f"{host.codigo}~{slug}"
    if na_fila(download_id):
        return {"ok": True, "id": download_id, "mensagem": "Essa obra já está sendo baixada."}
    progresso.limpar_pausa(download_id)
    titulo = slug.replace("-", " ").title()   # o baixador troca pelo título real logo em seguida
    progresso.novo(download_id, titulo, "pt-br", False, host.nome, slug)
    filtro = ["--caps", f"{a_partir}-{CAP_MAXIMO}"] if a_partir is not None else []
    _abrir_processo(download_id, [str(RAIZ / "baixar_host.py"), host.codigo, slug, *filtro])
    log.info("Download iniciado: %s (%s)", slug, host.nome)
    return {"ok": True, "id": download_id, "titulo": titulo,
            "mensagem": f"Baixando “{titulo}” do {host.nome}."}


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


def iniciar(manga_id: str, modo: str = "auto", a_partir: float | None = None) -> dict:
    """modo: 'pt-br' só baixa o que já está em português; 'traduzir' baixa em inglês e traduz;
    'auto' usa pt-br se existir e senão traduz. a_partir: só capítulos a partir desse número."""
    if modo not in MODOS:
        return {"ok": False, "mensagem": "Modo de download inválido."}
    if na_fila(manga_id):
        return {"ok": True, "mensagem": "Esse mangá já está sendo baixado."}
    try:
        with ThreadPoolExecutor(max_workers=2) as juntas:   # uma não depende da outra
            obra, portugues = juntas.submit(_consultar_obra, manga_id), juntas.submit(_tem_pt, manga_id)
            attrs, tem_pt = obra.result(), portugues.result()
    except requests.RequestException as e:
        return {"ok": False, "mensagem": f"Sem conexão com o MangaDex: {e}"}
    if modo == "pt-br" and not tem_pt:
        return {"ok": False, "mensagem": "Essa obra não tem capítulos em português no MangaDex."}
    em_pt = tem_pt if modo == "auto" else modo == "pt-br"
    titulo = _titulo(attrs, manga_id)
    progresso.limpar_pausa(manga_id)
    progresso.novo(manga_id, titulo, "pt-br" if em_pt else "en", not em_pt)
    args = [str(RAIZ / "baixar_serie.py"), manga_id, *([str(a_partir)] if a_partir is not None else [])]
    args += ["--idioma", "pt-br"] if em_pt else ["--traduzir"]
    _abrir_processo(manga_id, args)
    log.info("Download iniciado: %s (%s)", titulo, "pt-br do MangaDex" if em_pt else "tradução")
    return {"ok": True, "id": manga_id, "titulo": titulo,
            "mensagem": f"Baixando “{titulo}” em português do MangaDex." if em_pt
            else f"Baixando e traduzindo “{titulo}”."}


def _falta_traduzir(pasta_cap: Path) -> bool:
    originais = pasta_cap / "originais"
    return originais.is_dir() and _contar(originais) > _contar(pasta_cap / CONFIG.translated_subdir)


def _traducao_em_curso() -> str | None:
    """Título da obra que está sendo traduzida agora, se houver."""
    return next((e["titulo"] for e in progresso.listar()
                 if e.get("traduzir") and _estado_real(e) in progresso.EM_ANDAMENTO), None)


def iniciar_traducao(pasta: str, capitulos: list[str]) -> dict:
    """Traduz capítulos que já estão na biblioteca (botão "Traduzir" da página do mangá)."""
    obra = (BIBLIOTECA / pasta).resolve()
    if obra.parent != BIBLIOTECA.resolve() or not obra.is_dir():
        return {"ok": False, "mensagem": "Não achei esse mangá na biblioteca."}
    existentes = {c.name: c for c in obra.iterdir() if c.is_dir()}
    escolhidos = [n for n in capitulos if n in existentes and _falta_traduzir(existentes[n])]
    if not escolhidos:
        return {"ok": False, "mensagem": "Escolha pelo menos um capítulo que falte traduzir."}
    ocupado = _traducao_em_curso()
    if ocupado in ocultos.ids():   # não citar o título (nem mandar pausar: não aparece em Downloads)
        return {"ok": False, "mensagem": "Já há uma tradução em andamento. Espere terminar."}
    if ocupado:
        return {"ok": False, "mensagem": f"Já estou traduzindo “{ocupado}”. Espere terminar ou pause."}
    download_id = "traducao~" + hashlib.sha1(obra.name.encode("utf-8")).hexdigest()[:16]
    progresso.limpar_pausa(download_id)
    estado = progresso.novo(download_id, obra.name, "en", True, FONTE_TRADUCAO, obra.name)
    progresso.escrever(download_id, {**estado, "estado": "traduzindo", "pasta": obra.name, "capitulos": [
        {"numero": None, "nome": n, "estado": "ok", "paginas": p, "feitas": p}
        for n, p in ((n, _contar(existentes[n] / "originais")) for n in escolhidos)]})
    _abrir_processo(download_id, [str(RAIZ / "traduzir_app.py"), download_id, obra.name, *escolhidos])
    log.info("Tradução iniciada: %s (%d capítulos)", obra.name, len(escolhidos))
    return {"ok": True, "id": download_id, "mensagem": f"Traduzindo “{obra.name}”."}


def pausar(manga_id: str) -> dict:
    """Pede a pausa; o processo para quando terminar o capítulo (ou a página, se está traduzindo)."""
    estado = progresso.ler(manga_id) if progresso.id_valido(manga_id) else None
    if estado is None or _estado_real(estado) not in progresso.EM_ANDAMENTO:
        return {"ok": False, "mensagem": "Esse download não está em andamento."}
    progresso.pedir_pausa(manga_id)
    return {"ok": True}


def remover(manga_id: str) -> dict:
    """Tira da lista um download parado. Nada é apagado da biblioteca."""
    estado = progresso.ler(manga_id) if progresso.id_valido(manga_id) else None
    if estado is None:
        return {"ok": False, "mensagem": "Não achei esse download."}
    if na_fila(manga_id) or _estado_real(estado) in progresso.EM_ANDAMENTO:
        return {"ok": False, "mensagem": "Pause o download antes de remover."}
    progresso.remover(manga_id)
    return {"ok": True}


def _continuar_de(estado: dict) -> float | None:
    """Primeiro capítulo que faltava quando pausou; None = a obra inteira (o baixado é pulado)."""
    faltam = [c["numero"] for c in estado.get("capitulos", []) if c["estado"] != "ok"]
    return min(faltam) if faltam and None not in faltam else None


def reiniciar(manga_id: str) -> dict:
    """Recomeça um download que falhou, foi interrompido ou pausado. O que já foi baixado é pulado."""
    estado = progresso.ler(manga_id) if progresso.id_valido(manga_id) else None
    if estado is None:
        return {"ok": False, "mensagem": "Não achei esse download."}
    real = _estado_real(estado)
    if real not in ("erro", "interrompido", "pausado"):
        return {"ok": False, "mensagem": "Só dá para reiniciar um download que está parado."}
    if estado.get("fonte") == FONTE_TRADUCAO:
        return iniciar_traducao(estado["obra"], [c["nome"] for c in estado.get("capitulos", [])])
    a_partir = _continuar_de(estado) if real == "pausado" else None
    if "~" in manga_id:   # download de um host (AstraToons, Tsundoku…)
        codigo = manga_id.split("~", 1)[0]
        host = HOSTS.get(codigo)
        return iniciar_host(host, estado.get("obra") or manga_id.split("~", 1)[1], a_partir) if host else \
            {"ok": False, "mensagem": "Esse site não é mais suportado."}
    return iniciar(manga_id, "traduzir" if estado.get("traduzir") else "pt-br", a_partir)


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
    so_estes = ({c["nome"] for c in estado.get("capitulos", [])}
                if estado.get("fonte") == FONTE_TRADUCAO else None)
    for cap in pasta.iterdir():
        if so_estes is not None and cap.name not in so_estes:
            continue
        total += _contar(cap / "originais")
        feitas += _contar(cap / "traduzidas_ptbr")
    return feitas, total


def _capa(estado: dict) -> str | None:
    pasta = estado.get("pasta")
    if not pasta:
        return None
    return next((f"{pasta}/{nome}" for nome in CAPAS if (BIBLIOTECA / pasta / nome).is_file()), None)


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
    pausando = real in progresso.EM_ANDAMENTO and progresso.caminho_pausa(estado["manga_id"]).exists()
    return {"id": estado["manga_id"], "titulo": estado["titulo"], "estado": real, "pausando": pausando,
            "fonte": estado.get("fonte", "MangaDex"),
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
    estado = progresso.ler(manga_id) if progresso.id_valido(manga_id) else None
    if estado is None:
        return None
    pasta = BIBLIOTECA / (estado.get("pasta") or "\0")
    capitulos = []
    for cap in estado.get("capitulos", []):
        pasta_cap = pasta / cap["nome"]
        capitulos.append({**cap, "originais": _contar(pasta_cap / "originais"),
                          "traduzidas": _contar(pasta_cap / "traduzidas_ptbr")})
    return {**_resumo(estado), "capitulos": capitulos}
