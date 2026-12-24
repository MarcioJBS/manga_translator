"""Traduz as páginas de uma pasta de mangá. Não baixa nada: só lê originais/ e grava traduzidas_ptbr/.

Uso: python tradutor/traduzir_pasta.py "capitulos_baixados/<Mangá>" [--cap "Cap 2" --cap "Cap 3"]
     python tradutor/traduzir_pasta.py "capitulos_baixados/<Mangá>/Cap 2"

Aceita a pasta do mangá (traduz todos os capítulos) ou a de um capítulo só. Página já
traduzida é pulada, então dá para parar e rodar de novo e ele continua de onde parou.
Página que falha ganha mais uma tentativa no fim do capítulo; se falhar de novo, fica de
fora (não copia o original) para a próxima execução tentar outra vez. Quando a cota diária
do plano gratuito acaba em todas as chaves, ele dorme até ela renovar e continua sozinho.
"""
from __future__ import annotations

import logging
import os
import re
import sys
import time
from pathlib import Path

from config import CONFIG
from translator import CotaDiariaEsgotada, MangaTranslator

IMAGENS = (".jpg", ".jpeg", ".png", ".webp")
ORIGINAIS = "originais"
MARGEM_COTA = 120.0   # segundos a mais de espera depois que a cota diária renova

CODIGO_PAUSA = 3      # saída quando o app pede pausa
PASSO_ESPERA = 5.0    # de quantos em quantos segundos olha o pedido de pausa enquanto dorme

log = logging.getLogger("tradutor")


class Pausa(Exception):
    """O app pediu para parar (arquivo indicado em TOBI_PAUSA)."""


def conferir_pausa() -> None:
    sinal = os.environ.get("TOBI_PAUSA")
    if sinal and Path(sinal).exists():
        raise Pausa


def dormir(segundos: float) -> None:
    fim = time.monotonic() + segundos
    while time.monotonic() < fim:
        conferir_pausa()
        time.sleep(min(PASSO_ESPERA, max(fim - time.monotonic(), 0)))


def _ordem_natural(pasta: Path) -> list[float]:
    return [float(n) for n in re.findall(r"\d+(?:\.\d+)?", pasta.name)]


def achar_capitulos(alvo: Path, so_estes: list[str] | None = None) -> list[Path]:
    """Pastas de capítulo (as que têm originais/) dentro do alvo, em ordem numérica."""
    if (alvo / ORIGINAIS).is_dir():
        return [alvo]
    capitulos = sorted((p for p in alvo.iterdir() if (p / ORIGINAIS).is_dir()), key=_ordem_natural)
    return [p for p in capitulos if p.name in so_estes] if so_estes else capitulos


def traduzir(tr: MangaTranslator, paginas: list[Path], destino: Path) -> list[Path]:
    """Traduz as páginas uma a uma; devolve as que falharam."""
    falhas = []
    for p in paginas:
        while True:
            conferir_pausa()
            t0 = time.perf_counter()
            try:
                n = tr.translate_page(p, destino / p.name)
                log.info("OK %s: %d bloco(s), %.0fs", p.name, n, time.perf_counter() - t0)
            except CotaDiariaEsgotada as e:
                # Plano gratuito: espera a cota renovar e tenta a mesma página de novo
                log.warning("PAUSA %s: %s Dormindo até lá.", p.name, e)
                dormir(e.espera + MARGEM_COTA)
                continue
            except Exception as e:  # registra e segue para a próxima página
                log.error("FALHOU %s (%.0fs): %r", p.name, time.perf_counter() - t0, e)
                falhas.append(p)
            break
    return falhas


def traduzir_capitulo(tr: MangaTranslator, pasta: Path) -> None:
    originais, destino = pasta / ORIGINAIS, pasta / CONFIG.translated_subdir
    todas = sorted(p for p in originais.iterdir() if p.suffix.lower() in IMAGENS)
    destino.mkdir(parents=True, exist_ok=True)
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
    args = sys.argv[1:]
    so_estes: list[str] = []
    while "--cap" in args:
        i = args.index("--cap")
        so_estes.append(args[i + 1])
        args = args[:i] + args[i + 2:]
    if len(args) != 1 or not Path(args[0]).is_dir():
        sys.exit(__doc__)
    capitulos = achar_capitulos(Path(args[0]), so_estes)
    if not capitulos:
        sys.exit("Nenhum capítulo com a pasta 'originais' encontrado.")
    if not CONFIG.keys_file.is_file():
        sys.exit(f"Faltam as chaves do Gemini em {CONFIG.keys_file}.")
    chaves = [k.strip() for k in CONFIG.keys_file.read_text(encoding="utf-8").splitlines() if k.strip()]
    tr = MangaTranslator(api_keys=chaves)
    for pasta in capitulos:
        try:
            traduzir_capitulo(tr, pasta)
        except Pausa:
            log.info("TRADUÇÃO PAUSADA")
            sys.exit(CODIGO_PAUSA)
        except Exception as e:  # capítulo com problema não para os outros
            log.error("CAPITULO %s não feito: %r", pasta.name, e)
    log.info("TRADUÇÃO TERMINADA")


if __name__ == "__main__":
    main()
