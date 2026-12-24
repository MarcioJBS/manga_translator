"""Imagens leves em AVIF, guardadas em cache: miniaturas das capas e as páginas do leitor.

O original nunca é alterado. Se não der para converter (ou não valer a pena), ele é servido como está.
"""
from __future__ import annotations

import hashlib
import logging
import threading
from collections.abc import Callable
from pathlib import Path

from PIL import Image, ImageOps

LARGURA, ALTURA = 420, 630          # o dobro da maior capa na tela (210 px), na proporção 2:3
QUALIDADE_CAPA = 75
QUALIDADE_PAGINA = 80               # alto o bastante para o texto dos balões ficar nítido
VELOCIDADE = 8                      # 0 a 10: codifica rápido, o leitor não fica esperando
FUNDO = (17, 23, 53)                # --painel do estilo.css, atrás de capa transparente
LADO_MAXIMO = 16_384               # tiras mais altas podem virar um AVIF que não abre
JA_LEVES = {".webp", ".avif", ".gif"}

log = logging.getLogger("miniaturas")


def _recorte(largura: int, altura: int) -> tuple[int, int]:
    """Tamanho 2:3 da miniatura, sem ampliar imagem menor que o alvo."""
    escala = min(1.0, largura / LARGURA, altura / ALTURA)
    return max(1, round(LARGURA * escala)), max(1, round(ALTURA * escala))


def _achatar(img: Image.Image) -> Image.Image:
    """RGB em pé (rotação EXIF) e com a transparência preenchida pela cor do painel."""
    rgba = ImageOps.exif_transpose(img).convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", rgba.size, (*FUNDO, 255)), rgba).convert("RGB")


def _salvar_capa(original: Path, destino: Path) -> None:
    with Image.open(original) as img:
        plana = _achatar(img)
    # o mesmo corte central que a tela já fazia (object-fit: cover)
    ImageOps.fit(plana, _recorte(*plana.size), Image.Resampling.LANCZOS).save(
        destino, "AVIF", quality=QUALIDADE_CAPA, speed=VELOCIDADE)


def _salvar_pagina(original: Path, destino: Path) -> None:
    with Image.open(original) as img:
        # grande demais, ou cinza de 16 bits (a conversão estouraria para branco): não converte
        if max(img.size) > LADO_MAXIMO or img.mode.startswith(("I", "F")):
            destino.write_bytes(b"")
            return
        em_pe = ImageOps.exif_transpose(img)
        modo = "RGBA" if em_pe.has_transparency_data else "RGB"
        em_pe.convert(modo).save(destino, "AVIF", quality=QUALIDADE_PAGINA, speed=VELOCIDADE)
    if destino.stat().st_size >= original.stat().st_size:
        destino.write_bytes(b"")   # marca "não compensa": da próxima vez nem tenta


def _destino(original: Path, cache: Path) -> tuple[str, Path]:
    dados = original.stat()
    nome = hashlib.sha1(str(original.resolve()).encode("utf-8")).hexdigest()
    return nome, cache / f"{nome}-{dados.st_mtime_ns}-{dados.st_size}.avif"


def pronta(original: Path, cache: Path) -> Path | None:
    """A versão já convertida (ou o original, se não compensa); None se ainda falta converter."""
    destino = _destino(original, cache)[1]
    if not destino.is_file():
        return None
    return destino if destino.stat().st_size else original


def _em_cache(original: Path, cache: Path, converter: Callable[[Path, Path], None]) -> Path:
    parcial = None
    try:
        nome, destino = _destino(original, cache)
        if not destino.is_file():
            cache.mkdir(parents=True, exist_ok=True)
            # nome próprio por thread: dois pedidos da mesma imagem não escrevem no mesmo arquivo
            parcial = cache / f"{destino.stem}.{threading.get_ident()}.tmp"
            converter(original, parcial)
            parcial.replace(destino)
            for velho in cache.glob(f"{nome}-*.avif"):
                if velho != destino:
                    velho.unlink(missing_ok=True)
        return destino if destino.stat().st_size else original
    except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as erro:
        # outro pedido da mesma imagem pode ter gravado primeiro (no Windows, o replace falha)
        if parcial is not None and destino.is_file() and destino.stat().st_size:
            return destino
        log.warning("Sem versão leve de %s: %s", original.name, erro)
        return original
    finally:
        if parcial is not None:
            parcial.unlink(missing_ok=True)


def gerar(original: Path, cache: Path) -> Path:
    """Miniatura 2:3 da capa (ou o próprio original, se não der)."""
    return _em_cache(original, cache, _salvar_capa)


def pagina(original: Path, cache: Path) -> Path:
    """A página no mesmo tamanho, em AVIF, quando fica menor que o original."""
    if original.suffix.lower() in JA_LEVES:
        return original
    return _em_cache(original, cache, _salvar_pagina)
