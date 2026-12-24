"""Etapa 2: tipografia. Escreve as traduções na imagem limpa.

Encaixe:
- dentro de balão, o texto segue a FORMA do balão: cada linha usa a largura que o
  balão tem naquela altura (linhas mais estreitas em cima e embaixo, como nas scans);
- as linhas são equilibradas (larguras parecidas, sem uma palavra sozinha no fim);
- o tamanho da letra parte do tamanho da letra original (altura_letra do JSON), para
  a página manter a cara do original; nenhum balão passa de (1 + VARIACAO) vezes a
  mediana da página;
- fora de balão, o texto ocupa o lugar do texto original, com uma folga em volta
  (português costuma ser mais comprido que inglês);
- quando a forma achada não serve (tira fina, mancha, recorte irregular) e a letra ficaria
  minúscula, o texto vai para onde estava o texto original, com contorno;
- cor: preto no claro, branco com contorno preto no escuro, preto com contorno branco
  em cima de arte.

Uso isolado, depois de editar o JSON da etapa 1 (não gasta API):
    python tipografia.py teste_saida\\etapas\\009_limpa.png teste_saida\\etapas\\009.json teste_saida\\009_nova.jpg
"""
from __future__ import annotations

import json
import logging
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config import CONFIG

log = logging.getLogger(__name__)

BRANCO = 200            # mesmo limiar de balao.py: pixel de balão claro
MARGEM_BALAO = 0.04     # margem interna do balão, fração do lado menor (explosão já tem bicos)
ESPACO_LINHA = 0.08     # espaço entre linhas, fração do tamanho da fonte
LIMIAR_ESCURO = 110     # mediana da área abaixo disso = fundo escuro
VARIACAO = 0.15         # nenhum balão passa de (1 + VARIACAO) vezes a mediana da página
MAIOR_QUE_ORIGINAL = 1.4   # dentro do balão, a letra pode crescer até 40% sobre a original (scans enchem o balão)
MAIOR_FORA = 1.3            # texto solto: até 30% sobre a original
FOLGA_FORA_X = 0.25     # fora de balão: a área cresce 25% da largura do texto original para cada lado...
FOLGA_FORA_Y = 0.6      # ...e 0,6 linha para cima e para baixo
SOBRA_FINA = 9          # pedaços da máscara mais finos que isto (px) não recebem texto
PEQUENO_DEMAIS = 0.65   # abaixo dessa fração da letra típica da página, vale o lugar do texto original
RESERVA_LARGURA = 1.2   # o lugar do texto original ganha 20% de largura...
RESERVA_ALTURA = 1.4    # ...e 40% de altura
RESERVA_ESCALAS = (1.0, 1.5, 2.2)   # se nem assim couber, o retângulo cresce
_CJK_RE = re.compile(r"[぀-ヿ㐀-鿿＀-￯]")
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


@lru_cache(maxsize=None)
def _proporcao_maiuscula() -> float:
    """Altura de uma letra maiúscula / tamanho da fonte (converte altura de letra em tamanho)."""
    _, t, _, b = load_font(100).getbbox("H")
    return max(0.3, (b - t) / 100)


def caminhos_etapas(output_path: Path | str) -> tuple[Path, Path]:
    """Imagem limpa e JSON, numa pasta 'etapas' ao lado da saída."""
    out = Path(output_path)
    base = out.parent / "etapas"
    return base / f"{out.stem}_limpa.png", base / f"{out.stem}.json"


# ----------------------------------------------------------------------------- áreas

@dataclass
class Alvo:
    """Onde e como escrever um texto."""
    x: int                  # canto da máscara na página
    y: int
    mascara: np.ndarray     # bool (altura, largura): onde a letra pode ficar
    tamanho_max: int        # maior tamanho de fonte aceito
    balao: bool
    fundo: str              # "claro", "escuro" ou "arte"
    tamanho_original: int = 0  # tamanho de fonte equivalente à letra original (0 = sem)
    reservas: tuple[Alvo, ...] = ()  # lugar do texto original, do menor ao maior


def _mascara_balao(gray: np.ndarray, area: tuple[int, int, int, int]) -> np.ndarray:
    """Forma do balão dentro do retângulo da área, já com a margem interna."""
    x1, y1, x2, y2 = area
    claro = (gray[y1:y2, x1:x2] >= BRANCO).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(claro, connectivity=4)
    if n <= 1:
        return np.ones((y2 - y1, x2 - x1), bool)
    i = 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))
    comp = (lab == i).astype(np.uint8)
    cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cheio = np.zeros_like(comp)
    cv2.drawContours(cheio, cnts, -1, 1, thickness=cv2.FILLED)
    m = max(1, int(MARGEM_BALAO * min(x2 - x1, y2 - y1)))
    cheio = cv2.erode(cheio, np.ones((2 * m + 1, 2 * m + 1), np.uint8))
    return cheio.astype(bool) if cheio.any() else np.ones((y2 - y1, x2 - x1), bool)


LIVRE_MIN = 0.9         # fração lisa do lugar do texto original para usar o espaço livre
FAIXA_LIVRE = 0.97      # ao crescer o retângulo, a faixa nova precisa ser quase toda lisa


def _mapa_livre(gray: np.ndarray, area: tuple[int, int, int, int],
                texto: tuple[int, int, int, int]) -> np.ndarray:
    """Pixels da área com o mesmo tom do fundo do lugar do texto original (já limpo),
    afastados 2 px de qualquer traço."""
    x1, y1, x2, y2 = area
    tx1, ty1, tx2, ty2 = texto
    lugar = gray[y1 + ty1:y1 + ty2, x1 + tx1:x1 + tx2]
    if lugar.size == 0:
        return np.zeros((y2 - y1, x2 - x1), bool)
    bg = float(np.median(lugar))
    livre = (np.abs(gray[y1:y2, x1:x2].astype(np.int16) - bg) <= 40).astype(np.uint8)
    livre = cv2.morphologyEx(livre, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    return cv2.erode(livre, np.ones((5, 5), np.uint8)).astype(bool)


def _crescer_retangulo(livre: np.ndarray,
                       r: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """Aumenta o retângulo 1 px por lado enquanto a faixa nova estiver livre."""
    altura, largura = livre.shape
    x1, y1, x2, y2 = r
    mudou = True
    while mudou:
        mudou = False
        faixas = (
            (x1 > 0, lambda: livre[y1:y2, x1 - 1]),
            (x2 < largura, lambda: livre[y1:y2, x2]),
            (y1 > 0, lambda: livre[y1 - 1, x1:x2]),
            (y2 < altura, lambda: livre[y2, x1:x2]),
        )
        for lado, (cabe, faixa) in enumerate(faixas):
            if not cabe or faixa().mean() < FAIXA_LIVRE:
                continue
            if lado == 0:
                x1 -= 1
            elif lado == 1:
                x2 += 1
            elif lado == 2:
                y1 -= 1
            else:
                y2 += 1
            mudou = True
    return x1, y1, x2, y2


def _espaco_livre(gray: np.ndarray, area: tuple[int, int, int, int],
                  texto: list[int]) -> np.ndarray:
    """Fora de balão: onde o texto novo pode ficar, dentro da área.

    Se o lugar do texto original ficou liso depois da limpeza, vale o maior retângulo
    liso crescido a partir dele: o texto fica centralizado como nas scans e para antes
    do cabelo, da moldura ou do quadro vizinho. Se o texto original estava em cima do
    desenho, vale a área toda (o texto sai com contorno)."""
    x1, y1, x2, y2 = area
    tudo = np.ones((y2 - y1, x2 - x1), bool)
    r = (max(0, texto[0] - x1), max(0, texto[1] - y1),
         min(x2 - x1, texto[2] - x1), min(y2 - y1, texto[3] - y1))
    if r[2] - r[0] < 2 or r[3] - r[1] < 2:
        return tudo
    livre = _mapa_livre(gray, area, r)
    if livre[r[1]:r[3], r[0]:r[2]].mean() < LIVRE_MIN:
        return tudo
    rx1, ry1, rx2, ry2 = _crescer_retangulo(livre, r)
    mascara = np.zeros_like(tudo)
    mascara[ry1:ry2, rx1:rx2] = True
    return mascara


def _tamanho_da_letra(altura_letra: int) -> int:
    return int(round(altura_letra / _proporcao_maiuscula())) if altura_letra > 0 else 0


def _tipo_de_fundo(gray: np.ndarray, caixa: tuple[int, int, int, int], arte: bool) -> str:
    if arte:
        return "arte"
    x1, y1, x2, y2 = caixa
    return "escuro" if float(np.median(gray[y1:y2, x1:x2])) < LIMIAR_ESCURO else "claro"


def _sem_sobras(mascara: np.ndarray) -> np.ndarray:
    """Só o maior pedaço cheio da máscara: tiras e farrapos descentralizam o texto."""
    aberta = cv2.morphologyEx(mascara.astype(np.uint8), cv2.MORPH_OPEN,
                              np.ones((SOBRA_FINA, SOBRA_FINA), np.uint8),
                              borderType=cv2.BORDER_CONSTANT, borderValue=0)
    n, lab, st, _ = cv2.connectedComponentsWithStats(aberta, connectivity=4)
    if n <= 1:
        return mascara
    return lab == 1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))


def _bloquear(mascara: np.ndarray, x: int, y: int, outros: list[list[int]] | None) -> None:
    """Não escreve em cima do lugar do texto de outro bloco."""
    altura, largura = mascara.shape
    for ox1, oy1, ox2, oy2 in outros or []:
        ax1, ay1 = max(0, ox1 - 3 - x), max(0, oy1 - 3 - y)
        ax2, ay2 = min(largura, ox2 + 3 - x), min(altura, oy2 + 3 - y)
        if ax2 > ax1 and ay2 > ay1:
            mascara[ay1:ay2, ax1:ax2] = False


def _reserva(gray: np.ndarray, bloco: dict, traducao: str,
             outros: list[list[int]] | None, escala: float = 1.0) -> Alvo | None:
    """Retângulo no lugar do texto original, largo o bastante para a maior palavra."""
    texto = bloco.get("texto") or bloco.get("caixa")
    tam = _tamanho_da_letra(int(bloco.get("altura_letra") or 0))
    if not texto or len(texto) != 4 or not tam or not traducao:
        return None
    h, w = gray.shape
    x1, y1, x2, y2 = (int(v) for v in texto)
    tam = max(CONFIG.min_font_size, min(tam, _TAMANHOS[0]))
    palavra = max(_largura(load_font(tam), p) for p in traducao.split())
    largura = min(w, int(max(x2 - x1, palavra) * RESERVA_LARGURA * escala))
    altura = min(h, int((y2 - y1) * RESERVA_ALTURA * escala))
    rx = min(max(0, (x1 + x2 - largura) // 2), w - largura)
    ry = min(max(0, (y1 + y2 - altura) // 2), h - altura)
    mascara = np.ones((altura, largura), bool)
    _bloquear(mascara, rx, ry, outros)
    fundo = _tipo_de_fundo(gray, (rx, ry, rx + largura, ry + altura), False)
    # contorno branco sempre que não for escuro: some no balão branco e salva sobre desenho
    return Alvo(rx, ry, mascara, tam, False, "escuro" if fundo == "escuro" else "arte", tam)


def _alvo(gray: np.ndarray, bloco: dict, outros: list[list[int]] | None = None) -> Alvo | None:
    h, w = gray.shape
    area, texto = bloco.get("area"), bloco.get("texto") or bloco.get("caixa")
    tam_original = _tamanho_da_letra(int(bloco.get("altura_letra") or 0))

    if area and len(area) == 4:
        x1, y1, x2, y2 = (int(v) for v in area)
        x1, y1, x2, y2 = max(0, x1), max(0, y1), min(w, x2), min(h, y2)
        if x2 - x1 < 4 or y2 - y1 < 4:
            return None
        teto = int(tam_original * MAIOR_QUE_ORIGINAL) if tam_original else _TAMANHOS[0]
        return Alvo(x1, y1, _sem_sobras(_mascara_balao(gray, (x1, y1, x2, y2))),
                    max(CONFIG.min_font_size, teto), True,
                    _tipo_de_fundo(gray, (x1, y1, x2, y2), False), tam_original)

    if not texto or len(texto) != 4:
        return None
    x1, y1, x2, y2 = (int(v) for v in texto)
    linha = int(bloco.get("altura_letra") or (y2 - y1))
    fx, fy = int(FOLGA_FORA_X * (x2 - x1)), int(FOLGA_FORA_Y * linha)
    x1, y1, x2, y2 = max(0, x1 - fx), max(0, y1 - fy), min(w, x2 + fx), min(h, y2 + fy)
    if x2 - x1 < 4 or y2 - y1 < 4:
        return None
    teto = int(tam_original * MAIOR_FORA) if tam_original else _TAMANHOS[0]
    arte = bool(bloco.get("fundo_arte"))
    # Mesmo com arte (letra que encostava no cabelo, por exemplo), a imagem já limpa
    # costuma ter fundo liso no lugar do texto: o texto novo fica nele e não passa por
    # cima do desenho. Sem fundo liso suficiente, _espaco_livre libera o retângulo todo.
    mascara = _espaco_livre(gray, (x1, y1, x2, y2), [int(v) for v in texto])
    mascara = _sem_sobras(mascara)
    _bloquear(mascara, x1, y1, outros)
    return Alvo(x1, y1, mascara,
                max(CONFIG.min_font_size, teto), False,
                _tipo_de_fundo(gray, (x1, y1, x2, y2), arte), tam_original)


# ----------------------------------------------------------------------------- encaixe

@dataclass
class Plano:
    tamanho: int
    linhas: list[tuple[str, float, float]]   # (texto, centro_x, topo_y) relativos à máscara


HIFEN_MIN_LETRAS = 7     # só quebra com hífen palavra de 7 letras ou mais
HIFEN = "\x01"           # marca interna: fim de pedaço de palavra quebrada
VOGAIS = set("AEIOUÁÉÍÓÚÂÊÔÃÕÀaeiouáéíóúâêôãõà")


def _mostrar(texto: str) -> str:
    """Como a linha aparece: pedaços colados voltam a ser uma palavra; no fim da linha, hífen."""
    return texto.replace(HIFEN + " ", "").replace(HIFEN, "-")


def _largura(font, texto: str) -> int:
    l, _, r, _ = font.getbbox(_mostrar(texto))
    return r - l


def _cortes(palavra: str) -> list[int]:
    """Pontos de corte simples do português: vogal | consoante + vogal (CA-SA, PRO-GRA-MA)."""
    cortes = []
    if sum(c.isalpha() for c in palavra) < HIFEN_MIN_LETRAS:
        return cortes   # palavra curta ("DROGA!") nunca é quebrada
    for i in range(2, len(palavra) - 2):
        if palavra[i - 1] in VOGAIS and palavra[i] not in VOGAIS and palavra[i].isalpha() \
                and i + 1 < len(palavra) and palavra[i + 1] in VOGAIS:
            cortes.append(i)
    return cortes


def _hifenizar(palavras: list[str], font, largura_max: float) -> list[str]:
    """Quebra as palavras que não cabem na linha mais larga em pedaços com hífen."""
    saida: list[str] = []
    for p in palavras:
        resto = p
        while _largura(font, resto) > largura_max:
            bons = [c for c in _cortes(resto) if _largura(font, resto[:c] + HIFEN) <= largura_max]
            if not bons:
                break
            c = bons[-1]
            saida.append(resto[:c] + HIFEN)
            resto = resto[c:]
        saida.append(resto)
    return saida


def _faixas(mascara: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Para cada linha de pixels: primeira e última coluna livres (-1 se vazia)."""
    tem = mascara.any(axis=1)
    esq = np.where(tem, mascara.argmax(axis=1), -1)
    dir_ = np.where(tem, mascara.shape[1] - 1 - mascara[:, ::-1].argmax(axis=1), -1)
    return esq, dir_


def _encher(palavras: list[str], font, larguras: list[float]) -> list[str] | None:
    """Põe as palavras nas linhas, cada uma com a sua largura. None se não couber."""
    linhas: list[str] = []
    atual = ""
    for p in palavras:
        if len(linhas) >= len(larguras):
            return None
        teste = f"{atual} {p}".strip()
        if _largura(font, teste) <= larguras[len(linhas)]:
            atual = teste
            continue
        if not atual:
            return None
        linhas.append(atual)
        atual = p
        if len(linhas) >= len(larguras) or _largura(font, p) > larguras[len(linhas)]:
            return None
    if atual:
        linhas.append(atual)
    return linhas


class _Molde:
    """Linhas de texto possíveis dentro de uma máscara, para um tamanho de fonte."""

    def __init__(self, mascara: np.ndarray, tamanho: int):
        self.font = load_font(tamanho)
        asc, desc = self.font.getmetrics()
        self.lh = asc + desc
        self.esp = max(1, int(ESPACO_LINHA * tamanho))
        self.mascara = mascara
        self.altura = mascara.shape[0]
        esq, _ = _faixas(mascara)
        self.ys = np.nonzero(esq >= 0)[0]
        self.centro_y = float(self.ys.mean()) if len(self.ys) else 0.0
        cols = np.nonzero(mascara.any(axis=0))[0]
        self.centro_x = float(cols.mean()) if len(cols) else mascara.shape[1] / 2

    def _trecho(self, a: int) -> tuple[int, int] | None:
        """Maior trecho livre contínuo na faixa de uma linha (o texto não atravessa
        cabelo, moldura ou outro desenho que esteja no meio)."""
        faixa = self.mascara[max(0, a):min(self.altura, a + self.lh)]
        if faixa.shape[0] == 0:
            return None
        livre = np.concatenate(([0], faixa.all(axis=0).astype(np.int8), [0]))
        d = np.diff(livre)
        inicios, fins = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
        if len(inicios) == 0:
            return None
        tam = fins - inicios
        # O maior; empate, o mais perto do meio
        meio = np.abs((inicios + fins) / 2 - self.centro_x)
        i = int(np.lexsort((meio, -tam))[0])
        return int(inicios[i]), int(fins[i])

    def linhas(self, n: int) -> tuple[list[float], list[float], int] | None:
        """Larguras e centros de n linhas centralizadas na altura; None se não cabem."""
        total = n * self.lh + (n - 1) * self.esp
        if not len(self.ys) or total > len(self.ys):
            return None
        y0 = int(round(min(max(self.centro_y - total / 2, self.ys[0]), self.ys[-1] + 1 - total)))
        larguras, centros = [], []
        for i in range(n):
            trecho = self._trecho(y0 + i * (self.lh + self.esp))
            if trecho is None:
                larguras.append(0.0)
                centros.append(0.0)
                continue
            lo, hi = trecho
            larguras.append(float(hi - lo))
            centros.append((lo + hi) / 2)
        return larguras, centros, y0


def _encaixar_n(palavras: list[str], molde: _Molde, n: int) -> list[tuple[str, float, float]] | None:
    """Exatamente n linhas, equilibradas e centralizadas; None se não couber."""
    geo = molde.linhas(n)
    if geo is None:
        return None
    larguras, centros, y0 = geo
    linhas = _encher(palavras, molde.font, larguras)
    if linhas is None or len(linhas) != n:
        return None
    # Equilibra: aperta todas as linhas enquanto continuam sendo n
    lo, hi = 0.3, 1.0
    while hi - lo > 0.02:
        meio = (lo + hi) / 2
        cand = _encher(palavras, molde.font, [w * meio for w in larguras])
        if cand is not None and len(cand) == n:
            linhas, hi = cand, meio
        else:
            lo = meio
    return [(l, centros[i], y0 + i * (molde.lh + molde.esp)) for i, l in enumerate(linhas)]


def _tentar(texto: str, mascara: np.ndarray, tamanho: int, hifen: bool = False) -> Plano | None:
    """Menor número de linhas que cabe neste tamanho."""
    palavras = texto.split()
    if not palavras:
        return None
    molde = _Molde(mascara, tamanho)
    if hifen:
        larguras = [t[1] - t[0] for t in (molde._trecho(int(y)) for y in molde.ys[::max(1, molde.lh // 2)]) if t]
        if larguras:
            palavras = _hifenizar(palavras, molde.font, max(larguras))
    for n in range(1, len(palavras) + 1):
        if molde.linhas(n) is None:
            return None
        linhas = _encaixar_n(palavras, molde, n)
        if linhas is not None:
            return Plano(tamanho, linhas)
    return None


def _plano_de_emergencia(texto: str, alvo: Alvo) -> Plano:
    """Nem o menor tamanho coube: escreve no menor tamanho, quebrando pela largura toda."""
    log.warning("Texto não coube nem no menor tamanho (%d): %r", CONFIG.min_font_size, texto[:40])
    tamanho = CONFIG.min_font_size
    font = load_font(tamanho)
    asc, desc = font.getmetrics()
    lh = asc + desc
    altura, larg = alvo.mascara.shape
    linhas, atual = [], ""
    for p in texto.split():
        teste = f"{atual} {p}".strip()
        if atual and _largura(font, teste) > larg:
            linhas.append(atual)
            atual = p
        else:
            atual = teste
    if atual:
        linhas.append(atual)
    y0 = (altura - len(linhas) * lh) / 2
    return Plano(tamanho, [(l, larg / 2, y0 + i * lh) for i, l in enumerate(linhas)])


PISO_SEM_HIFEN = 0.8    # sem hífen, a letra pode descer até 80% da original; abaixo disso, hífen


def _encaixar(texto: str, alvo: Alvo, teto: int | None = None) -> Plano | None:
    """Maior letra que cabe na forma do alvo; None se nem a menor couber."""
    limite = min(alvo.tamanho_max, teto) if teto else alvo.tamanho_max
    # Scans quase nunca quebram palavra: primeiro diminui a letra até perto da original
    base = min(limite, alvo.tamanho_original) if alvo.tamanho_original else limite
    piso = max(CONFIG.min_font_size, int(PISO_SEM_HIFEN * base))
    tamanhos = [t for t in _TAMANHOS if t <= limite]
    tentativas = [(t, False) for t in tamanhos if t >= piso] \
        + [(t, True) for t in tamanhos] \
        + [(t, False) for t in tamanhos if t < piso]
    for tamanho, hifen in tentativas:
        plano = _tentar(texto, alvo.mascara, tamanho, hifen)
        if plano is not None:
            return plano
    return None


def _melhor_plano(texto: str, alvo: Alvo, tipico: int = 0,
                  teto: int | None = None) -> tuple[Plano, Alvo]:
    """Plano e o alvo usado: a forma do balão ou, se ela não serve, o lugar do texto original.

    tipico: tamanho de letra da maioria dos balões da página. A letra original sozinha não
    serve de medida: em texto curto ("UFA") ela às vezes vem bem maior do que é."""
    plano = _encaixar(texto, alvo, teto)
    referencia = min(t for t in (tipico, alvo.tamanho_original, alvo.tamanho_max) if t)
    if plano is None or plano.tamanho < PEQUENO_DEMAIS * referencia:
        for reserva in alvo.reservas:
            outro = _encaixar(texto, reserva, referencia)
            if outro and (plano is None or outro.tamanho > plano.tamanho):
                return outro, reserva
    return plano or _plano_de_emergencia(texto, alvo), alvo


def _tamanho_tipico(pares: list[tuple[Alvo, str]]) -> int:
    """Mediana do que cabe nos balões da página (0 se nenhum balão couber)."""
    planos = [_encaixar(t, a) for a, t in pares if a.balao]
    tamanhos = [p.tamanho for p in planos if p]
    return int(round(float(np.median(tamanhos)))) if tamanhos else 0


# ----------------------------------------------------------------------------- desenho

def renderizar(pil: Image.Image, blocos: list[dict], textos: list[str]) -> Image.Image:
    """Escreve cada texto no seu bloco (formato do JSON da etapa 1)."""
    gray = np.asarray(pil.convert("L"))
    lugares = [b.get("area") or b.get("texto") or b.get("caixa") for b in blocos]
    pares = []
    for i, (bloco, texto) in enumerate(zip(blocos, textos)):
        outros = [l for j, l in enumerate(lugares) if j != i and l and len(l) == 4]
        alvo = _alvo(gray, bloco, outros)
        if alvo:
            reservas = (_reserva(gray, bloco, texto, outros, e) for e in RESERVA_ESCALAS)
            alvo.reservas = tuple(r for r in reservas if r)
            pares.append((alvo, texto))
    if not pares:
        return pil

    tipico = _tamanho_tipico(pares)
    # Página consistente: balões não ficam muito maiores que a mediana
    teto = int(round(tipico * (1 + VARIACAO))) or None
    planos = [_melhor_plano(t, a, tipico, teto if a.balao else None) for a, t in pares]

    draw = ImageDraw.Draw(pil)
    for plano, alvo in planos:
        font = load_font(plano.tamanho)
        contorno = max(2, plano.tamanho // 9)
        if alvo.fundo == "escuro":
            cor, espessura, borda = "white", contorno, "black"
        elif alvo.fundo == "arte":
            cor, espessura, borda = "black", contorno, "white"
        else:
            cor, espessura, borda = "black", 0, None
        for linha, cx, topo in plano.linhas:
            draw.text((alvo.x + cx, alvo.y + topo), _mostrar(linha), font=font, fill=cor, anchor="ma",
                      stroke_width=espessura, stroke_fill=borda)
    return pil


def renderizar_json(cleaned_path: Path | str, json_path: Path | str,
                    output_path: Path | str) -> int:
    """Lê a imagem limpa e o JSON da etapa 1 e grava a página final.

    Formato: {"blocos": [{"original", "traducao", "caixa", "texto", "area",
    "altura_letra", "fundo_arte"}]}. JSON antigo (só caixa e area) também funciona.
    """
    dados = json.loads(Path(json_path).read_text(encoding="utf-8"))
    blocos: list[dict] = []
    textos: list[str] = []
    for bloco in dados.get("blocos", []):
        texto = (bloco.get("traducao") or "").strip()
        caixa = bloco.get("caixa")
        if not texto or not caixa or len(caixa) != 4:
            continue
        if _CJK_RE.search(texto):
            log.warning("Bloco pulado (japonês/chinês): %r", texto)
            continue
        blocos.append(bloco)
        # A tradução às vezes copia o hífen de quebra do original ("PROGRA- MAÇÃO")
        texto = re.sub(r"(\w)-\s+(\w)", r"\1\2", texto)
        textos.append(texto.upper() if CONFIG.texto_maiusculo else texto)

    pil = Image.open(cleaned_path).convert("RGB")
    renderizar(pil, blocos, textos)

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
