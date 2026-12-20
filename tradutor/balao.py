# balao.py
import cv2, numpy as np

BRANCO = 200
MAX_FRAC = 0.12     # componente maior que 12% da página = fundo, ignora
MAX_RAZAO = 12.0    # balão / caixa do texto (com FOLGA em volta); acima disso vazou para outra área clara
FOLGA = 10          # a caixa do Gemini é justa no texto; balão de texto curto é bem maior que ela
MIN_AREA = 400
ERODE = 3
FECHA_BRECHA = (1, 2, 3)   # tentativas (px) de fechar a brecha de um balão que vaza
FOLGA_TEXTO = 8            # px em volta da caixa do texto tratados como branco ao fechar brechas
MANTEM_TEXTO = 0.98        # o pedaço que fica tem que guardar o branco da caixa do texto
SOLIDEZ_MIN = 0.99         # só corta se o pedaço que fica for branco liso (balão de verdade)
VAZOU_FRAC = 0.75          # fechar uma brecha cortou mais de 25% do claro = era vazamento
CORTA_PROPORCAO = 6.0      # área clara mais de 6x a caixa do texto...
CORTA_DESVIO = 0.2         # ...e texto a mais de 20% do centro dela = não é balão comum
EXPANDE_FRAC = 0.5         # balão vai no máximo até meia caixa de texto além do texto...
EXPANDE_MIN = 25           # ...ou 25 px, o que for maior
COR_MAX = 25               # saturação (p90, 0-255) acima disso = céu/cabelo colorido, não balão

def _componente(claro, box, limite):
    """Pedaço claro que mais cobre a caixa, se for menor que o limite; senão None."""
    x1, y1, x2, y2 = box
    n, lab, st, _ = cv2.connectedComponentsWithStats(claro, connectivity=4)
    sub = lab[max(0, y1):y2, max(0, x1):x2]
    ids, cont = np.unique(sub[sub > 0], return_counts=True)
    if len(ids) == 0:
        return None
    i = int(ids[np.argmax(cont)])
    if st[i, cv2.CC_STAT_AREA] > limite:
        return None
    return (lab == i).astype(np.uint8)


def _solidez(comp, box) -> float:
    """Fração branca do miolo (fora da caixa do texto). Balão de verdade é branco liso;
    fundo claro áspero (retícula, pontinhos) tem miolo manchado."""
    cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cheio = np.zeros_like(comp)
    cv2.drawContours(cheio, cnts, -1, 1, thickness=cv2.FILLED)
    fora = np.ones_like(comp)
    x1, y1, x2, y2 = box
    fora[max(0, y1 - FOLGA_TEXTO):y2 + FOLGA_TEXTO, max(0, x1 - FOLGA_TEXTO):x2 + FOLGA_TEXTO] = 0
    return int((comp & fora).sum()) / max(1, int((cheio & fora).sum()))


def _cortar_vazamento(claro, box, limite, comp):
    """Balão de borda com aberturas (moldura tracejada, "-||-"): o branco de dentro escapa
    por uma brecha estreita para o fundo claro ao lado e o "balão" fica bem maior que o
    real. Se fechar a brecha corta um bom pedaço do claro, fica só o lado do texto."""
    area = int(comp.sum())
    # A caixa do texto vira branco maciço: assim a erosão não parte o branco entre as
    # linhas do texto, só as passagens estreitas de verdade (na borda do balão).
    x1, y1, x2, y2 = box
    macico = claro.copy()
    # (com folga: a caixa do Gemini às vezes fica um pouco menor que as letras)
    macico[max(0, y1 - FOLGA_TEXTO):y2 + FOLGA_TEXTO, max(0, x1 - FOLGA_TEXTO):x2 + FOLGA_TEXTO] = 1
    for k in FECHA_BRECHA:
        kern = np.ones((2 * k + 1, 2 * k + 1), np.uint8)
        menor = _componente(cv2.erode(macico, kern), box, limite)
        if menor is None:
            continue
        recuperado = cv2.dilate(menor, kern) & comp
        # O corte não pode levar parte do texto
        no_texto = int(comp[y1:y2, x1:x2].sum())
        if int(recuperado[y1:y2, x1:x2].sum()) < MANTEM_TEXTO * no_texto:
            continue
        # e tem que envolver a caixa do texto com folga dos quatro lados (balão de verdade)
        rx, ry, rw, rh = cv2.boundingRect(recuperado)
        if not (rx <= x1 - FOLGA_TEXTO and ry <= y1 - FOLGA_TEXTO
                and rx + rw >= x2 + FOLGA_TEXTO and ry + rh >= y2 + FOLGA_TEXTO):
            continue
        if int(recuperado.sum()) < VAZOU_FRAC * area and _solidez(recuperado, box) >= SOLIDEZ_MIN:
            return recuperado
    return comp


def achar_balao(gray, box, claro, sat=None):
    """sat: saturação HSV da página (0-255). Em página colorida, área clara com cor
    (céu, cabelo, folhas) não é balão: balão de verdade é branco sem cor."""
    h, w = gray.shape
    x1, y1, x2, y2 = box
    limite = MAX_FRAC * h * w
    comp = _componente(claro, box, limite)
    # Balão encostado na borda do quadro: o branco de dentro vaza por uma brecha fina da
    # linha para a margem da página e parece fundo. Fecha as brechas encolhendo o claro,
    # acha o balão e devolve o tamanho (sem passar do claro original).
    for k in FECHA_BRECHA:
        if comp is not None:
            break
        kern = np.ones((2 * k + 1, 2 * k + 1), np.uint8)
        menor = _componente(cv2.erode(claro, kern), box, limite)
        if menor is not None:
            comp = cv2.dilate(menor, kern) & claro
    if comp is None:
        return None
    # O corte só encolhe balão que já passaria no teste de tamanho; não cria balão onde o
    # claro era grande demais (ex.: dois balões colados que vazam juntos para o fundo).
    _, _, cw, ch = cv2.boundingRect(comp)
    folga_caixa = (x2 - x1 + 2 * FOLGA) * (y2 - y1 + 2 * FOLGA)
    if (cw - 2 * ERODE) * (ch - 2 * ERODE) <= MAX_RAZAO * folga_caixa:
        comp = _cortar_vazamento(claro, box, limite, comp)
    if sat is not None:
        cores = sat[(comp > 0) & (claro > 0)]
        if cores.size and float(np.percentile(cores, 90)) > COR_MAX:
            return None
    cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    sil = np.zeros_like(comp)
    cv2.drawContours(sil, cnts, -1, 1, thickness=cv2.FILLED)
    if sil.sum() < MIN_AREA:
        return None
    sil = cv2.erode(sil, np.ones((ERODE * 2 + 1,) * 2, np.uint8))
    if not sil.any():
        return None
    x, y, bw, bh = cv2.boundingRect(sil)
    if bw * bh > MAX_RAZAO * (x2 - x1 + 2 * FOLGA) * (y2 - y1 + 2 * FOLGA):
        return None
    inteiro = (x, y, bw, bh)
    # Área clara muito maior que o texto e com o texto fora do centro (faixa de título ligada
    # à margem branca, texto num canto de quadro branco): não é balão, o texto novo fica
    # perto do original, numa folga em volta dele. Balão comum (texto no meio) não muda.
    if _longe_do_centro(box, inteiro):
        fx = max(int(EXPANDE_FRAC * (x2 - x1)), EXPANDE_MIN)
        fy = max(int(EXPANDE_FRAC * (y2 - y1)), EXPANDE_MIN)
        perto = np.zeros_like(sil)
        perto[max(0, y1 - fy):y2 + fy, max(0, x1 - fx):x2 + fx] = 1
        sil = sil & perto
        if not sil.any():
            return None
    return sil, cv2.boundingRect(sil), inteiro


def _longe_do_centro(box, rect) -> bool:
    x1, y1, x2, y2 = box
    rx, ry, rw, rh = rect
    proporcao = (rw * rh) / float(max(1, (x2 - x1) * (y2 - y1)))
    desvio = max(abs((x1 + x2) / 2 - (rx + rw / 2)) / rw, abs((y1 + y2) / 2 - (ry + rh / 2)) / rh)
    return proporcao > CORTA_PROPORCAO and desvio > CORTA_DESVIO