"""Reserva para quando a cota diária do Gemini acaba.

O modelo de visão do Groq traduz bem, mas não sabe dizer onde o texto está. Então um
detector local (modelos/detector.onnx) acha os textos, a página vai para o Groq com cada
um numerado e ele devolve a leitura e um rascunho da tradução. Um modelo de texto, também
do Groq e com cota própria, revisa o português da página inteira.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import re
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import requests
from PIL import Image, ImageDraw, ImageFont

log = logging.getLogger(__name__)

Caixa = tuple[int, int, int, int]   # x1, y1, x2, y2 em pixels

URL = "https://api.groq.com/openai/v1/chat/completions"
MODELO = "qwen/qwen3.8-27b"
REVISOR = "openai/gpt-oss-120b"
_JAPONES = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")
MAX_SAIDA = 1000            # limite gratuito de tokens de resposta por minuto
ESPERA_CURTA = 90.0         # até isto é o limite por minuto: espera; acima, a chave sai do rodízio
TENTATIVAS = 8
FOLGA = 3                   # pixels em volta da caixa do detector, para não sobrar pedaço de letra
CORTE_CONFIANCA = 0.35
CLASSES_DE_TEXTO = (1, 2)   # texto dentro do balão e texto solto; 0 é o balão em si

PROMPT = (
    "Você é um tradutor profissional de mangás para Português do Brasil (PT-BR). "
    "A primeira imagem é a página inteira, para você entender a cena e quem fala. A segunda "
    "é uma folha de recortes: cada texto da página, isolado, com o seu número em vermelho. "
    "Para cada número de {numeros}, leia o texto do recorte DAQUELE número e traduza. "
    "Responda também interjeições curtas (PHEW, HUH).\n"
    "Responda só com o objeto JSON "
    '{{"itens": [{{"n": 1, "original": "...", "translation": "..."}}]}}.\n'
    '"original" é o texto como aparece na página. "translation" é a tradução natural, como '
    "numa scanlation brasileira: pelo sentido, curta como a original, no tom de quem fala, "
    "com o gênero certo de quem fala e de com quem fala (olhe os personagens). Mantenha "
    'nomes próprios e honoríficos. Use "..." para reticências.\n'
    "Onomatopeia em letras do alfabeto vira onomatopeia brasileira. Se o recorte estiver "
    "escrito em japonês (som, placa, tela, página de revista), ou for logotipo, título de "
    "capa ou crédito, deixe o número de fora. Nunca invente um original em inglês para um "
    "texto japonês.\n"
    "Uma frase pode continuar de um número para o seguinte: traduza a frase inteira e "
    "divida a tradução entre eles. Nunca repita o original em inglês como tradução."
)


REVISAO = (
    "Você é um tradutor experiente de scanlation para Português do Brasil. Abaixo estão, em "
    "ordem de leitura, as falas de uma página de mangá. Traduza cada \"original\" do zero, "
    "considerando a conversa inteira: português correto, falado e natural, curto como o "
    "original. O \"rascunho\" veio de uma máquina e costuma ter erros de português e frases "
    "ao pé da letra: use só para saber o gênero de quem fala e de com quem fala. Mantenha "
    "nomes próprios e honoríficos. Interjeições como nas scans: PHEW -> UFA, HUH -> HÃ, "
    "HEY -> EI, LISTEN -> ESCUTA.\n"
    'Responda só com o JSON {{"itens": [{{"n": 1, "translation": "..."}}]}}.{extra}\n\n{textos}'
)


class ReservaFalhou(RuntimeError):
    pass


class ReservaIndisponivel(ReservaFalhou):
    """Nenhuma página vai passar (chave recusada, modelo retirado): melhor esperar o Gemini."""


class ReservaEsgotada(ReservaFalhou):
    """Todas as chaves do Groq bateram o limite. `espera` = segundos até a primeira voltar."""

    def __init__(self, espera: float):
        super().__init__(f"Cota do Groq esgotada. Volta em {int(espera) // 60} min.")
        self.espera = espera


def _coberta(a: Caixa, b: Caixa) -> float:
    """Fração da área de `a` que está dentro de `b`."""
    largura = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    altura = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return largura * altura / max((a[2] - a[0]) * (a[3] - a[1]), 1)


def unicas(caixas: list[Caixa]) -> list[Caixa]:
    """Tira a caixa que quase toda já está em outra (a lista vem da mais confiante)."""
    ficam: list[Caixa] = []
    for c in caixas:
        if not any(_coberta(c, f) > 0.6 or _coberta(f, c) > 0.6 for f in ficam):
            ficam.append(c)
    return ficam


def ordenar(caixas: list[Caixa]) -> list[Caixa]:
    """Ordem de leitura do mangá: por fileiras de cima para baixo, direita para a esquerda."""
    fileiras: list[list[Caixa]] = []
    for c in sorted(caixas, key=lambda c: c[1]):
        if fileiras and (c[1] + c[3]) / 2 <= fileiras[-1][0][3]:
            fileiras[-1].append(c)
        else:
            fileiras.append([c])
    return [c for f in fileiras for c in sorted(f, key=lambda c: -c[2])]


class Detector:
    """RT-DETR do ogkalu (Apache-2.0), na CPU."""

    def __init__(self, arquivo: Path):
        import onnxruntime as ort   # só carrega quando a reserva é usada

        self._sessao = ort.InferenceSession(str(arquivo), providers=["CPUExecutionProvider"])

    def __call__(self, img: Image.Image) -> list[Caixa]:
        entrada = np.asarray(img.resize((640, 640), Image.BILINEAR), np.float32)
        classes, caixas, notas = self._sessao.run(None, {
            "images": entrada.transpose(2, 0, 1)[None] / 255.0,
            "orig_target_sizes": np.array([img.size], np.int64),
        })
        achadas = sorted(zip(notas[0], classes[0], caixas[0]), key=lambda t: -t[0])
        w, h = img.size
        return [
            (max(int(x1), 0), max(int(y1), 0), min(int(x2), w), min(int(y2), h))
            for nota, classe, (x1, y1, x2, y2) in achadas
            if nota >= CORTE_CONFIANCA and int(classe) in CLASSES_DE_TEXTO
        ]


ALTURA_FOLHA = 1400         # passou disso, a folha abre outra coluna
RECORTE_MAX = 420           # recorte maior que isto é reduzido (narração larga)


def folha_de_recortes(img: Image.Image, caixas: list[Caixa], numeros: list[int]) -> Image.Image:
    """Cada texto recortado, ao lado do seu número, em colunas."""
    fonte = ImageFont.load_default(size=22)
    celulas = []
    for n in numeros:
        x1, y1, x2, y2 = caixas[n - 1]
        recorte = img.crop((max(x1 - FOLGA, 0), max(y1 - FOLGA, 0),
                            min(x2 + FOLGA, img.width), min(y2 + FOLGA, img.height)))
        recorte.thumbnail((RECORTE_MAX, RECORTE_MAX))
        celula = Image.new("RGB", (recorte.width + 52, max(recorte.height, 30) + 12), "white")
        d = ImageDraw.Draw(celula)
        d.text((4, 6), str(n), fill="red", font=fonte)
        celula.paste(recorte, (48, 6))
        d.line((0, celula.height - 1, celula.width, celula.height - 1), fill="red")
        celulas.append(celula)

    colunas: list[list[Image.Image]] = [[]]
    for celula in celulas:
        if colunas[-1] and sum(c.height for c in colunas[-1]) + celula.height > ALTURA_FOLHA:
            colunas.append([])
        colunas[-1].append(celula)
    larguras = [max(c.width for c in col) + 12 for col in colunas]
    folha = Image.new("RGB", (sum(larguras), max(sum(c.height for c in col) for col in colunas)),
                      "white")
    x = 0
    for coluna, largura in zip(colunas, larguras):
        y = 0
        for celula in coluna:
            folha.paste(celula, (x, y))
            y += celula.height
        x += largura
    return folha


def _data_url(img: Image.Image) -> str:
    saida = io.BytesIO()
    img.save(saida, "JPEG", quality=90)
    return "data:image/jpeg;base64," + base64.b64encode(saida.getvalue()).decode()


class ReservaGroq:

    def __init__(self, chaves: list[str], detector: Callable[[Image.Image], list[Caixa]],
                 post=requests.post, dormir=time.sleep):
        self._chaves = list(chaves)
        self._detector = detector
        self._post = post
        self._dormir = dormir
        self._voltam: dict[str, float] = {}   # chave -> momento (monotonic) em que volta
        self._trava = threading.Lock()        # uma página por vez: o limite é por minuto
        self._vez = 0                          # rodízio: cada conta tem o seu próprio limite

    @classmethod
    def de_arquivos(cls, chaves: Path, modelo: Path) -> "ReservaGroq | None":
        """None quando falta a chave ou o detector: a reserva fica desligada."""
        if not chaves.is_file() or not modelo.is_file():
            return None
        lidas = [l.strip() for l in chaves.read_text(encoding="utf-8-sig").splitlines() if l.strip()]
        return cls(lidas, Detector(modelo)) if lidas else None

    def ler(self, image_path: Path | str, extra: str = "") -> list[dict]:
        with self._trava:
            img = Image.open(image_path).convert("RGB")
            caixas = ordenar(unicas(self._detector(img)))
            if not caixas:
                return []
            traducoes = self._traduzir(img, caixas, list(range(1, len(caixas) + 1)), extra)
            traducoes = {n: t for n, t in traducoes.items() if not _JAPONES.search(t["original"])}
            traducoes = self._revisar(traducoes, extra)
        w, h = img.size
        blocos = []
        for n, (x1, y1, x2, y2) in enumerate(caixas, 1):
            item = traducoes.get(n)
            if item:
                blocos.append({
                    "box_2d": [max(y1 - FOLGA, 0) * 1000 / h, max(x1 - FOLGA, 0) * 1000 / w,
                               min(y2 + FOLGA, h) * 1000 / h, min(x2 + FOLGA, w) * 1000 / w],
                    "motor": "groq",
                    **item,
                })
        log.info("Groq (reserva): %d de %d texto(s)", len(blocos), len(caixas))
        return blocos

    def _traduzir(self, img, caixas, numeros: list[int], extra: str) -> dict[int, dict]:
        """Traduz os números pedidos; resposta que não coube é refeita em duas metades."""
        texto = PROMPT.format(numeros=", ".join(map(str, numeros))) + extra
        imagens = [_data_url(img), _data_url(folha_de_recortes(img, caixas, numeros))]
        escolha = self._pedir(texto, imagens)
        try:
            if escolha["finish_reason"] == "length":
                raise ValueError("resposta cortada")
            itens = json.loads(escolha["message"]["content"])["itens"]
        except (ValueError, KeyError, TypeError) as e:
            if len(numeros) == 1:
                raise ReservaFalhou(f"Resposta inválida do Groq: {e}") from e
            meio = len(numeros) // 2
            return {**self._traduzir(img, caixas, numeros[:meio], extra),
                    **self._traduzir(img, caixas, numeros[meio:], extra)}
        achados = {}
        for i in itens:
            if not isinstance(i, dict) or i.get("n") not in numeros:
                continue
            traducao = i.get("translation")
            if isinstance(traducao, str) and traducao.strip():
                achados[i["n"]] = {"translation": traducao.strip(),
                                   "original": str(i.get("original") or "").strip()}
        return achados

    def _revisar(self, traducoes: dict[int, dict], extra: str) -> dict[int, dict]:
        """Melhoria opcional: qualquer falha deixa o rascunho como está."""
        if not traducoes:
            return traducoes
        textos = json.dumps([{"n": n, "original": t["original"], "rascunho": t["translation"]}
                             for n, t in sorted(traducoes.items())], ensure_ascii=False)
        corpo = {
            "model": REVISOR,
            "temperature": 0.2,
            "max_tokens": 3000,
            "reasoning_effort": "medium",
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user",
                          "content": REVISAO.format(extra=extra, textos=textos)}],
        }
        try:
            for passo in range(len(self._chaves)):
                chave = self._chaves[(self._vez + passo) % len(self._chaves)]
                r = self._post(URL, headers={"Authorization": f"Bearer {chave}"},
                               json=corpo, timeout=120)
                if r.status_code != 429:
                    break
            if r.status_code != 200:
                raise ReservaFalhou(f"{r.status_code} {r.text[:150]}")
            itens = json.loads(r.json()["choices"][0]["message"]["content"])["itens"]
            revisadas = {i["n"]: i["translation"].strip() for i in itens
                         if i.get("n") in traducoes and str(i.get("translation") or "").strip()}
        except (ReservaFalhou, requests.RequestException, ValueError, KeyError, TypeError,
                AttributeError) as e:
            log.warning("Revisão do texto não saiu (%s). Fica o rascunho.", e)
            return traducoes
        return {n: {**t, "translation": revisadas.get(n, t["translation"])}
                for n, t in traducoes.items()}

    def _pedir(self, texto: str, imagens: list[str]) -> dict:
        corpo = {
            "model": MODELO,
            "temperature": 0.2,
            "max_tokens": MAX_SAIDA,
            "reasoning_effort": "none",
            "response_format": {"type": "json_object"},
            "messages": [{"role": "user", "content": [
                {"type": "text", "text": texto},
                *({"type": "image_url", "image_url": {"url": u}} for u in imagens),
            ]}],
        }
        erro = "sem resposta"
        for _ in range(TENTATIVAS):
            chave = self._proxima_chave()
            try:
                r = self._post(URL, headers={"Authorization": f"Bearer {chave}"},
                               json=corpo, timeout=180)
            except (requests.ConnectionError, requests.Timeout) as e:
                erro = str(e)
                self._dormir(5.0)
                continue
            if r.status_code == 200:
                return r.json()["choices"][0]
            erro = f"{r.status_code} {r.text[:200]}"
            if r.status_code == 429:
                espera = float(r.headers.get("retry-after") or 60)
                self._voltam[chave] = time.monotonic() + espera
            elif r.status_code in (401, 403):
                log.error("Chave do Groq ...%s recusada. Removida desta execução.", chave[-4:])
                self._chaves.remove(chave)
            elif r.status_code >= 500:
                self._dormir(10.0)
            elif r.status_code != 400:   # 400 costuma ser o JSON que o modelo errou: tenta de novo
                raise ReservaIndisponivel(f"Groq recusou o pedido ({erro})")
        raise ReservaFalhou(f"Groq não respondeu ({erro})")

    def _proxima_chave(self) -> str:
        """A seguinte que está livre. Todas no limite: espera se for coisa de um minuto."""
        if not self._chaves:
            raise ReservaIndisponivel("Nenhuma chave do Groq aceita.")
        agora = time.monotonic()
        total = len(self._chaves)
        for passo in range(total):
            i = (self._vez + passo) % total
            if self._voltam.get(self._chaves[i], 0.0) <= agora:
                self._vez = i + 1
                return self._chaves[i]
        chave = min(self._chaves, key=lambda c: self._voltam[c])
        espera = self._voltam[chave] - agora
        if espera > ESPERA_CURTA:
            raise ReservaEsgotada(espera)
        self._dormir(espera + 1)
        return chave
