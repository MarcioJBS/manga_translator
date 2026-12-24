"""Etapa 1: limpeza. Remove o texto original e mantém a arte e as onomatopeias.

Dentro de balão claro (balao.py): remove só os traços do texto e reconstrói o fundo
pelos pixels vizinhos (cv2.inpaint).

Fora de balão (texto solto na página ou em cima da arte):
- o tamanho de uma letra vem do próprio texto: a mediana da altura dos traços que
  estão dentro da caixa do Gemini;
- a caixa do Gemini costuma cortar o texto. Por isso o texto é "crescido": parte das
  letras dentro da caixa e vai juntando as letras vizinhas (mesmo tamanho, distância
  de uma letra para o lado ou de uma linha para baixo/cima). Letra que está dentro da
  caixa de OUTRO bloco não entra;
- áreas listadas em protegidas.json nunca são tocadas (use para onomatopeias).

Fundo com arte ou trama: a região vai para o LaMa (feito em translator.py).
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from balao import BRANCO, COR_MAX, ERODE, EXPANDE_FRAC, EXPANDE_MIN, FOLGA, achar_balao

BASE_DIR = Path(__file__).resolve().parent
PROTEGIDAS_PATH = BASE_DIR / "protegidas.json"

DIFF = 40               # diferença de brilho que separa traço de texto do fundo
UNIFORME_STD = 14.0     # desvio do fundo abaixo disso = fundo liso (inpaint)
PAD = 4                 # margem mínima ao redor da caixa
BUSCA = 1.0             # fora de balão, procura letras até 1x o tamanho da caixa em cada lado
CRESCE_MAX = 1.6        # o texto achado não passa de 1,6x a largura/altura da caixa do Gemini
FOLGA_BOX = 3           # tolerância (px) para traços que passam um pouco da caixa
GAP_X = 1.3             # letras da mesma linha: até 1,3 altura de letra de distância
GAP_Y = 0.9             # linhas do mesmo texto: até 0,9 altura de letra de distância
LETRA_MIN_FRAC = 0.2    # traço menor que isto * altura de referência não é letra
LETRA_MAX_FRAC = 1.6    # traço mais alto que isto * altura de referência não é letra
PROPORCAO_MAX = 3.0     # traço mais comprido que isto (lado maior / menor) é linha, não letra...
PALAVRA_ALT_MIN = 0.6   # ...a não ser que seja uma palavra com letras grudadas: altura de letra
PALAVRA_ALT_MAX = 1.3   # (palavra grudada: altura entre 0,6 e 1,3 letra)
PALAVRA_CHEIO = (0.15, 0.65)  # e parte do retângulo pintada (traço reto pinta quase tudo)
DILATA_BALAO = 2        # dilatações da máscara dentro do balão
MESMO_BALAO = 0.5       # sobreposição dos balões de dois textos acima disso = balão dividido
DILATA_FORA = 1         # dilatações da máscara fora do balão
DILATA_COR = 3          # página colorida: a letra da scan tem contorno branco, que sai junto
LETRA_ESCURA = 90       # página colorida: letra é o que é escuro de verdade (laranja e verde não)
RAIO_INPAINT = 3
BALAO_LISO_STD = 8.0    # desvio do branco do balão abaixo disso = balão liso (pinta direto)
DILATA_LISO = 2         # balão liso: a pintura passa mais 2 px em volta das letras
SOBRA_PREENCHE = 0.7    # pedaço que enche mais que isso o próprio retângulo é desenho sólido
SOBRA_LARGURA = 0.6     # pedaço mais largo que isso da caixa também é desenho
LETRA_NA_BORDA = 0.8    # pedaço encostado na borda com 80% dentro da caixa do texto é letra
SOBRA_MAX = 0.25        # tinta fora do balão acima disto (fração da caixa) é desenho, não letra

_K3 = np.ones((3, 3), np.uint8)

Caixa = tuple[int, int, int, int]


@dataclass
class Bloco:
    """O que a limpeza descobriu sobre um texto, para a tipografia usar."""
    area: Caixa | None      # balão onde o texto pode ser escrito (None = sem balão)
    texto: Caixa            # retângulo real das letras originais (já corrigido)
    altura_letra: int       # altura típica da letra original, em px
    fundo_arte: bool        # True = texto estava em cima de arte/trama


def carregar_protegidas(nome_imagem: str) -> list[Caixa]:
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


def altura_tipica(alturas: list[int]) -> int:
    """Altura de letra de um texto: mediana dos traços altos (pontos e vírgulas ficam de fora)."""
    if not alturas:
        return 0
    alto = float(np.percentile(alturas, 90))
    grandes = [a for a in alturas if a >= 0.5 * alto]
    return int(np.median(grandes))


def _altura_de_referencia(stats: np.ndarray, ix1: int, iy1: int, ix2: int, iy2: int) -> int:
    """Altura típica de uma letra deste texto: mediana dos traços que cabem na caixa.
    Se a caixa não tiver traço nenhum que caiba, usa metade da altura da caixa."""
    bw, bh = ix2 - ix1, iy2 - iy1
    alturas = []
    for x, y, cw, ch, area in stats[1:]:
        dentro = (x >= ix1 - FOLGA_BOX and y >= iy1 - FOLGA_BOX
                  and x + cw <= ix2 + FOLGA_BOX and y + ch <= iy2 + FOLGA_BOX)
        if dentro and ch <= bh and cw <= bw and area >= 4:
            alturas.append(int(ch))
    if alturas:
        return max(6, altura_tipica(alturas))
    return max(6, bh // 2)


def _e_letra(cw: int, ch: int, area: int, h_ref: int) -> bool:
    """Traço com tamanho e proporção de letra (inclui i e pontos de pontuação), ou uma
    palavra inteira com as letras grudadas (comum em scan)."""
    if ch < LETRA_MIN_FRAC * h_ref or ch > LETRA_MAX_FRAC * h_ref:
        return False
    if cw <= LETRA_MAX_FRAC * h_ref * 1.25 and max(cw, ch) / max(1, min(cw, ch)) <= PROPORCAO_MAX:
        return True
    cheio = area / max(1, cw * ch)
    return PALAVRA_ALT_MIN * h_ref <= ch <= PALAVRA_ALT_MAX * h_ref \
        and PALAVRA_CHEIO[0] <= cheio <= PALAVRA_CHEIO[1]


def _apaga_protegidas(mask: np.ndarray, protegidas: list, ox: int, oy: int) -> None:
    """Zera a máscara nas áreas protegidas. (ox, oy) é a origem da máscara na página."""
    h, w = mask.shape
    for px1, py1, px2, py2 in protegidas:
        x1, y1 = max(0, px1 - ox), max(0, py1 - oy)
        x2, y2 = min(w, px2 - ox), min(h, py2 - oy)
        if x2 > x1 and y2 > y1:
            mask[y1:y2, x1:x2] = 0


def _dentro(cx: float, cy: float, caixa: Caixa) -> bool:
    x1, y1, x2, y2 = caixa
    return x1 <= cx <= x2 and y1 <= cy <= y2


def _crescer_texto(stats: np.ndarray, letras: np.ndarray, caixa_local: Caixa,
                   outras_locais: list[Caixa], h_ref: int) -> np.ndarray:
    """Índices dos traços que formam o texto: começa nos que tocam a caixa e junta os
    vizinhos com cara de letra, até não sobrar nenhum perto."""
    ix1, iy1, ix2, iy2 = caixa_local
    n = len(stats)
    escolhido = np.zeros(n, dtype=bool)
    for i in range(1, n):
        if not letras[i]:
            continue
        x, y, cw, ch = stats[i, :4]
        if x + cw >= ix1 - FOLGA_BOX and x <= ix2 + FOLGA_BOX \
                and y + ch >= iy1 - FOLGA_BOX and y <= iy2 + FOLGA_BOX:
            escolhido[i] = True
    if not escolhido.any():
        return escolhido

    lim_w = CRESCE_MAX * max(ix2 - ix1, 2 * h_ref)
    lim_h = CRESCE_MAX * max(iy2 - iy1, 2 * h_ref)
    sel = stats[escolhido]
    cx1, cy1 = int(sel[:, 0].min()), int(sel[:, 1].min())
    cx2, cy2 = int((sel[:, 0] + sel[:, 2]).max()), int((sel[:, 1] + sel[:, 3]).max())
    mudou = True
    while mudou:
        mudou = False
        for i in range(1, n):
            if escolhido[i] or not letras[i]:
                continue
            x, y, cw, ch = (int(v) for v in stats[i, :4])
            gx = max(0, cx1 - (x + cw), x - cx2)
            gy = max(0, cy1 - (y + ch), y - cy2)
            perto = (gy == 0 and gx <= GAP_X * h_ref) or (gx <= 0.5 * h_ref and gy <= GAP_Y * h_ref)
            if not perto:
                continue
            if any(_dentro(x + cw / 2, y + ch / 2, o) for o in outras_locais):
                continue
            nx1, ny1 = min(cx1, x), min(cy1, y)
            nx2, ny2 = max(cx2, x + cw), max(cy2, y + ch)
            # O texto não pode crescer até encostar no texto de outro bloco
            if any(nx1 < o[2] and o[0] < nx2 and ny1 < o[3] and o[1] < ny2 for o in outras_locais):
                continue
            if nx2 - nx1 > lim_w or ny2 - ny1 > lim_h:
                continue
            escolhido[i] = True
            cx1, cy1, cx2, cy2 = nx1, ny1, nx2, ny2
            mudou = True
    return escolhido


def _pintar_fundo(out: np.ndarray, gray: np.ndarray, mascara: np.ndarray,
                  fundo: np.ndarray) -> None:
    """Apaga a máscara dentro do balão. Balão liso: pinta com a cor do fundo (o inpaint
    puxava o cinza da borda vizinha). Balão com textura: inpaint, só no retângulo usado."""
    claros = fundo & (gray >= BRANCO) & (mascara == 0)
    ys, xs = np.nonzero(mascara)
    if claros.any() and float(gray[claros].std()) <= BALAO_LISO_STD:
        # Pintar direto não borra: alarga um pouco para levar a sombra de JPEG das letras
        largo = cv2.dilate(mascara, _K3, iterations=DILATA_LISO).astype(bool) & fundo
        out[largo] = np.median(out[claros], axis=0).astype(out.dtype)
        return
    y1, y2 = max(0, ys.min() - RAIO_INPAINT), ys.max() + RAIO_INPAINT + 1
    x1, x2 = max(0, xs.min() - RAIO_INPAINT), xs.max() + RAIO_INPAINT + 1
    patch = np.ascontiguousarray(out[y1:y2, x1:x2])
    out[y1:y2, x1:x2] = cv2.inpaint(patch, mascara[y1:y2, x1:x2], RAIO_INPAINT, cv2.INPAINT_TELEA)


def _sobra_fora_do_balao(gray: np.ndarray, pode: np.ndarray, caixa: Caixa,
                         protegidas: list) -> np.ndarray | None:
    """Letra que fica na abertura da borda do balão (ex.: o "TO" de "¥2,000 TO" encostado
    na ponta de uma explosão) não é miolo do balão e ficava na página. O que é escuro,
    está dentro da caixa do Gemini e não foi limpo (fora do balão ou grudado na borda)
    vai para o LaMa, que refaz a borda também. `pode` é onde a limpeza do balão agiu.
    Devolve a máscara da página inteira, ou None se não houver nada (ou se for tanta
    tinta que só pode ser desenho)."""
    h, w = gray.shape
    x1, y1, x2, y2 = caixa
    x1, y1, x2, y2 = max(0, x1 + 1), max(0, y1 + 1), min(w, x2 - 1), min(h, y2 - 1)
    if x2 <= x1 or y2 <= y1:
        return None
    fora = ((gray[y1:y2, x1:x2] < BRANCO) & ~pode[y1:y2, x1:x2]).astype(np.uint8)
    # Cada pedaço separado: letra é vazada e não ocupa a caixa toda; bloco sólido de
    # desenho que entrou na caixa (borda de quadro, roupa escura) fica.
    n, lab, st, _ = cv2.connectedComponentsWithStats(fora, connectivity=8)
    letra = np.zeros(n, bool)
    for i in range(1, n):
        cw, ch, area = st[i, cv2.CC_STAT_WIDTH], st[i, cv2.CC_STAT_HEIGHT], st[i, cv2.CC_STAT_AREA]
        letra[i] = area / float(cw * ch) <= SOBRA_PREENCHE and cw <= SOBRA_LARGURA * (x2 - x1)
    fora = letra[lab]
    if not fora.any() or fora.mean() > SOBRA_MAX:
        return None
    m = np.zeros((h, w), np.uint8)
    m[y1:y2, x1:x2] = fora.astype(np.uint8) * 255
    _apaga_protegidas(m, protegidas, 0, 0)
    return cv2.dilate(m, _K3, iterations=DILATA_FORA) if m.any() else None


def _achar_letras(tinta: np.ndarray, caixa_local: Caixa, outras: list[Caixa]):
    """Traços da máscara de tinta que formam o texto. Devolve (lab, stats, keep, h_ref)."""
    n, lab, stats, _ = cv2.connectedComponentsWithStats(tinta, connectivity=8)
    h_ref = _altura_de_referencia(stats, *caixa_local)
    letras = np.zeros(n, dtype=bool)
    for i in range(1, n):
        letras[i] = _e_letra(int(stats[i, cv2.CC_STAT_WIDTH]), int(stats[i, cv2.CC_STAT_HEIGHT]),
                             int(stats[i, cv2.CC_STAT_AREA]), h_ref)
    return lab, stats, _crescer_texto(stats, letras, caixa_local, outras, h_ref), h_ref


def _sobreposicao(r1, r2) -> float:
    """Interseção sobre união de dois retângulos (x, y, w, h)."""
    ix = max(0, min(r1[0] + r1[2], r2[0] + r2[2]) - max(r1[0], r2[0]))
    iy = max(0, min(r1[1] + r1[3], r2[1] + r2[3]) - max(r1[1], r2[1]))
    inter = ix * iy
    return inter / float(r1[2] * r1[3] + r2[2] * r2[3] - inter)


def _sem_balao_compartilhado(achados: list) -> list:
    """Dois textos no (quase) mesmo "balão": é um quadro, área clara grande ou dois balões
    colados que vazam juntos. Os dois seguem como texto solto."""
    dividem = set()
    for i, a in enumerate(achados):
        for j in range(i + 1, len(achados)):
            b = achados[j]
            # compara a área clara inteira (antes de achar_balao aproximar do texto)
            if a is not None and b is not None and _sobreposicao(a[2], b[2]) >= MESMO_BALAO:
                dividem.update((i, j))
    return [None if i in dividem else a for i, a in enumerate(achados)]


def _quase_todo_na_caixa(peca: np.ndarray, caixa: Caixa | None) -> bool:
    """Pedaço escuro que encosta na borda mas está quase todo dentro da caixa do texto:
    é letra (com sombra) grudada na borda, não a linha do balão, que o contorna inteiro."""
    if caixa is None:
        return False
    x1, y1, x2, y2 = caixa
    total = int(peca.sum())
    return total > 0 and int(peca[max(0, y1):y2, max(0, x1):x2].sum()) >= LETRA_NA_BORDA * total


def _so_perto_do_texto(tinta: np.ndarray, caixa: Caixa) -> np.ndarray:
    """Tira da tinta os pedaços de desenho: maiores que a caixa do texto e não quase todos
    perto dela. O "balão" às vezes vaza para o lado (tela de computador, móvel). Traço
    pequeno sai mesmo longe: são pontos e letras que a caixa deixou de fora."""
    x1, y1, x2, y2 = caixa
    fx = max(int(EXPANDE_FRAC * (x2 - x1)), EXPANDE_MIN)
    fy = max(int(EXPANDE_FRAC * (y2 - y1)), EXPANDE_MIN)
    perto = (x1 - fx, y1 - fy, x2 + fx, y2 + fy)
    n, lab, st, _ = cv2.connectedComponentsWithStats(tinta, connectivity=8)
    ficam = [i for i in range(1, n)
             if (st[i, cv2.CC_STAT_WIDTH] <= x2 - x1 and st[i, cv2.CC_STAT_HEIGHT] <= y2 - y1)
             or _quase_todo_na_caixa(lab == i, perto)]
    return np.isin(lab, ficam).astype(np.uint8)


def _limpar_balao(gray, out, sil, rect, protegidas, caixa: Caixa | None = None) -> tuple[Bloco, np.ndarray]:
    """Texto dentro de balão claro: some todo traço escuro do miolo do balão."""
    bx, by, bw, bh = rect
    dentro = sil > 0
    tinta = ((gray < BRANCO) & dentro).astype(np.uint8)
    # A forma do balão vem encolhida (balao.ERODE); letra encostada perto da borda ficava.
    # Volta a forma inteira e pega também os traços que não encostam no contorno.
    largo = cv2.dilate(dentro.astype(np.uint8), _K3, iterations=ERODE + 1).astype(bool)
    anel = largo & ~cv2.erode(largo.astype(np.uint8), _K3).astype(bool)
    escuro = ((gray < BRANCO) & largo).astype(np.uint8)
    n_e, lab_e, _, _ = cv2.connectedComponentsWithStats(escuro, connectivity=8)
    # Onde a máscara pode chegar: o balão inteiro até a linha da borda, sem a linha.
    # (Só a forma encolhida deixava a sombra cinza da letra colada na borda.)
    pode = largo.copy()
    if n_e > 1:
        no_contorno = np.unique(lab_e[anel & (lab_e > 0)])
        no_contorno = [i for i in no_contorno if i > 0
                       and not _quase_todo_na_caixa(lab_e == i, caixa)]
        contorno = np.isin(lab_e, no_contorno)
        perto = (lab_e > 0) & ~contorno
        tinta |= perto.astype(np.uint8)
        dentro = dentro | perto
        pode &= ~contorno
    area = (bx, by, bx + bw, by + bh)
    if caixa is not None:
        so_texto = _so_perto_do_texto(tinta, caixa)
        junto = (max(bx, caixa[0] - FOLGA), max(by, caixa[1] - FOLGA),
                 min(bx + bw, caixa[2] + FOLGA), min(by + bh, caixa[3] + FOLGA))
        if (tinta - so_texto)[junto[1]:junto[3], junto[0]:junto[2]].any():
            # O desenho encosta no texto: o texto novo fica só onde estava o original.
            area = junto
        tinta = so_texto
    altura, caixa_texto = 0, (bx, by, bx + bw, by + bh)
    n, _, stats, _ = cv2.connectedComponentsWithStats(tinta, connectivity=8)
    if n > 1:
        altura = altura_tipica([int(s[3]) for s in stats[1:] if s[4] >= 4])
        xs, ys = stats[1:, 0], stats[1:, 1]
        caixa_texto = (int(xs.min()), int(ys.min()),
                       int((xs + stats[1:, 2]).max()), int((ys + stats[1:, 3]).max()))
    texto = cv2.dilate(tinta * 255, _K3, iterations=DILATA_BALAO)
    texto[~pode] = 0
    _apaga_protegidas(texto, protegidas, 0, 0)
    if texto.any():
        _pintar_fundo(out, gray, texto, pode)
    return Bloco(area=area, texto=caixa_texto,
                 altura_letra=altura, fundo_arte=False), pode


def limpar_pagina(
    img: np.ndarray,
    boxes: list[Caixa],
    protegidas: list[Caixa] | None = None,
) -> tuple[np.ndarray, np.ndarray | None, list[Bloco]]:
    """img: HxWx3 uint8 RGB. boxes: lista de (x1, y1, x2, y2) em pixels.

    Devolve (imagem_limpa, mascara_lama_ou_None, blocos), um Bloco por caixa.
    """
    protegidas = protegidas or []
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_RGB2GRAY)
    claro = (gray >= BRANCO).astype(np.uint8)
    sat = cv2.cvtColor(img, cv2.COLOR_RGB2HSV)[..., 1]

    out = img.copy()
    lama = np.zeros((h, w), np.uint8)
    precisa_lama = False
    blocos: list[Bloco] = []

    # Dois textos no mesmo "balão": é um quadro ou uma área clara grande, não balão.
    # Os dois seguem como texto solto (cada um escreve no lugar do próprio texto).
    achados = [achar_balao(gray, b, claro, sat) for b in boxes]
    achados = _sem_balao_compartilhado(achados)

    for k, (x1, y1, x2, y2) in enumerate(boxes):
        achado = achados[k]

        # 1) Dentro de balão claro: só os traços saem, o fundo é reconstruído.
        if achado is not None:
            sil, rect, _ = achado
            bloco, pode = _limpar_balao(gray, out, sil, rect, protegidas, (x1, y1, x2, y2))
            blocos.append(bloco)
            sobra = _sobra_fora_do_balao(gray, pode, (x1, y1, x2, y2), protegidas)
            if sobra is not None:
                np.maximum(lama, sobra, out=lama)
                precisa_lama = True
            continue

        # 2) Fora de balão: acha as letras do texto e só elas saem.
        bw_, bh_ = x2 - x1, y2 - y1
        reserva = Bloco(area=None, texto=(x1, y1, x2, y2),
                        altura_letra=max(6, bh_ // 2), fundo_arte=False)
        if bw_ <= 0 or bh_ <= 0:
            blocos.append(reserva)
            continue
        e = max(PAD, int(BUSCA * max(bw_, bh_)))
        cx1, cy1 = max(0, x1 - e), max(0, y1 - e)
        cx2, cy2 = min(w, x2 + e), min(h, y2 + e)

        reg = gray[cy1:cy2, cx1:cx2]
        # O fundo é medido só perto da caixa (a área de busca pode pegar arte)
        perto = gray[max(0, y1 - PAD):min(h, y2 + PAD), max(0, x1 - PAD):min(w, x2 + PAD)]
        bg = int(round(float(np.median(perto))))
        dif = np.abs(reg.astype(np.int16) - bg)
        if not (dif <= DIFF).any():
            blocos.append(reserva)
            continue

        # Página colorida, fundo claro: letra preta com contorno branco por cima do desenho.
        # Medir pela diferença do fundo pegaria o céu, o verde e o laranja como "tinta".
        # Se a letra não for escura (título amarelo), vale a regra da diferença do fundo.
        colorido = float(np.percentile(sat[cy1:cy2, cx1:cx2], 90)) > COR_MAX
        tintas = [(dif > DIFF).astype(np.uint8) * 255]
        if colorido and bg >= 128:
            tintas.insert(0, (reg < LETRA_ESCURA).astype(np.uint8) * 255)
        caixa_local = (x1 - cx1, y1 - cy1, x2 - cx1, y2 - cy1)
        outras = [(ox1 - cx1, oy1 - cy1, ox2 - cx1, oy2 - cy1)
                  for j, (ox1, oy1, ox2, oy2) in enumerate(boxes) if j != k]
        for tinta in tintas:
            lab, stats, keep, h_ref = _achar_letras(tinta, caixa_local, outras)
            if keep.any():
                break
        if not keep.any():
            blocos.append(reserva)
            continue

        sel = stats[keep]
        tx1, ty1 = int(sel[:, 0].min()) + cx1, int(sel[:, 1].min()) + cy1
        tx2 = int((sel[:, 0] + sel[:, 2]).max()) + cx1
        ty2 = int((sel[:, 1] + sel[:, 3]).max()) + cy1

        # Liso ou arte: olha o fundo só em volta do texto achado
        anel = gray[max(0, ty1 - PAD):min(h, ty2 + PAD), max(0, tx1 - PAD):min(w, tx2 + PAD)]
        anel_fundo = np.abs(anel.astype(np.int16) - bg) <= DIFF
        uniforme = float(anel[anel_fundo].std()) <= UNIFORME_STD if anel_fundo.any() else True

        m = keep[lab].astype(np.uint8) * 255
        # Letra grudada em traço do desenho (moldura, cabelo) não passa como letra: tudo
        # que é tinta dentro do retângulo do texto sai também, e o LaMa refaz o desenho.
        lx1, ly1, lx2, ly2 = tx1 - cx1, ty1 - cy1, tx2 - cx1, ty2 - cy1
        if colorido:
            # Página colorida: a última letra às vezes fica fora do texto achado e o LaMa
            # a espalhava numa mancha. A caixa do Gemini (justa no texto) também sai.
            lx1, ly1 = min(lx1, caixa_local[0]), min(ly1, caixa_local[1])
            lx2, ly2 = max(lx2, caixa_local[2]), max(ly2, caixa_local[3])
        cruzou = tinta[ly1:ly2, lx1:lx2] & ~m[ly1:ly2, lx1:lx2]
        if cruzou.any():
            m[ly1:ly2, lx1:lx2] |= cruzou
            uniforme = False
        _apaga_protegidas(m, protegidas, cx1, cy1)
        blocos.append(Bloco(area=None, texto=(tx1, ty1, tx2, ty2),
                            altura_letra=h_ref, fundo_arte=not uniforme))
        if not m.any():
            continue
        m = cv2.dilate(m, _K3, iterations=DILATA_COR if colorido and not uniforme else DILATA_FORA)

        if uniforme:
            patch = np.ascontiguousarray(out[cy1:cy2, cx1:cx2])
            out[cy1:cy2, cx1:cx2] = cv2.inpaint(patch, m, RAIO_INPAINT, cv2.INPAINT_TELEA)
        else:
            sub = lama[cy1:cy2, cx1:cx2]
            np.maximum(sub, m, out=sub)
            precisa_lama = True

    return out, (lama if precisa_lama else None), blocos
