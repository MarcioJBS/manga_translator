"""Baixa, em ordem, os capítulos de um mangá do MangaDex para capitulos_baixados.

Uso: python app/baixar_serie.py MANGA_ID [A_PARTIR_DO_CAP] [--idioma pt-br] [--traduzir]

Por padrão baixa os capítulos em inglês, só as páginas originais. Com --idioma pt-br baixa
os capítulos que já saíram em português: as páginas vão para originais/ e traduzidas_ptbr/.
Com --traduzir, depois do download chama o tradutor (tradutor/traduzir_pasta.py) como um
programa separado, sobre a pasta do mangá.

Cada capítulo vai para capitulos_baixados/<mangá>/Cap N/originais. Página já baixada é
pulada, então dá para parar e rodar de novo.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path

import requests

from config_app import CONFIG
from mangadex_dl import API_BASE, API_TIMEOUT, MangaDexDownloader
from mangadex_info import buscar_info, salvar_info
import progresso

IMAGENS = (".jpg", ".jpeg", ".png", ".webp")
IDIOMA = "en"
JA_PT = "pt-br"
# Sem isto o MangaDex esconde obras marcadas como erotica/pornographic do feed
CLASSIFICACOES = ["safe", "suggestive", "erotica", "pornographic"]
PAGINA_FEED = 100
TRADUTOR = Path(__file__).resolve().parent.parent / "tradutor" / "traduzir_pasta.py"

CODIGO_PAUSA = 3   # saída do tradutor quando para a pedido (ver traduzir_pasta.py)

log = logging.getLogger("serie")


def listar_capitulos(sessao: requests.Session, manga_id: str,
                     idioma: str = IDIOMA) -> list[tuple[float, str]]:
    """(número, id) de cada capítulo no idioma, em ordem; um por número."""
    vistos: dict[float, str] = {}
    offset = 0
    while True:
        resp = sessao.get(f"{API_BASE}/manga/{manga_id}/feed", timeout=API_TIMEOUT, params={
            "translatedLanguage[]": [idioma], "order[chapter]": "asc",
            "contentRating[]": CLASSIFICACOES,
            "limit": PAGINA_FEED, "offset": offset})
        resp.raise_for_status()
        dados = resp.json()
        for cap in dados["data"]:
            attrs = cap["attributes"]
            if attrs.get("externalUrl") or not attrs.get("chapter"):
                continue
            vistos.setdefault(float(attrs["chapter"]), cap["id"])
        offset += PAGINA_FEED
        if offset >= dados["total"]:
            return sorted(vistos.items())


def baixar_capitulo(dl: MangaDexDownloader, manga_id: str, cap_id: str,
                    ja_em_portugues: bool = False, ao_baixar=None) -> Path:
    """Baixa um capítulo e devolve a pasta dele. ao_baixar(pasta, feitas, total) a cada página."""
    info = dl.get_chapter_info(cap_id)
    pasta = dl.chapter_dir(info)
    salvar_info(dl.session, manga_id, pasta.parent)   # capa e descrição para o leitor
    originais = pasta / "originais"
    for feitas, total, _ in dl.iter_pages(cap_id, data_saver=False, originais_dir=originais):
        if ao_baixar:
            ao_baixar(pasta, feitas, total)
    todas = sorted(p for p in originais.iterdir() if p.suffix.lower() in IMAGENS)
    if ja_em_portugues:
        destino = pasta / CONFIG.translated_subdir
        destino.mkdir(parents=True, exist_ok=True)
        for p in todas:
            if not (destino / p.name).exists():
                shutil.copy2(p, destino / p.name)
    log.info("BAIXADO %s: %d páginas", pasta.name, len(todas))
    return pasta


def chamar_tradutor(pasta_manga: Path, sinal_de_pausa: Path) -> int:
    """O tradutor é outro programa: aqui só se passa a pasta do mangá (e onde olhar a pausa)."""
    log.info("Chamando o tradutor para %s", pasta_manga.name)
    return subprocess.call([sys.executable, "-u", str(TRADUTOR), str(pasta_manga)],
                           env={**os.environ, "TOBI_PAUSA": str(sinal_de_pausa)})


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    args = sys.argv[1:]
    idioma = IDIOMA
    if "--idioma" in args:
        i = args.index("--idioma")
        idioma = args[i + 1]
        args = args[:i] + args[i + 2:]
    traduzir = "--traduzir" in args
    args = [a for a in args if a != "--traduzir"]
    manga_id = args[0]
    inicio = float(args[1]) if len(args) > 1 else 0.0
    ja_em_portugues = idioma == JA_PT
    dl = MangaDexDownloader()
    capitulos = [c for c in listar_capitulos(dl.session, manga_id, idioma) if c[0] >= inicio]
    log.info("%d capítulo(s) na fila: %s", len(capitulos), ", ".join(f"{n:g}" for n, _ in capitulos))
    try:
        titulo = buscar_info(dl.session, manga_id)["titulo"] or manga_id
    except Exception:  # sem título a guia Downloads mostra o id
        titulo = manga_id
    andamento = progresso.Andamento(progresso.novo(manga_id, titulo, idioma, traduzir))
    andamento.definir_capitulos([n for n, _ in capitulos])
    pasta_manga: Path | None = None
    falhas = 0
    for numero, cap_id in capitulos:
        if andamento.pausar_se_pedido():
            log.info("PAUSADO")
            return
        andamento.capitulo(numero, estado="baixando")

        def ao_baixar(pasta: Path, feitas: int, total: int, numero: float = numero) -> None:
            andamento.pasta(pasta.parent.name)
            andamento.capitulo(numero, nome=pasta.name, paginas=total, feitas=feitas)

        try:
            pasta_manga = baixar_capitulo(dl, manga_id, cap_id, ja_em_portugues, ao_baixar).parent
            andamento.capitulo(numero, estado="ok")
        except Exception as e:  # capítulo com problema não para a fila
            falhas += 1
            log.error("CAPITULO %g não baixado: %r", numero, e)
            andamento.capitulo(numero, estado="erro")
    log.info("SERIE BAIXADA")
    if traduzir and not ja_em_portugues and pasta_manga is not None:
        if andamento.pausar_se_pedido():
            return
        andamento.etapa("traduzindo")
        codigo = chamar_tradutor(pasta_manga, progresso.caminho_pausa(manga_id))
        if codigo == CODIGO_PAUSA and andamento.pausar_se_pedido():
            return
        andamento.terminar("" if codigo == 0 else f"O tradutor terminou com erro ({codigo}).")
        sys.exit(codigo)
    andamento.terminar(f"{falhas} capítulo(s) não baixado(s)." if falhas else "")


if __name__ == "__main__":
    main()
