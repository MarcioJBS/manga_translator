"""Miniaturas das capas: uma cópia pequena em cache, para as listas não carregarem páginas inteiras."""
from __future__ import annotations

import hashlib
import logging
import threading
from pathlib import Path

from PIL import Image, ImageOps

LARGURA, ALTURA = 420, 630          # o dobro da maior capa na tela (210 px), na proporção 2:3
QUALIDADE = 82
FUNDO = (17, 23, 53)              # --painel do estilo.css, atrás de capa transparente

log = logging.getLogger("miniaturas")


def _recorte(largura: int, altura: int) -> tuple[int, int]:
    """Tamanho 2:3 da miniatura, sem ampliar imagem menor que o alvo."""
    escala = min(1.0, largura / LARGURA, altura / ALTURA)
    return max(1, round(LARGURA * escala)), max(1, round(ALTURA * escala))


def _achatar(img: Image.Image) -> Image.Image:
    """RGB em pé (rotação EXIF) e com a transparência preenchida pela cor do painel."""
    rgba = ImageOps.exif_transpose(img).convert("RGBA")
    return Image.alpha_composite(Image.new("RGBA", rgba.size, (*FUNDO, 255)), rgba).convert("RGB")


def gerar(original: Path, cache: Path) -> Path:
    """Caminho da miniatura de `original` (cria se faltar). Se não der, devolve o próprio original."""
    parcial = None
    try:
        dados = original.stat()
        nome = hashlib.sha1(str(original.resolve()).encode("utf-8")).hexdigest()
        destino = cache / f"{nome}-{dados.st_mtime_ns}-{dados.st_size}.jpg"
        if destino.is_file():
            return destino
        cache.mkdir(parents=True, exist_ok=True)
        # nome próprio por thread: dois pedidos da mesma capa não escrevem no mesmo arquivo
        parcial = cache / f"{destino.stem}.{threading.get_ident()}.tmp"
        with Image.open(original) as img:
            # o mesmo corte central que a tela já fazia (object-fit: cover)
            plana = _achatar(img)
        ImageOps.fit(plana, _recorte(*plana.size), Image.Resampling.LANCZOS).save(
            parcial, "JPEG", quality=QUALIDADE)
        parcial.replace(destino)
        for velho in cache.glob(f"{nome}-*.jpg"):
            if velho != destino:
                velho.unlink(missing_ok=True)
        return destino
    except (OSError, ValueError, Image.DecompressionBombError) as erro:
        # outro pedido da mesma capa pode ter gravado primeiro (no Windows, o replace falha)
        if parcial is not None and destino.is_file():
            return destino
        log.warning("Sem miniatura para %s: %s", original.name, erro)
        return original
    finally:
        if parcial is not None:
            parcial.unlink(missing_ok=True)
