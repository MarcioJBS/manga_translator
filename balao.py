# balao.py
import cv2, numpy as np

BRANCO = 200
MAX_FRAC = 0.12     # componente maior que 12% da página = fundo, ignora
MAX_RAZAO = 6.0     # balão / caixa do texto; acima disso vazou para outra área clara
MIN_AREA = 400
ERODE = 3

def achar_balao(gray, box, claro):
    h, w = gray.shape
    x1, y1, x2, y2 = box
    n, lab, st, _ = cv2.connectedComponentsWithStats(claro, connectivity=4)
    sub = lab[max(0, y1):y2, max(0, x1):x2]
    ids, cont = np.unique(sub[sub > 0], return_counts=True)
    if len(ids) == 0:
        return None
    i = int(ids[np.argmax(cont)])
    if st[i, cv2.CC_STAT_AREA] > MAX_FRAC * h * w:
        return None
    comp = (lab == i).astype(np.uint8)
    cnts, _ = cv2.findContours(comp, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    sil = np.zeros_like(comp)
    cv2.drawContours(sil, cnts, -1, 1, thickness=cv2.FILLED)
    if sil.sum() < MIN_AREA:
        return None
    sil = cv2.erode(sil, np.ones((ERODE * 2 + 1,) * 2, np.uint8))
    if not sil.any():
        return None
    x, y, bw, bh = cv2.boundingRect(sil)
    if bw * bh > MAX_RAZAO * max(1, (x2 - x1) * (y2 - y1)):
        return None
    return sil, (x, y, bw, bh)