"""Etapa 1: limpeza. Remove o texto original e mantém a arte e as onomatopeias.

Dentro de balão claro (balao.py): remove só os traços do texto e reconstrói o fundo
pelos pixels vizinhos (cv2.inpaint).

Fora de balão:
- a busca cresce EXPANDE (20%) do tamanho da caixa do Gemini, em cada lado;
- o tamanho de uma letra vem do próprio texto: a mediana da altura dos traços que
  estão dentro da caixa. Fora dela, só sai o que tem tamanho de letra;
- áreas listadas em protegidas.json nunca são tocadas (use para onomatopeias).

Fundo com arte ou trama: a região vai para o LaMa (feito em translator.py).
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np

from balao import BRANCO, achar_balao

BASE_DIR = Path(__file__).resolve().parent
PROTEGIDAS_PATH = BASE_DIR / "protegidas.json"

DIFF = 40               # diferença de brilho que separa traço de texto do fundo
UNIFORME_STD = 14.0     # desvio do fundo abaixo disso = fundo liso (inpaint)
PAD = 4                 # margem mínima ao redor da caixa
EXPANDE = 0.20          # fora de balão, a busca cresce 20% do tamanho da caixa em cada lado
FOLGA_BOX = 3           # tolerância (px) para traços que passam um pouco da caixa
LETRA_MIN_FRAC = 0.2    # traço menor que isto * altura de referência não é letra
LETRA_MAX_FRAC = 1.6    # traço mais alto que isto * altura de referência não é letra
PROPORCAO_MAX = 3.0     # traço mais comprido que isto (lado maior / menor) é linha, não letra
DILATA_BALAO = 2        # dilatações da máscara dentro do balão
DILATA_FORA = 1         # dilatações da máscara fora do balão
RAIO_INPAINT = 3

_K3 = np.ones((3, 3), np.uint8)


def carregar_protegidas(nome_imagem: str) -> list[tuple[int, int, int, int]]:
    """Áreas que nunca podem ser apagadas, lidas de protegidas.json.

    Formato do arquivo, com o nome da imagem como chave e coordenadas em pixels:
    {"009.jpg": [[x1, y1, x2, y2], [x1, y1, x2, y2]]}
    """
    if not PROTEGIDAS_PATH.exists():
        return []
    try:
        dados = json.loads(PROTEGIDAS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(dados, dict):
        return []
    caixas = dados.get(nome_imagem, [])
    return [tuple(int(v) for v in c) for c in caixas if isinstance(c, list) and len(c) == 4]


def _altura_de_referencia(stats: np.ndarray, ix1: int, iy1: int, ix2: int, iy2: int,
                          bw: int, bh: int) -> int:
    """Altura típica de uma letra deste texto: mediana dos traços que cabem na caixa.
    Se a caixa não tiver traço nenhum que caiba, usa metade da altura da caixa."""
    alturas = []
    for x, y, cw, ch, area in stats[1:]:
        dentro = (x >= ix1 - FOLGA_BOX and y >= iy1 - FOLGA_BOX
                  and x + cw <= ix2 + FOLGA_BOX and y + ch <= iy2 + FOLGA_BOX)
        if dentro and ch <= bh and cw <= bw and area >= 4:
            alturas.append(int(ch))
    if alturas:
        return max(6, int(np.median(alturas)))
    return max(6, bh // 2)


def _e_letra(cw: int, ch: int, h_ref: int) -> bool:
    """Traço com tamanho e proporção de letra (inclui i e pontos de pontuação)."""
    if ch < LETRA_MIN_FRAC * h_ref or ch > LETRA_MAX_FRAC * h_ref:
        return False
    if cw > LETRA_MAX_FRAC * h_ref * 1.25:
        return False
    return max(cw, ch) / max(1, min(cw, ch)) <= PROPORCAO_MAX


def _apaga_protegidas(mask: np.ndarray, protegidas: list, ox: int, oy: int) -> None:
    """Zera a máscara nas áreas protegidas. (ox, oy) é a origem da máscara na página."""
    h, w = mask.shape
    for px1, py1, px2, py2 in protegidas:
        x1, y1 = max(0, px1 - ox), max(0, py1 - oy)
        x2, y2 = min(w, px2 - ox), min(h, py2 - oy)
        if x2 > x1 and y2 > y1:
            mask[y1:y2, x1:x2] = 0


def limpar_pagina(
    img: np.ndarray,
    boxes: list[tuple[int, int, int, int]],
    protegidas: list[tuple[int, int, int, int]] | None = None,
) -> tuple[np.ndarray, np.ndarray | None, list[tuple[int, int, int, int] | None]]:
    """img: HxWx3 uint8 RGB. boxes: lista de (x1, y1, x2, y2) em pixels.

    Devolve (imagem_limpa, mascara_lama_ou_None, areas).
    areas: para cada caixa, (x1, y1, x2, y2) do balão onde o texto pode ser escrito,
    ou None se a caixa não está num balão fechado.
    """
    protegidas = protegidas or []
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    claro = (gray >= BRANCO).astype(np.uint8)

    out = img.copy()
    lama = np.zeros((h, w), np.uint8)
    precisa_lama = False
    areas: list[tuple[int, int, int, int] | None] = []

    for (x1, y1, x2, y2) in boxes:
        achado = achar_balao(gray, (x1, y1, x2, y2), claro)

        # 1) Dentro de balão claro: só os traços saem, o fundo é reconstruído.
        if achado is not None:
            sil, (bx, by, bw, bh) = achado
            areas.append((bx, by, bx + bw, by + bh))
            dentro = sil > 0
            texto = ((gray < BRANCO) & dentro).astype(np.uint8) * 255
            texto = cv2.dilate(texto, _K3, iterations=DILATA_BALAO)
            texto[~dentro] = 0
            _apaga_protegidas(texto, protegidas, 0, 0)
            if texto.any():
                patch = np.ascontiguousarray(out[by:by + bh, bx:bx + bw])
                out[by:by + bh, bx:bx + bw] = cv2.inpaint(
                    patch, texto[by:by + bh, bx:bx + bw], RAIO_INPAINT, cv2.INPAINT_TELEA
                )
            continue

        # 2) Fora de balão: busca numa área 20% maior que a caixa.
        areas.append(None)
        bw_, bh_ = x2 - x1, y2 - y1
        if bw_ <= 0 or bh_ <= 0:
            continue
        e = max(PAD, int(EXPANDE * max(bw_, bh_)))
        cx1, cy1 = max(0, x1 - e), max(0, y1 - e)
        cx2, cy2 = min(w, x2 + e), min(h, y2 + e)
        if cx2 <= cx1 or cy2 <= cy1:
            continue

        reg = gray[cy1:cy2, cx1:cx2]
        bg = int(round(float(np.median(reg))))
        dif = np.abs(reg.astype(np.int16) - bg)
        fundo = dif <= DIFF
        if not fundo.any():
            continue
        uniforme = float(reg[fundo].std()) <= UNIFORME_STD

        texto = (dif > DIFF).astype(np.uint8) * 255
        n, lab, stats, _ = cv2.connectedComponentsWithStats(texto, connectivity=8)

        ix1, iy1 = x1 - cx1, y1 - cy1
        ix2, iy2 = x2 - cx1, y2 - cy1
        h_ref = _altura_de_referencia(stats, ix1, iy1, ix2, iy2, bw_, bh_)

        keep = np.zeros(n, dtype=bool)
        for i in range(1, n):
            keep[i] = _e_letra(int(stats[i, cv2.CC_STAT_WIDTH]),
                               int(stats[i, cv2.CC_STAT_HEIGHT]), h_ref)
        m = keep[lab].astype(np.uint8) * 255

        _apaga_protegidas(m, protegidas, cx1, cy1)
        if not m.any():
            continue
        m = cv2.dilate(m, _K3, iterations=DILATA_FORA)

        if uniforme:
            patch = np.ascontiguousarray(out[cy1:cy2, cx1:cx2])
            out[cy1:cy2, cx1:cx2] = cv2.inpaint(patch, m, RAIO_INPAINT, cv2.INPAINT_TELEA)
        else:
            sub = lama[cy1:cy2, cx1:cx2]
            np.maximum(sub, m, out=sub)
            precisa_lama = True

    return out, (lama if precisa_lama else None), areas