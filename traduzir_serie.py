"""Baixa e traduz, em ordem, os capítulos em inglês de um mangá do MangaDex.

Uso: venv/Scripts/python.exe traduzir_serie.py MANGA_ID [A_PARTIR_DO_CAP]

Cada capítulo vai para capitulos_baixados/<mangá>/Cap N/{originais,traduzidas_ptbr},
como a janela do programa faz. Página já traduzida é pulada, então dá para parar
e rodar de novo que ele continua de onde parou. Página que falha ganha mais uma
tentativa no fim do capítulo; se falhar de novo, fica de fora (não copia o original)
para a próxima execução tentar outra vez. Quando a cota diária do plano gratuito acaba
em todas as chaves, ele dorme até ela renovar e continua sozinho.
"""
from __future__ import annotations

import logging
import sys
import time
from pathlib import Path

import requests

from config import CONFIG
from mangadex_dl import API_BASE, API_TIMEOUT, MangaDexDownloader
from translator import CotaDiariaEsgotada, MangaTranslator

IMAGENS = (".jpg", ".jpeg", ".png", ".webp")
IDIOMA = "en"
PAGINA_FEED = 100
MARGEM_COTA = 120.0   # segundos a mais de espera depois que a cota diária renova

log = logging.getLogger("serie")


def listar_capitulos(sessao: requests.Session, manga_id: str) -> list[tuple[float, str]]:
    """(número, id) de cada capítulo em inglês, em ordem; um por número."""
    vistos: dict[float, str] = {}
    offset = 0
    while True:
        resp = sessao.get(f"{API_BASE}/manga/{manga_id}/feed", timeout=API_TIMEOUT, params={
            "translatedLanguage[]": [IDIOMA], "order[chapter]": "asc",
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


def traduzir(tr: MangaTranslator, paginas: list[Path], destino: Path) -> list[Path]:
    """Traduz as páginas uma a uma; devolve as que falharam."""
    falhas = []
    for p in paginas:
        while True:
            t0 = time.perf_counter()
            try:
                n = tr.translate_page(p, destino / p.name)
                log.info("OK %s: %d bloco(s), %.0fs", p.name, n, time.perf_counter() - t0)
            except CotaDiariaEsgotada as e:
                # Plano gratuito: espera a cota renovar e tenta a mesma página de novo
                log.warning("PAUSA %s: %s Dormindo até lá.", p.name, e)
                time.sleep(e.espera + MARGEM_COTA)
                continue
            except Exception as e:  # registra e segue para a próxima página
                log.error("FALHOU %s (%.0fs): %r", p.name, time.perf_counter() - t0, e)
                falhas.append(p)
            break
    return falhas


def fazer_capitulo(dl: MangaDexDownloader, tr: MangaTranslator, cap_id: str) -> None:
    info = dl.get_chapter_info(cap_id)
    pasta = dl.chapter_dir(info)
    originais, destino = pasta / "originais", pasta / CONFIG.translated_subdir
    for _ in dl.iter_pages(cap_id, data_saver=False, originais_dir=originais):
        pass
    destino.mkdir(parents=True, exist_ok=True)
    todas = sorted(p for p in originais.iterdir() if p.suffix.lower() in IMAGENS)
    a_fazer = [p for p in todas if not (destino / p.name).exists()]
    log.info("CAPITULO %s: %d páginas, %d a fazer", pasta.name, len(todas), len(a_fazer))
    t0 = time.perf_counter()
    falhas = traduzir(tr, a_fazer, destino)
    if falhas:
        log.info("Tentando de novo: %s", ", ".join(p.name for p in falhas))
        falhas = traduzir(tr, falhas, destino)
    log.info("FIM %s: %d/%d ok em %.1f min. Falhas: %s", pasta.name, len(a_fazer) - len(falhas),
             len(a_fazer), (time.perf_counter() - t0) / 60,
             ", ".join(p.name for p in falhas) or "nenhuma")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    manga_id = sys.argv[1]
    inicio = float(sys.argv[2]) if len(sys.argv) > 2 else 0.0
    chaves = [k.strip() for k in (Path(__file__).parent / "gemini_keys.txt")
              .read_text(encoding="utf-8").splitlines() if k.strip()]
    dl = MangaDexDownloader()
    tr = MangaTranslator(api_keys=chaves)
    capitulos = [c for c in listar_capitulos(dl.session, manga_id) if c[0] >= inicio]
    log.info("%d capítulo(s) na fila: %s", len(capitulos), ", ".join(f"{n:g}" for n, _ in capitulos))
    for numero, cap_id in capitulos:
        try:
            fazer_capitulo(dl, tr, cap_id)
        except Exception as e:  # capítulo com problema não para a fila
            log.error("CAPITULO %g não feito: %r", numero, e)
    log.info("SERIE TERMINADA")


if __name__ == "__main__":
    main()
