"""Etapa 2: tipografia. Escreve as traduções na imagem limpa.

Cada balão recebe o maior tamanho de fonte que cabe nele. Para manter a página
consistente, nenhum balão passa de (1 + VARIACAO) vezes a mediana de tamanho da
página. Um balão apertado que só cabe em fonte menor continua menor, porque o
texto precisa caber.

Uso isolado, depois de editar o JSON da etapa 1 (não gasta API):
    python tipografia.py teste_saida\\etapas\\009_limpa.png teste_saida\\etapas\\009.json teste_saida\\009_nova.jpg
"""
from __future__ import annotations

import json
import logging
import re
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config import CONFIG

log = logging.getLogger(__name__)

MARGEM = 0.84        # fração da área do balão usada pelo texto
ESPACO_LINHA = 4     # espaço entre linhas, em pixels
LIMIAR_ESCURO = 110  # mediana da área abaixo disso = fundo escuro
VARIACAO = 0.15      # nenhum balão passa de (1 + VARIACAO) vezes a mediana da página
_CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uff00-\uffef]")
_TAMANHOS = sorted(set(CONFIG.font_sizes), reverse=True)


@lru_cache(maxsize=None)
def load_font(size: int):
    candidatas: list[str] = []
    if CONFIG.fonts_dir.is_dir():
        arquivos = sorted(CONFIG.fonts_dir.glob("*.ttf")) + sorted(CONFIG.fonts_dir.glob("*.otf"))
        candidatas += [str(p) for p in arquivos]
    candidatas += list(CONFIG.font_candidates)
    for nome in candidatas:
        try:
            return ImageFont.truetype(nome, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)  # Pillow >= 10.1
    except TypeError:
        return ImageFont.load_default()


def caminhos_etapas(output_path: Path | str) -> tuple[Path, Path]:
    """Imagem limpa e JSON, numa pasta 'etapas' ao lado da saída."""
    out = Path(output_path)
    base = out.parent / "etapas"
    return base / f"{out.stem}_limpa.png", base / f"{out.stem}.json"


def _largura(draw: ImageDraw.ImageDraw, texto: str, font) -> int:
    l, _, r, _ = draw.textbbox((0, 0), texto, font=font)
    return r - l


def _medidas(draw: ImageDraw.ImageDraw, texto: str, font) -> tuple[int, int, int, int]:
    """(largura, altura, deslocamento_x, deslocamento_y) do bloco quebrado."""
    l, t, r, b = draw.multiline_textbbox(
        (0, 0), texto, font=font, spacing=ESPACO_LINHA, align="center"
    )
    return r - l, b - t, l, t


def _greedy(draw: ImageDraw.ImageDraw, palavras: list[str], font, max_w: int) -> list[str]:
    linhas: list[str] = []
    atual = ""
    for p in palavras:
        teste = f"{atual} {p}".strip()
        if not atual or _largura(draw, teste, font) <= max_w:
            atual = teste
        else:
            linhas.append(atual)
            atual = p
    if atual:
        linhas.append(atual)
    return linhas


def _quebra_equilibrada(draw: ImageDraw.ImageDraw, texto: str, font, max_w: int) -> list[str] | None:
    """Menor número de linhas, com a menor largura possível (linhas parecidas).
    None se alguma palavra não cabe na largura."""
    palavras = texto.split()
    if not palavras:
        return []
    mais_larga = max(_largura(draw, p, font) for p in palavras)
    if mais_larga > max_w:
        return None
    melhor = _greedy(draw, palavras, font, max_w)
    n = len(melhor)
    lo, hi = mais_larga, max_w
    while hi - lo > 2:
        meio = (lo + hi) // 2
        cand = _greedy(draw, palavras, font, meio)
        if len(cand) <= n:
            melhor = cand
            hi = meio
        else:
            lo = meio
    return melhor


def _ajusta(draw: ImageDraw.ImageDraw, texto: str, font, bw: int, bh: int) -> str | None:
    linhas = _quebra_equilibrada(draw, texto, font, bw)
    if linhas is None:
        return None
    q = "\n".join(linhas)
    _, th, _, _ = _medidas(draw, q, font)
    return q if th <= bh else None


def _melhor_tamanho(draw: ImageDraw.ImageDraw, texto: str, bw: int, bh: int) -> tuple[int, str]:
    """Maior tamanho em que este texto cabe neste balão, com a quebra dele."""
    for size in _TAMANHOS:
        q = _ajusta(draw, texto, load_font(size), bw, bh)
        if q is not None:
            return size, q
    size = CONFIG.min_font_size
    log.warning("Texto não coube no balão nem no menor tamanho (%d): %r", size, texto[:40])
    return size, "\n".join(_greedy(draw, texto.split(), load_font(size), bw))


def _planeja(draw: ImageDraw.ImageDraw, textos: list[str],
             dims: list[tuple[int, int]]) -> list[tuple[int, str]]:
    """Tamanho e quebra de cada balão. Limita os balões grandes à faixa da página."""
    ideais = [_melhor_tamanho(draw, t, bw, bh) for t, (bw, bh) in zip(textos, dims)]
    if not ideais:
        return []

    mediana = float(np.median([size for size, _ in ideais]))
    teto = int(round(mediana * (1 + VARIACAO)))

    plano: list[tuple[int, str]] = []
    for (size, q), texto, (bw, bh) in zip(ideais, textos, dims):
        if size > teto:
            q_teto = _ajusta(draw, texto, load_font(teto), bw, bh)
            if q_teto is not None:
                size, q = teto, q_teto
        plano.append((size, q))
    log.debug("Tamanhos da página (mediana %.0f, teto %d): %s",
              mediana, teto, [s for s, _ in plano])
    return plano


def renderizar(pil: Image.Image, alvos: list[tuple[int, int, int, int]],
               textos: list[str]) -> Image.Image:
    """Escreve os textos nas áreas indicadas, com tamanho por balão."""
    if not alvos:
        return pil

    w, h = pil.size
    limites = [(max(0, x1), max(0, y1), min(w, x2), min(h, y2)) for x1, y1, x2, y2 in alvos]

    gray = np.asarray(pil.convert("L"))
    escuros = []
    for x1, y1, x2, y2 in limites:
        regiao = gray[y1:y2, x1:x2]
        escuros.append(regiao.size > 0 and float(np.median(regiao)) < LIMIAR_ESCURO)

    dims = [(max(20, int((x2 - x1) * MARGEM)), max(20, int((y2 - y1) * MARGEM)))
            for x1, y1, x2, y2 in limites]

    draw = ImageDraw.Draw(pil)
    plano = _planeja(draw, textos, dims)

    for (x1, y1, x2, y2), (size, q), escuro in zip(limites, plano, escuros):
        if not q or x2 <= x1 or y2 <= y1:
            continue
        font = load_font(size)
        bw, bh = x2 - x1, y2 - y1
        tw, th, dx, dy = _medidas(draw, q, font)
        tx = x1 + (bw - tw) / 2 - dx
        ty = y1 + (bh - th) / 2 - dy
        if escuro:
            cor, espessura, contorno = "white", 2, "black"
        else:
            cor, espessura, contorno = "black", 0, None
        draw.multiline_text(
            (tx, ty), q, font=font, fill=cor, align="center",
            spacing=ESPACO_LINHA, stroke_width=espessura, stroke_fill=contorno,
        )
    return pil


def renderizar_json(cleaned_path: Path | str, json_path: Path | str,
                    output_path: Path | str) -> int:
    """Lê a imagem limpa e o JSON da etapa 1 e grava a página final.

    Formato: {"blocos": [{"original", "traducao", "caixa", "area"}]}.
    Escreve na 'area' (balão) quando existe, senão na 'caixa'.
    """
    dados = json.loads(Path(json_path).read_text(encoding="utf-8"))
    alvos: list[tuple[int, int, int, int]] = []
    textos: list[str] = []
    for bloco in dados.get("blocos", []):
        texto = (bloco.get("traducao") or "").strip()
        caixa = bloco.get("caixa")
        if not texto or not caixa or len(caixa) != 4:
            continue
        if _CJK_RE.search(texto):
            log.warning("Bloco pulado (japonês/chinês): %r", texto)
            continue
        area = bloco.get("area")
        escolhida = area if area and len(area) == 4 else caixa
        alvos.append(tuple(int(v) for v in escolhida))
        textos.append(texto.upper() if CONFIG.texto_maiusculo else texto)

    pil = Image.open(cleaned_path).convert("RGB")
    renderizar(pil, alvos, textos)

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    kwargs = {"quality": 95} if out.suffix.lower() in (".jpg", ".jpeg", ".webp") else {}
    pil.save(out, **kwargs)
    return len(textos)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        print("Uso: python tipografia.py limpa.png bloco.json saida.png")
        sys.exit(1)
    n = renderizar_json(sys.argv[1], sys.argv[2], sys.argv[3])
    print(f"{n} bloco(s) -> {sys.argv[3]}")